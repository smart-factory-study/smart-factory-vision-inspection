"""Grad-CAM heatmap on a tiny stand-in for the YOLOv8 module layout (model list, Detect.f)."""
import numpy as np
import pytest

torch = pytest.importorskip("torch")
pytest.importorskip("cv2")

from vision_inspection.gradcam import heatmap  # noqa: E402


class Head(torch.nn.Module):
    f = [0]  # Detect reads the outputs of these layers


class Net(torch.nn.Module):
    """One stride-8 feature map; class scores per location, 4 box rows in front like YOLOv8."""

    def __init__(self, gain):
        super().__init__()
        conv = torch.nn.Conv2d(3, 2, 8, stride=8, bias=False)
        torch.nn.init.constant_(conv.weight, 0.01)
        self.model = torch.nn.ModuleList([conv, Head()])
        self.gain = gain

    def forward(self, x):
        act = self.model[0](x)
        scores = self.gain * act.sum(1).flatten(1)  # (1, anchors)
        return torch.cat([torch.zeros(1, 4, scores.shape[1]), scores.unsqueeze(1).repeat(1, 3, 1)], 1)


def image_with_patch():
    image = np.full((480, 640, 3), 40, np.uint8)
    image[100:140, 500:560] = 255
    return image


def test_heatmap_peaks_on_the_top_scoring_region_not_the_whole_image():
    cam = heatmap(Net(gain=1.0), image_with_patch(), class_index=1)
    assert cam.shape == (480, 640) and cam.max() == pytest.approx(1.0)
    y, x = np.unravel_index(cam.argmax(), cam.shape)
    assert 85 <= y < 155 and 485 <= x < 575
    assert cam[300:, :300].max() < 0.05  # flat background far from the patch stays cold


def test_all_zero_heatmap_is_rejected_instead_of_a_blue_overlay():
    with pytest.raises(ValueError, match="empty"):
        heatmap(Net(gain=0.0), image_with_patch(), class_index=None)
