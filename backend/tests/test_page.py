# SPDX-License-Identifier: AGPL-3.0-only
"""Page pipeline: multi-figure layout, domain routing, figure crops, phone hand-off."""

import io
import json
from pathlib import Path

import cv2
import numpy as np
import pytest
from fastapi.testclient import TestClient

from backend.domains.circuit.unit_merge import merge_split_units
from backend.page.figures import layout

ROOT = Path(__file__).resolve().parents[2]
PAGE = ROOT / "fixtures/pages/mixed_page.png"


def iou(a, b):
    x = max(0, min(a[2], b[2]) - max(a[0], b[0]))
    y = max(0, min(a[3], b[3]) - max(a[1], b[1]))
    inter = x * y
    return inter / ((a[2] - a[0]) * (a[3] - a[1]) + (b[2] - b[0]) * (b[3] - b[1]) - inter)


def test_merge_split_units_joins_number_and_unit():
    texts = [
        {"text": "230", "bbox": [8, 110, 40, 129], "confidence": 1.0},
        {"text": "V", "bbox": [36, 109, 58, 129], "confidence": 0.96},
        {"text": "R1", "bbox": [124, 124, 152, 148], "confidence": 0.99},
    ]
    merge_split_units(texts)
    assert [t["text"] for t in texts] == ["230 V", "R1"]
    assert texts[0]["bbox"] == [8, 109, 58, 129]


class _Part:
    def __init__(self, type_, bbox):
        self.type, self.bbox = type_, bbox


def test_bare_number_beside_source_becomes_volts():
    from backend.domains.circuit.unit_merge import infer_source_units

    parts = [_Part("dc_source", (96, 188, 166, 220)), _Part("resistor", (214, 173, 258, 268))]
    texts = [{"text": "230", "bbox": [25, 227, 89, 264], "confidence": 1.0, "ocr_backend": "hybrid"}]
    infer_source_units(parts, texts)
    assert texts[0]["text"] == "230 V"
    assert texts[0]["confidence"] == 0.66
    assert "source_unit_from_context" in texts[0]["normalizations"]


def test_bare_number_nearer_a_resistor_is_left_alone():
    from backend.domains.circuit.unit_merge import infer_source_units

    parts = [_Part("dc_source", (0, 0, 40, 40)), _Part("resistor", (60, 0, 100, 40))]
    texts = [{"text": "10", "bbox": [62, 44, 80, 60], "ocr_backend": "hybrid"}]
    infer_source_units(parts, texts)
    assert texts[0]["text"] == "10"


def test_two_bare_numbers_near_a_source_stay_ambiguous():
    from backend.domains.circuit.unit_merge import infer_source_units

    parts = [_Part("dc_source", (100, 100, 140, 140))]
    texts = [
        {"text": "12", "bbox": [60, 110, 90, 130], "ocr_backend": "hybrid"},
        {"text": "6", "bbox": [150, 110, 170, 130], "ocr_backend": "hybrid"},
    ]
    infer_source_units(parts, texts)
    assert [t["text"] for t in texts] == ["12", "6"]


def test_legacy_ocr_items_keep_native_unit_inference():
    from backend.domains.circuit.unit_merge import infer_source_units

    parts = [_Part("dc_source", (96, 188, 166, 220))]
    texts = [{"text": "230", "bbox": [25, 227, 89, 264], "confidence": 1.0}]
    infer_source_units(parts, texts)
    assert texts[0]["text"] == "230"


def test_inferred_source_value_is_marked_like_native_inference():
    from types import SimpleNamespace

    from backend.domains.circuit.unit_merge import mark_inferred

    part = SimpleNamespace(id="V1", value=SimpleNamespace(source="ocr", confidence=0.85, unit_inferred=False))
    texts = [{"source_unit_inferred": True, "outcome": "assigned", "assigned_to": "V1"}]
    warnings = mark_inferred([part], texts, [])
    assert part.value.unit_inferred and part.value.confidence == 0.6
    assert warnings == [("unit_inferred", "V1")]


def test_merge_is_installed_in_front_of_association():
    import backend.domains  # noqa: F401  (installs the enhancement)
    from backend.domains.circuit import associate

    assert getattr(associate._associate, "merges_split_units", False)


def test_merge_split_units_leaves_distant_tokens():
    texts = [
        {"text": "10", "bbox": [0, 0, 20, 20]},
        {"text": "V", "bbox": [200, 0, 220, 20]},  # far away: a different label
        {"text": "5", "bbox": [0, 100, 10, 120]},
        {"text": "Ω", "bbox": [12, 160, 24, 180]},  # next line, not the same label
    ]
    merge_split_units(texts)
    assert [t["text"] for t in texts] == ["10", "V", "5", "Ω"]


@pytest.mark.skipif(not PAGE.is_file(), reason="mixed page fixture missing")
def test_layout_finds_each_figure_and_skips_paragraphs():
    image = cv2.imread(str(PAGE))
    truth = json.loads(PAGE.with_suffix(".json").read_text())["figures"]
    boxes = layout(image)
    assert len(boxes) == len(truth)

    def inside(found, gold):
        # gold boxes include the pasted figure's white margin; the found box is the ink extent
        x = max(0, min(found[2], gold[2]) - max(found[0], gold[0]))
        y = max(0, min(found[3], gold[3]) - max(found[1], gold[1]))
        return x * y / ((found[2] - found[0]) * (found[3] - found[1]))

    for gold in truth:
        best = max(boxes, key=lambda b: iou(gold["bbox"], b))
        assert inside(best, gold["bbox"]) > 0.8
        assert iou(gold["bbox"], best) > 0.3


def test_layout_single_diagram_is_whole_image():
    image = np.full((400, 600, 3), 255, np.uint8)
    cv2.rectangle(image, (40, 40), (560, 360), (0, 0, 0), 3)
    cv2.line(image, (40, 200), (560, 200), (0, 0, 0), 2)
    assert layout(image) == [[0, 0, 600, 400]]


def test_layout_blank_page():
    image = np.full((300, 300, 3), 255, np.uint8)
    assert layout(image) == [[0, 0, 300, 300]]


def test_printed_circuit_crop_preserves_network_and_ignores_exercise_frame():
    from backend.page.circuit_region import circuit_region

    image = np.full((950, 650, 3), 255, np.uint8)
    black = (15, 15, 15)
    cv2.rectangle(image, (30, 190), (615, 720), black, 2)
    cv2.putText(image, "Question 3", (55, 237), cv2.FONT_HERSHEY_SIMPLEX, 1, black, 2)

    def network(y):
        cv2.rectangle(image, (150, y), (470, y + 120), black, 2)
        for offset in (30, 60, 90):
            cv2.line(image, (150, y + offset), (470, y + offset), black, 2)

    network(310)
    region = (0, 150, 650, 760)
    x, y, r, b = circuit_region(image, region)
    assert 30 < x < 150 and 237 < y < 310
    assert 470 < r < 615 and 430 < b < 550
    network(555)
    assert circuit_region(image, region) is None


@pytest.fixture()
def client():
    from backend.app.server import app

    with TestClient(app) as test_client:
        yield test_client


def test_doc_upload_pages_and_crop(client):
    data = cv2.imencode(".png", np.full((300, 400, 3), 255, np.uint8))[1].tobytes()
    response = client.post("/api/doc", files={"image": ("blank.png", data, "image/png")})
    assert response.status_code == 200
    body = response.json()
    assert body["page_count"] == 1
    page = client.get(body["pages"][0]["url"])
    assert page.status_code == 200 and page.headers["content-type"] == "image/png"
    assert client.get(f"/api/doc/{body['doc_id']}/page/3.png").status_code == 404
    assert client.get("/api/doc/nope").status_code == 404


def test_doc_rejects_garbage(client):
    response = client.post("/api/doc", files={"image": ("x.png", b"not an image", "image/png")})
    assert response.status_code == 415


def test_camera_circuit_keeps_native_crop_and_serves_aligned_analysis_copy(client, monkeypatch):
    image = np.full((1400, 920, 3), 225, np.uint8)
    cv2.line(image, (200, 420), (500, 420), (10, 10, 10), 7)
    x, y, r, b = (140, 260, 700, 650)
    candidate = {"id": "f1", "bbox": [x, y, r, b], "domain": "circuit", "printed_circuit_crop": True}
    monkeypatch.setattr("backend.page.router.find_figures", lambda page: [candidate])
    data = cv2.imencode(".png", image)[1].tobytes()
    doc = client.post("/api/doc", files={"image": ("page.png", data, "image/png")}).json()
    figure = client.post(f"/api/doc/{doc['doc_id']}/page/0/figures").json()["figures"][0]

    def fetch(url):
        return cv2.imdecode(np.frombuffer(client.get(url).content, np.uint8), cv2.IMREAD_GRAYSCALE)

    original, sample = fetch(figure["crop_url"]), fetch(figure["analysis_url"])
    assert original.shape == (b - y, r - x)
    assert sample.shape[1] < original.shape[1]
    sx, sy = sample.shape[1] / original.shape[1], sample.shape[0] / original.shape[0]
    assert abs(sx - sy) < 0.005
    assert sample[round((420 - y) * sy), round((380 - x) * sx)] < 40


def test_pdf_circuit_analysis_copy_keeps_rendered_resolution(client, monkeypatch):
    from PIL import Image

    image = np.full((1400, 990, 3), 255, np.uint8)
    cv2.line(image, (200, 420), (500, 420), (10, 10, 10), 2)
    buffer = io.BytesIO()
    Image.fromarray(image).save(buffer, "PDF", resolution=120)
    captured = {}

    def fake_find(page):
        h, w = page.shape[:2]
        captured["box"] = [w // 8, h // 5, w // 2, h // 2]
        return [{"id": "f1", "bbox": captured["box"], "domain": "circuit", "printed_circuit_crop": True}]

    monkeypatch.setattr("backend.page.router.find_figures", fake_find)
    files = {"image": ("page.pdf", buffer.getvalue(), "application/pdf")}
    doc = client.post("/api/doc", files=files).json()
    figure = client.post(f"/api/doc/{doc['doc_id']}/page/0/figures").json()["figures"][0]

    def fetch(url):
        return cv2.imdecode(np.frombuffer(client.get(url).content, np.uint8), cv2.IMREAD_GRAYSCALE)

    original, sample = fetch(figure["crop_url"]), fetch(figure["analysis_url"])
    x, y, r, b = captured["box"]
    assert original.shape == sample.shape == (b - y, r - x)


def test_phone_session_upload_and_inbox(client):
    session = client.post("/api/phone/session").json()
    assert session["url"].endswith("/phone.html?t=" + session["token"])
    data = cv2.imencode(".jpg", np.full((200, 200, 3), 255, np.uint8))[1].tobytes()
    upload = client.post(
        f"/api/phone/{session['token']}/upload", files={"image": ("p.jpg", data, "image/jpeg")}
    )
    assert upload.status_code == 200
    inbox = client.get(f"/api/phone/{session['token']}/inbox").json()
    assert inbox["next"] == 1 and inbox["items"][0]["doc_id"] == upload.json()["doc_id"]
    assert client.get(f"/api/phone/{session['token']}/inbox?after=1").json()["items"] == []
    assert client.post("/api/phone/forged/upload", files={"image": ("p.jpg", data)}).status_code == 404


def test_lan_guard_blocks_non_phone_paths_from_other_devices():
    from backend.app.lan_guard import PHONE_PATHS

    assert PHONE_PATHS.match("/phone.html")
    assert PHONE_PATHS.match("/api/phone/abc_DEF-12/upload")
    assert not PHONE_PATHS.match("/api/phone/abc/inbox")
    assert not PHONE_PATHS.match("/api/doc")
    assert not PHONE_PATHS.match("/")
    assert not PHONE_PATHS.match("/api/phone/abc/../../doc")
