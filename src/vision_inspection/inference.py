"""Optional CPU detector for Product Created events."""
from __future__ import annotations

import math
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

    def __init__(self, model_path: Path) -> None:
        import torch
        from ultralytics import YOLO, settings

        torch.set_num_threads(4)
        settings.update({"sync": False})
        self.model = YOLO(str(model_path), task="detect")
        if set(self.model.names.values()) != set(DEFECT_TYPES):
            raise ValueError("weights must detect scratch, dent and contamination")

    def __call__(self, path: Path) -> Detection | None:
        result, = self.model.predict(str(path), imgsz=416, device="cpu", conf=0.25, verbose=False)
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


def inspect_image(
    raw: bytes, image_root: Path, predict: Callable[[Path], Detection | None]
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
    from .ground_truth import GroundTruth
    payload = build_vision_result(product, GroundTruth(detection is not None, defect_type))
    payload.update(judgement_source=MODEL_SOURCE,
                   confidence=detection.confidence if detection else None,
                   bbox=detection.bbox if detection else None)
    return Publish(encode(payload), product.product_id, product.timestamp,
                   detection is not None, defect_type, 0)
