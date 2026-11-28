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


def product_image(tmp_path):
    image = tmp_path / "products/P-00000001.jpg"
    image.parent.mkdir()
    image.touch()
    return image


def test_gradcam_is_saved_for_defect_and_normal(tmp_path, make_pc):
    product_image(tmp_path)
    for detection in (Detection("scratch", 0.9, (1, 2, 3, 4)), None):
        seen = []

        def explain(path, found):
            seen.append(found)
            return b"jpeg-bytes"

        result = inspect_image(make_pc("P-00000001"), tmp_path, lambda _: detection, explain)
        payload = json.loads(result.payload)
        assert seen == [detection]
        assert payload["gradcam_path"] == "gradcam/P-00000001.jpg"
        assert (tmp_path / "gradcam/P-00000001.jpg").read_bytes() == b"jpeg-bytes"
        assert [p.name for p in (tmp_path / "gradcam").iterdir()] == ["P-00000001.jpg"]  # no temp file left


def test_gradcam_failure_still_publishes_judgement(tmp_path, make_pc):
    product_image(tmp_path)

    def explain(_path, _found):
        raise RuntimeError("backward failed")

    result = inspect_image(make_pc("P-00000001"), tmp_path,
                           lambda _: Detection("dent", 0.7, (1, 2, 3, 4)), explain)
    assert isinstance(result, Publish)
    payload = json.loads(result.payload)
    assert payload["defect_type"] == "dent" and payload["gradcam_path"] is None


def test_missing_image_drops_without_running_model(tmp_path, make_pc):
    def detect(_):
        raise AssertionError("missing image should not reach the detector")

    result = inspect_image(make_pc("P-00000001"), tmp_path, detect)
    assert isinstance(result, Drop)
    assert result.reason == "image_unavailable"
    assert result.product_id == "P-00000001"
