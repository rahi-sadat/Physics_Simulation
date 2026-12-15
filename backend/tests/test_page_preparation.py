# SPDX-License-Identifier: AGPL-3.0-only
"""Regression checks for progressive PDFs and page simulation acceptance."""

import io

import cv2
import numpy as np
from PIL import Image

from backend.page.store import DocStore, page_bytes
from backend.page.suitability import reconstruction_issue, split_networks


def test_pdf_renders_only_requested_pages_and_reuses_full_render():
    files = [Image.new("RGB", (320, 440), color) for color in ("white", "blue", "red", "green")]
    data = io.BytesIO()
    files[0].save(data, "PDF", save_all=True, append_images=files[1:])
    store = DocStore()
    key = store.ingest(data.getvalue(), "chapter.pdf", "upload")
    doc = store.get(key)
    assert store.summary(key)["total_pages"] == 4
    assert all("png" not in page for page in doc["pages"])
    thumbnail = cv2.imdecode(np.frombuffer(page_bytes(doc, 2, True), np.uint8), cv2.IMREAD_COLOR)
    assert max(thumbnail.shape[:2]) == 224
    assert all("png" not in page for page in doc["pages"])
    full = page_bytes(doc, 0)
    assert page_bytes(doc, 0) is full
    assert all("png" not in page for page in doc["pages"][1:])
    doc["pdf"].close()


def test_missing_values_and_supported_mechanics_repairs_can_simulate():
    part = {"value": {"status": "assumed"}, "terminals": [{"node": "A"}, {"node": "B"}]}
    assert reconstruction_issue("circuit", {"netlist": {"components": [part, part]}}) is None
    assert reconstruction_issue(
        "circuit", {"provenance": "demo_fallback", "netlist": {"components": [part, part]}}
    )
    result = {
        "provenance": "partial",
        "scene": {"archetype": "incline_block"},
        "readiness": {"physics_supported": True},
        "diagnostics": {
            "completion": {"archetype": "incline_block"},
            "detections": [{"type": "incline"}, {"type": "ball"}],
        },
    }
    assert reconstruction_issue("mechanics", result) is None
    result["diagnostics"]["detections"] = [{"type": "text_label"}]
    assert reconstruction_issue("mechanics", result)
    assert reconstruction_issue("optics", {"scene": {"elements": []}})


def test_two_networks_split_but_a_connecting_wire_keeps_one_diagram():
    crop = np.full((150, 400, 3), 255, np.uint8)
    detections = []
    for x in (10, 220):
        cv2.rectangle(crop, (x, 25), (x + 165, 128), (0, 0, 0), 3)
        for y in (25, 128):
            detections.append({"bbox": [x + 60, y - 4, x + 80, y + 4]})
    assert len(split_networks(crop, detections)) == 2
    cv2.line(crop, (175, 80), (220, 80), (0, 0, 0), 2)
    assert not split_networks(crop, detections)


def test_separate_optical_axes_can_split_but_a_shared_axis_stays_together():
    crop = np.full((290, 520, 3), 255, np.uint8)
    detections = []
    for x, y in [(20, 70), (280, 210)]:
        cv2.line(crop, (x, y), (x + 210, y), (0, 0, 0), 2)
        for offset, kind in [(45, "object_arrow"), (140, "convex_lens")]:
            cv2.line(crop, (x + offset, y - 30), (x + offset, y + 30), (0, 0, 0), 2)
            detections.append(
                {"kind": kind, "bbox": [x + offset - 3, y - 30, x + offset + 3, y + 30]}
            )
    assert len(split_networks(crop, detections, "optics")) == 2
    for part in detections[2:]:
        part["bbox"][1] -= 140
        part["bbox"][3] -= 140
    assert not split_networks(crop, detections, "optics")

def test_cached_figure_reports_original_analysis_duration(monkeypatch):
    import json
    import gzip
    from types import SimpleNamespace
    from backend.page import router

    calls = []
    def analyze(*args, **kwargs):
        calls.append(True)
        return {"scene": {"elements": [{"kind": "slab"}]}}

    doc = {"figure_versions": {0: "v1"}, "figures": {0: [{"id": "f1", "bbox": [0, 0, 8, 8]}]}}
    monkeypatch.setattr(router, "_doc", lambda key: doc)
    monkeypatch.setattr(router, "_page_image", lambda *args: np.zeros((8, 8, 3), np.uint8))
    clock = iter([100., 104.375])
    monkeypatch.setattr(router, "time", SimpleNamespace(perf_counter=lambda: next(clock)))
    monkeypatch.setattr("backend.app.analysis.run_analysis", analyze)
    args = ("doc", 0, "f1", "optics", "v1")
    first = router.prepare_figure(*args, summary=True)
    result = router.prepare_figure(*args)
    reopened = router.prepare_figure(*args, summary=True)
    assert json.loads(gzip.decompress(result.body))["scene"]["elements"]
    assert first["analysis_seconds"] == reopened["analysis_seconds"] == 4.375
    assert len(calls) == 1
