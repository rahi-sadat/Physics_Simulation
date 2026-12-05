"""Actual user-example artwork through upload, page routing and preparation.

These exercise the real models and OCR. A correct domain string alone is not
enough: the prepared scene must contain the correct physical element and rays.
"""

from pathlib import Path

import cv2
import pytest
from fastapi.testclient import TestClient


ROOT = Path(__file__).resolve().parents[2]
FIXTURES = ROOT / "fixtures/optics/regression"
HAS_MODELS = all(
    (ROOT / name).is_file()
    for name in (
        "models/optics.pt",
        "models/mechanics.pt",
        "models/layout/pp-doclayout-plus-l.onnx",
        "models/ocr/rapidocr/PP-OCRv6_rec_small.onnx",
    )
)
pytestmark = pytest.mark.skipif(not HAS_MODELS, reason="local perception models required")


@pytest.mark.parametrize(
    "file,scale",
    [
        ("convex-lens-grid.jpg", 1.0),
        ("convex-lens-grid.jpg", 2.0),
        ("convex-lens-grid.jpg", 3.0),
        ("convex-lens-grid-large.jpg", 1.0),
    ],
)
def test_actual_gridded_lens_upload_never_becomes_mechanics_or_interface(monkeypatch, file, scale):
    from backend.app.server import app

    monkeypatch.setenv("OPTICS_SAM", "0")
    image = cv2.imread(str(FIXTURES / file))
    if scale != 1:
        image = cv2.resize(image, None, fx=scale, fy=scale)
    data = cv2.imencode(".png", image)[1].tobytes()
    with TestClient(app) as client:
        document = client.post("/api/doc", files={"image": ("image.png", data, "image/png")})
        assert document.status_code == 200
        doc_id = document.json()["doc_id"]
        response = client.post(f"/api/doc/{doc_id}/page/0/figures")
        assert response.status_code == 200
        (figure,) = response.json()["figures"]
        assert figure["domain"] == "optics"
        assert figure["objects"]["convex_lens"] == 1
        prepared = client.post(figure["prepare_url"] + "&domain=optics")
        assert prepared.status_code == 200
        result = prepared.json()
        assert result.get("state") != "review", result
        (element,) = result["scene"]["elements"]
        assert element["kind"] == "convex_lens"
        assert element["object_arrow"]["x"] < element["x"] < element["image_arrow"]["x"]
        assert element["object_arrow"]["height"] < 0 < element["image_arrow"]["height"]
        assert element["focal"] > 0


def test_actual_blue_ray_refraction_upload_reconstructs_a_refracting_boundary(monkeypatch):
    from backend.app.server import app

    monkeypatch.setenv("OPTICS_SAM", "0")
    data = (FIXTURES / "refraction-blue-ray.png").read_bytes()
    with TestClient(app) as client:
        document = client.post("/api/doc", files={"image": ("image.png", data, "image/png")}).json()
        response = client.post(f"/api/doc/{document['doc_id']}/page/0/figures")
        (figure,) = response.json()["figures"]
        assert figure["domain"] == "optics"
        prepared = client.post(figure["prepare_url"] + "&domain=optics")
        assert prepared.status_code == 200
        result = prepared.json()
        assert result.get("state") != "review", result
        (element,) = result["scene"]["elements"]
        assert element["kind"] == "interface"
        assert element["rayOrigin"]["y"] < element["rayTarget"]["y"]


@pytest.mark.parametrize(
    "file,kind",
    [
        ("convex-lens-at-focus.png", "convex_lens"),
        ("concave-lens-eye.jpg", "concave_lens"),
    ],
)
def test_actual_textbook_lens_artwork_reconstructs_its_optical_element(monkeypatch, file, kind):
    from backend.app.server import app

    monkeypatch.setenv("OPTICS_SAM", "0")
    with TestClient(app) as client:
        data = (FIXTURES / file).read_bytes()
        document = client.post("/api/doc", files={"image": ("image.png", data, "image/png")}).json()
        (figure,) = client.post(f"/api/doc/{document['doc_id']}/page/0/figures").json()["figures"]
        assert figure["domain"] == "optics"
        result = client.post(figure["prepare_url"] + "&domain=optics").json()
        (element,) = result["scene"]["elements"]
        assert element["kind"] == kind
        assert element["object_arrow"]["x"] < element["x"]
        assert element["focal"] > 0
        if kind == "convex_lens":
            assert element["focal"] == pytest.approx(element["x"] - element["object_arrow"]["x"])
        else:
            assert element["object_arrow"]["x"] < element["image_arrow"]["x"] < element["x"]


def test_actual_compound_lens_upload_keeps_both_lenses_and_reports_its_limit(monkeypatch):
    from backend.app.server import app

    monkeypatch.setenv("OPTICS_SAM", "0")
    with TestClient(app) as client:
        data = (FIXTURES / "compound-lenses.jpg").read_bytes()
        document = client.post(
            "/api/doc", files={"image": ("image.png", data, "image/jpeg")}
        ).json()
        (figure,) = client.post(f"/api/doc/{document['doc_id']}/page/0/figures").json()["figures"]
        assert figure["domain"] == "optics"
        assert figure["objects"]["convex_lens"] == 1
        assert figure["objects"]["concave_lens"] == 1
        result = client.post(figure["prepare_url"] + "&domain=optics").json()
        assert result["state"] == "review"
        assert "multiple optical elements" in result["reason"]
