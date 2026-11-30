"""Grad-CAM for the YOLOv8 detector, saved as the Vision Result `gradcam_path` image.

The heatmap shows which image regions raised the target class score:
- defect: the score of the detected class (where the model saw that defect),
- normal: the highest score of any class (where the model came closest to a defect).
Activations and gradients come from the three neck outputs that feed Detect (P3, P4, P5).
Each location is weighted by its own gradient (HiResCAM), not by the channel-mean gradient:
the mean spread the map over the whole chip.
"""
from __future__ import annotations

import numpy as np

SIZE = 416  # same input size as Detector.predict


def letterbox(image: np.ndarray, size: int = SIZE) -> tuple[np.ndarray, tuple[int, int, int, int]]:
    import cv2

    h, w = image.shape[:2]
    r = min(size / h, size / w)
    nh, nw = round(h * r), round(w * r)
    top, left = (size - nh) // 2, (size - nw) // 2
    canvas = np.full((size, size, 3), 114, np.uint8)
    canvas[top:top + nh, left:left + nw] = cv2.resize(image, (nw, nh), interpolation=cv2.INTER_LINEAR)
    return canvas, (top, left, nh, nw)


def heatmap(net, image_bgr: np.ndarray, class_index: int | None) -> np.ndarray:
    """Return a (H, W) map in [0, 1] aligned with the original image."""
    import cv2
    import torch

    layers = [net.model[i] for i in net.model[-1].f]
    acts: list = [None] * len(layers)
    hooks = [layer.register_forward_hook(lambda _m, _i, out, k=k: acts.__setitem__(k, out))
             for k, layer in enumerate(layers)]
    try:
        canvas, (top, left, nh, nw) = letterbox(image_bgr)
        x = torch.from_numpy(np.ascontiguousarray(canvas[..., ::-1])).permute(2, 0, 1)
        x = x.float().div(255).unsqueeze(0).requires_grad_(True)
        with torch.enable_grad():
            out = net(x)
            scores = (out[0] if isinstance(out, (list, tuple)) else out)[0, 4:]  # (classes, anchors)
            target = scores.max() if class_index is None else scores[class_index].max()
            grads = torch.autograd.grad(target, acts)
    finally:
        for hook in hooks:
            hook.remove()

    # Equal-weight average of the per-level maps. With the deployed checkpoint the peak fell inside the
    # detected box (12 px margin) for 114/114 clean Three.js defects and 150/150 Gazebo test defects
    # (channel-mean weights: 67/114 and 57/150).
    cam = np.zeros((SIZE, SIZE), np.float32)
    for act, grad in zip(acts, grads):
        layer_cam = torch.relu((grad * act).sum(1))[0].detach().numpy()
        if layer_cam.max() > 0:
            cam += cv2.resize(layer_cam / layer_cam.max(), (SIZE, SIZE))
    cam = cv2.resize(cam[top:top + nh, left:left + nw], (image_bgr.shape[1], image_bgr.shape[0]))
    if cam.max() <= 0:
        # An all-zero map would render as a plain blue overlay that explains nothing.
        raise ValueError("Grad-CAM map is empty")
    return cam / cam.max()


def overlay_jpeg(image_bgr: np.ndarray, cam: np.ndarray) -> bytes:
    import cv2

    color = cv2.applyColorMap(np.uint8(255 * cam), cv2.COLORMAP_JET)
    ok, buffer = cv2.imencode(".jpg", cv2.addWeighted(image_bgr, 0.55, color, 0.45, 0),
                              [cv2.IMWRITE_JPEG_QUALITY, 90])
    if not ok:
        raise ValueError("could not encode Grad-CAM image")
    return buffer.tobytes()
