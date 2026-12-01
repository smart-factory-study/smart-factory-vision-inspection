"""Optional CPU detector for Product Created events."""
from __future__ import annotations

import math
import os
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path

from .ground_truth import DEFECT_TYPES
from .payload import Rejected, build_vision_result, encode, parse_product_created
from .process import DETAIL_MAX, Drop, Publish

MODEL_SOURCE = "YOLOV8"


@dataclass(frozen=True)
class Detection:
    defect_type: str
    confidence: float
    bbox: tuple[int, int, int, int]


class Detector:
    """Load one trusted local checkpoint and return the most confident defect."""

    def __init__(self, model_path: Path, openvino_path: Path | None = None) -> None:
        import torch
        from ultralytics import YOLO, settings

        torch.set_num_threads(4)
        settings.update({"sync": False})
        self.model = YOLO(str(model_path), task="detect")
        if set(self.model.names.values()) != set(DEFECT_TYPES):
            raise ValueError("weights must detect scratch, dent and contamination")
        self.predictor = self.model
        if openvino_path is not None:
            self.predictor = YOLO(str(openvino_path), task="detect")
            if self.predictor.names != self.model.names:
                raise ValueError("OpenVINO and PyTorch class mappings must match")
        self._warm_up()

    def _warm_up(self) -> None:
        """Run detection and Grad-CAM once on a blank image before connecting to MQTT.

        Ultralytics loads and compiles the OpenVINO model on the first predict (about 4 s on CPU),
        which would make the first products miss the 2 s Vision Result deadline.
        """
        import numpy as np

        from .gradcam import heatmap

        blank = np.full((416, 416, 3), 114, np.uint8)
        self.predictor.predict(blank, imgsz=416, device="cpu", conf=0.25, verbose=False)
        try:
            heatmap(self.model.model, blank, None)
        except ValueError:
            pass  # a blank image may give an empty map; the model is ready either way

    def __call__(self, path: Path) -> Detection | None:
        result, = self.predictor.predict(str(path), imgsz=416, device="cpu", conf=0.25, verbose=False)
        if not len(result.boxes):
            return None
        boxes = result.boxes
        index = int(boxes.conf.argmax())
        x1, y1, x2, y2 = boxes.xyxy[index].tolist()
        height, width = result.orig_shape
        bbox = (max(0, math.floor(x1)), max(0, math.floor(y1)),
                min(width, math.ceil(x2)), min(height, math.ceil(y2)))
        if not (bbox[0] < bbox[2] and bbox[1] < bbox[3]):
            raise ValueError("model returned an empty bounding box")
        return Detection(result.names[int(boxes.cls[index])], float(boxes.conf[index]), bbox)

    def explain(self, path: Path, detection: Detection | None) -> bytes:
        """Grad-CAM JPEG for the detected class, or for the top class score of a normal image."""
        import cv2

        from .gradcam import heatmap, overlay_jpeg

        image = cv2.imread(str(path))
        if image is None:
            raise ValueError("could not read product image")
        index = None
        if detection is not None:
            index = next(i for i, name in self.model.names.items() if name == detection.defect_type)
        return overlay_jpeg(image, heatmap(self.model.model, image, index))


def save_gradcam(image_root: Path, product_id: str, jpeg: bytes) -> str:
    """Write gradcam/<product_id>.jpg via a dot-prefixed temp file, then rename (Shared Image Storage)."""
    folder = image_root / "gradcam"
    folder.mkdir(exist_ok=True)
    temp = folder / f".{product_id}.jpg.tmp"
    temp.write_bytes(jpeg)
    os.replace(temp, folder / f"{product_id}.jpg")
    return f"gradcam/{product_id}.jpg"


def inspect_image(
    raw: bytes, image_root: Path, predict: Callable[[Path], Detection | None],
    explain: Callable[[Path, Detection | None], bytes] | None = None,
) -> Publish | Drop:
    """Read only the image named by the event, then publish a model judgement."""
    try:
        product = parse_product_created(raw)
    except Rejected as exc:
        return Drop(exc.reason, exc.detail[:DETAIL_MAX], exc.product_id, exc.timestamp, 0)

    root = image_root.resolve()
    path = (root / product.image_path).resolve()
    if not path.is_relative_to(root) or not path.is_file():
        return Drop("image_unavailable", "product image unavailable under IMAGE_ROOT",
                    product.product_id, product.timestamp, 0)
    try:
        detection = predict(path)
    except (OSError, ValueError) as exc:
        return Drop("inference_failed", str(exc)[:DETAIL_MAX], product.product_id, product.timestamp, 0)
    defect_type = detection.defect_type if detection else None
    # Grad-CAM is an explanation only: if it fails, the judgement is still published without it.
    gradcam_path = None
    if explain is not None:
        try:
            gradcam_path = save_gradcam(root, product.product_id, explain(path, detection))
        except (OSError, ValueError, RuntimeError):
            gradcam_path = None
    from .ground_truth import GroundTruth
    payload = build_vision_result(product, GroundTruth(detection is not None, defect_type))
    payload.update(judgement_source=MODEL_SOURCE,
                   confidence=detection.confidence if detection else None,
                   bbox=detection.bbox if detection else None,
                   gradcam_path=gradcam_path)
    return Publish(encode(payload), product.product_id, product.timestamp,
                   detection is not None, defect_type, 0)
