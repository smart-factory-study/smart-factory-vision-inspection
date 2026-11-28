import json

from vision_inspection.inference import Detection, inspect_image
from vision_inspection.process import Drop, Publish


def test_model_result_uses_image_without_ground_truth(tmp_path, make_pc):
    image = tmp_path / "products/P-00000001.jpg"
    image.parent.mkdir()
    image.touch()

    def detect(path):
        assert path == image.resolve()
        return Detection("dent", 0.81, (10, 20, 30, 40))

    result = inspect_image(make_pc("P-00000001"), tmp_path, detect)
    assert isinstance(result, Publish)
    payload = json.loads(result.payload)
    assert payload["judgement_source"] == "YOLOV8"
    assert (payload["defect"], payload["defect_type"], payload["confidence"], payload["bbox"]) == (
        True, "dent", 0.81, [10, 20, 30, 40]
    )


def test_missing_image_drops_without_running_model(tmp_path, make_pc):
    def detect(_):
        raise AssertionError("missing image should not reach the detector")

    result = inspect_image(make_pc("P-00000001"), tmp_path, detect)
    assert isinstance(result, Drop)
    assert result.reason == "image_unavailable"
    assert result.product_id == "P-00000001"
