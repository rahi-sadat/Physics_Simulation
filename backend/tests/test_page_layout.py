# SPDX-License-Identifier: AGPL-3.0-only
"""Page localisation regressions: text rejection, complete labels and native coordinates."""

from pathlib import Path

import cv2
import numpy as np
import pytest

from backend.page import figures
from backend.page.crop_refinement import CropRefiner, suppress_duplicates
from backend.page.layout_detector import PageLayout, Region, detect_layout


def drawing(shape=(500, 700)):
    image = np.full((*shape, 3), 255, np.uint8)
    cv2.rectangle(image, (180, 150), (400, 320), (0, 0, 0), 2)
    cv2.line(image, (180, 230), (400, 230), (0, 0, 0), 2)
    return image


def routed():
    return {
        "domain": "circuit",
        "label": "Electric circuit",
        "confidence": 0.7,
        "scores": {"circuit": 1},
        "objects": {"resistor": 2},
        "detections": [],
    }


def test_complete_labels_on_four_sides_exclude_prose_and_caption():
    labels = [
        [230, 125, 300, 146],
        [230, 326, 305, 347],
        [105, 200, 175, 223],
        [405, 240, 480, 264],
    ]
    prose = [70, 70, 610, 103]
    caption = [230, 370, 370, 393]
    texts = labels + [prose, caption]
    refiner = CropRefiner(
        drawing(),
        texts,
        [Region("text", 0.95, tuple(prose)), Region("figure_title", 0.9, tuple(caption))],
    )
    box = refiner.include_labels([180, 150, 400, 320])
    for a, b, c, d in labels:
        assert box[0] <= a and box[1] <= b and box[2] >= c and box[3] >= d
    assert box[1] > prose[3]
    assert box[3] < caption[1]


def test_nearby_other_figure_owns_its_value_and_growth_does_not_chain():
    texts = [[405, 210, 450, 230], [458, 210, 500, 230], [508, 210, 550, 230]]
    refiner = CropRefiner(drawing(), texts, [])
    box = refiner.include_labels([180, 150, 400, 320], competitors=[[455, 150, 650, 320]])
    assert box[2] >= 450  # first value belongs to the left figure
    assert box[2] < 458  # no chaining through a row of words into its neighbour


def test_question_line_barely_overlapping_corner_cannot_expand_figure():
    unrelated = [45, 315, 170, 345]
    value = [145, 130, 175, 155]
    refiner = CropRefiner(drawing(), [unrelated, value], [])
    box = refiner.include_labels([180, 150, 400, 320], anchors=[[175, 150, 210, 180]])
    assert box[0] > unrelated[0] + 80
    assert box[3] < unrelated[3]
    assert box[1] <= value[1] and box[0] <= value[0]


def test_component_evidence_protects_drawing_misread_as_text():
    image = drawing()
    paragraph = [100, 330, 600, 420]
    refiner = CropRefiner(image, [paragraph], [Region("text", 0.9, tuple(paragraph))])
    region = Region("image", 0.8, (170, 140, 420, 430))
    box = refiner.initial_box(region, anchors=[[250, 380, 350, 405]])
    assert box[3] >= 405


def test_duplicate_chart_image_and_parent_do_not_duplicate_figures():
    small = Region("image", 0.9, (100, 100, 300, 300))
    duplicate = Region("chart", 0.7, (101, 99, 299, 301))
    parent = Region("image", 0.5, (0, 0, 650, 800))
    neighbour = Region("image", 0.8, (400, 100, 600, 300))
    assert suppress_duplicates([parent, duplicate, small, neighbour]) == [small, neighbour]


def test_successful_no_figure_result_does_not_force_whole_page(monkeypatch):
    monkeypatch.setattr("backend.page.layout_detector.detect_layout", lambda *a: PageLayout(True))
    monkeypatch.setattr(
        figures, "_find_legacy_figures", lambda *a: pytest.fail("unexpected fallback")
    )
    monkeypatch.setattr(figures, "route", lambda *a: pytest.fail("text page was routed"))
    assert figures.find_figures(drawing(), layout_backend="model") == []


def test_missing_model_fallback_is_explicit_and_strict_mode_fails(monkeypatch):
    monkeypatch.setattr(
        "backend.page.layout_detector.detect_layout",
        lambda *a: PageLayout(False, warning="layout_model_unavailable"),
    )
    monkeypatch.setattr(figures, "_find_legacy_figures", lambda *a: [{"bbox": [0, 0, 10, 10]}])
    result = figures.find_figures(drawing(), layout_backend="auto")
    assert result[0]["layout_source"] == "geometric_fallback"
    assert result[0]["figure_confidence"] is None
    assert result[0]["layout_warning"] == "layout_model_unavailable"
    with pytest.raises(RuntimeError, match="layout_model_unavailable"):
        figures.find_figures(drawing(), layout_backend="model")


def test_overlapping_model_views_recover_complete_figure_and_reject_cut_edge(monkeypatch):
    from backend.page.layout_detector import detect_page_layout

    outputs = iter(
        [
            PageLayout(True),
            PageLayout(True, [Region("image", 0.8, (200, 500, 600, 900))]),
            PageLayout(
                True,
                [
                    Region("image", 0.9, (200, 0, 600, 400)),
                    Region("image", 0.7, (700, 450, 950, 700)),
                ],
            ),
        ]
    )
    checks = []
    monkeypatch.setattr("backend.page.layout_detector.detect_layout", lambda *a: next(outputs))
    result = detect_page_layout(
        np.full((1800, 1100, 3), 255, np.uint8), {}, lambda: checks.append(True)
    )
    assert [r.bbox for r in result.figures()] == [(200, 500, 600, 900), (700, 1026, 950, 1276)]
    assert len(checks) == 2


def test_empty_model_views_remain_empty_without_a_whole_page_box(monkeypatch):
    from backend.page.layout_detector import detect_page_layout

    monkeypatch.setattr("backend.page.layout_detector.detect_layout", lambda *a: PageLayout(True))
    result = detect_page_layout(np.full((1800, 1100, 3), 255, np.uint8), {})
    assert result.available and result.figures() == []


def test_domain_words_cannot_establish_a_figure(monkeypatch):
    image = np.full((600, 800, 3), 255, np.uint8)
    texts = []
    for y in range(80, 500, 45):
        cv2.putText(
            image,
            "Circuit resistor lens mass voltage",
            (40, y),
            cv2.FONT_HERSHEY_SIMPLEX,
            0.65,
            (0, 0, 0),
            1,
        )
        texts.append([35, y - 24, 700, y + 8])
    monkeypatch.setattr(
        "backend.page.layout_detector.detect_layout",
        lambda *a: PageLayout(True, [Region("image", 0.9, (30, 40, 720, 550))]),
    )
    monkeypatch.setattr(figures, "text_boxes", lambda _: texts)
    monkeypatch.setattr(figures, "route", lambda _: routed())
    assert figures.find_figures(image, layout_backend="model") == []


def test_native_page_boxes_and_component_coordinates_remain_aligned(monkeypatch):
    image = cv2.resize(drawing(), (2100, 1500))
    monkeypatch.setattr(
        "backend.page.layout_detector.detect_layout",
        lambda *a: PageLayout(True, [Region("image", 0.85, (462, 385, 1029, 826))]),
    )
    monkeypatch.setattr(figures, "text_boxes", lambda _: [])
    calls = []

    def route(crop):
        calls.append(crop.shape)
        result = routed()
        result["detections"] = [{"kind": "resistor", "confidence": 0.8, "bbox": [30, 40, 70, 80]}]
        return result

    monkeypatch.setattr(figures, "route", route)
    result = figures.find_figures(image, layout_backend="model")
    assert len(result) == 1
    found = result[0]
    assert found["figure_confidence"] == 0.85
    assert found["confidence"] == 0.7
    assert found["bbox"][0] < 540 and found["bbox"][2] > 1200
    # Every detection is crop-local; recovering its page position must agree
    # with the preliminary context's original 462-3 pixel origin.
    page_x = found["bbox"][0] + found["detections"][0]["bbox"][0]
    assert abs(page_x - (462 - 3 + 30) * 2100 / 1800) <= 1


def test_onnx_preprocessing_and_native_output_contract(tmp_path, monkeypatch):
    model, spec = tmp_path / "model.onnx", tmp_path / "model.yml"
    model.write_bytes(b"test")
    spec.write_text("test")
    seen = {}

    class Session:
        def run(self, _, feed):
            seen.update(feed)
            return [
                np.asarray(
                    [[1, 0.8, -5, 15, 500, 900], [2, 0.9, 0, 0, 20, 20], [1, 0.7, 0, 0, np.nan, 5]],
                    np.float32,
                )
            ]

    processors = {
        "Resize": {"target_size": [800, 800], "interp": 2},
        "NormalizeImage": {"norm_type": "none"},
    }
    monkeypatch.setattr(
        "backend.page.layout_detector._load",
        lambda *a: (
            Session(),
            {"label_list": ["title", "image", "text"]},
            processors,
            {"image", "im_shape", "scale_factor"},
        ),
    )
    analysis = detect_layout(
        np.full((1000, 600, 3), (10, 20, 30), np.uint8), {"weights": str(model), "spec": str(spec)}
    )
    assert analysis.available
    assert len(analysis.regions) == 2
    assert analysis.figures()[0].bbox == (0.0, 15.0, 500.0, 900.0)
    np.testing.assert_allclose(seen["image"][0, :, 0, 0], np.asarray([30, 20, 10]) / 255)
    np.testing.assert_allclose(seen["scale_factor"], [[0.8, 800 / 600]])
    assert seen["image"].shape == (1, 3, 800, 800)


def test_text_detection_needs_only_local_detector_not_recognizer(tmp_path, monkeypatch):
    detector = tmp_path / "det.onnx"
    detector.write_bytes(b"test")
    monkeypatch.setattr(
        "backend.core.config.load_config",
        lambda: {"ocr": {"rapidocr": {"detector": str(detector)}}, "inference": {"threads": 1}},
    )

    class Engine:
        def __call__(self, image, **options):
            from types import SimpleNamespace

            assert options == {"use_det": True, "use_cls": False, "use_rec": False}
            return SimpleNamespace(boxes=[[[20, 20], [80, 20], [80, 40], [20, 40]]])

    monkeypatch.setattr(figures, "_page_text_engine", lambda *a: Engine())
    assert figures.text_boxes(drawing()) == [[10.0, 10.0, 40.0, 20.0]]


def test_page_api_refreshes_model_cache_and_keeps_native_crop(monkeypatch):
    from fastapi import FastAPI
    from fastapi.testclient import TestClient
    from backend.page import router as page_router

    app = FastAPI()
    app.include_router(page_router.router)
    version = ["first"]
    calls = []
    monkeypatch.setattr(page_router, "layout_cache_key", lambda: version[0])

    def find(image):
        calls.append(image.shape)
        return [
            {
                "id": "f1",
                "bbox": [105, 125, 480, 347],
                **routed(),
                "figure_confidence": 0.92,
                "layout_source": "test",
                "printed_circuit_crop": True,
            }
        ]

    monkeypatch.setattr(page_router, "find_figures", find)
    with TestClient(app) as client:
        image = drawing()
        data = cv2.imencode(".png", image)[1].tobytes()
        doc = client.post("/api/doc", files={"image": ("page.png", data)}).json()
        url = f"/api/doc/{doc['doc_id']}/page/0/figures"
        first = client.post(url).json()
        assert client.get("/api/page-detector").json()["detector_version"] == 5
        assert first["detector_version"] == 5
        assert first["figures"][0]["figure_confidence"] == 0.92
        assert first["figures"][0]["confidence"] == 0.7
        reopened = client.post(url).json()
        assert reopened["cached"]
        assert reopened["detection_seconds"] == first["detection_seconds"] > 0
        assert client.post(url).json()["detector_version"] == 5
        assert len(calls) == 1
        version[0] = "second"
        second = client.post(url).json()
        assert not second["cached"] and len(calls) == 2
        assert first["figures"][0]["crop_url"] != second["figures"][0]["crop_url"]
        crop = cv2.imdecode(
            np.frombuffer(client.get(second["figures"][0]["crop_url"]).content, np.uint8),
            cv2.IMREAD_COLOR,
        )
        np.testing.assert_array_equal(crop, image[125:347, 105:480])
        assert client.get(second["figures"][0]["analysis_url"]).status_code == 200
        pdf = Path("fixtures/pages/two_pages.pdf").read_bytes()
        uploaded = client.post(
            "/api/doc", files={"image": ("chapter.pdf", pdf, "application/pdf")}
        ).json()
        assert uploaded["page_count"] == 2
        assert client.post(f"/api/doc/{uploaded['doc_id']}/page/1/figures").status_code == 200


@pytest.mark.skipif(
    not Path("models/layout/pp-doclayout-plus-l.onnx").is_file(), reason="layout weights absent"
)
def test_real_layout_model_finds_three_fixture_figures():
    image = cv2.imread("fixtures/pages/mixed_page.png")
    result = detect_layout(image)
    assert result.available
    regions = suppress_duplicates(result.figures())
    assert len(regions) == 3
    assert max(r.bbox[0] for r in regions) > 750


def test_domain_models_refresh_when_selected_weights_change(tmp_path, monkeypatch):
    first, second = tmp_path / "first.pt", tmp_path / "second.pt"
    first.write_bytes(b"first")
    second.write_bytes(b"second")
    selected = [first]
    loaded = []
    monkeypatch.setattr(figures, "_models", {})
    monkeypatch.setattr(figures, "_model_signatures", {})
    monkeypatch.setattr(figures, "_weights", lambda _: (selected[0], 640))
    monkeypatch.setattr("backend.core.inference.configure_threads", lambda: None)

    def load(path):
        model = object()
        loaded.append((path, model))
        return model

    monkeypatch.setattr("ultralytics.YOLO", load)
    original = figures._model("circuit")
    assert figures._model("circuit") is original
    selected[0] = second
    changed = figures._model("circuit")
    assert changed is not original and len(loaded) == 2
    second.write_bytes(b"replaced checkpoint")
    assert figures._model("circuit") is not changed and len(loaded) == 3
