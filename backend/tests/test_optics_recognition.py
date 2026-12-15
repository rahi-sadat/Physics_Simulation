# SPDX-License-Identifier: AGPL-3.0-only
"""Routing and reconstruction regressions for textbook lens/refraction drawings."""

import cv2
import numpy as np
import pytest

from backend.domains.optics.analysis import associate, compile_scene
from backend.domains.optics.recognition import complete_optics_box, recover_lenses
from backend.page import figures
from backend.page.layout_detector import PageLayout, Region


def lens_diagram(kind="convex_lens", filled=True):
    image = np.full((360, 600, 3), 255, np.uint8)
    ys = np.arange(65, 296)
    t = (ys - 180) / 115
    half = 5 + 23 * (1 - t * t) if kind == "convex_lens" else 14 + 15 * t * t
    points = np.array([*zip(300 - half, ys), *zip((300 + half)[::-1], ys[::-1])], np.int32)
    cv2.fillPoly(image, [points], (210, 205, 185) if filled else (255, 255, 255))
    cv2.polylines(image, [points], True, (25, 25, 25), 2)
    cv2.line(image, (25, 180), (575, 180), (20, 20, 20), 2)
    cv2.arrowedLine(image, (100, 180), (100, 110), (20, 20, 20), 2)
    cv2.line(image, (100, 110), (300, 110), (190, 40, 30), 2)
    cv2.line(image, (300, 110), (530, 250), (190, 40, 30), 2)
    return image


def refraction_diagram():
    image = np.full((360, 500, 3), 255, np.uint8)
    image[180:] = (255, 250, 220)
    cv2.line(image, (20, 180), (480, 180), (20, 20, 20), 2)
    for y in range(35, 330, 14):
        cv2.line(image, (250, y), (250, y + 6), (20, 20, 20), 2)
    cv2.arrowedLine(image, (75, 55), (250, 180), (20, 20, 220), 2, tipLength=0.15)
    cv2.arrowedLine(image, (250, 180), (315, 320), (20, 20, 220), 2, tipLength=0.15)
    return image


@pytest.mark.parametrize("kind", ["convex_lens", "concave_lens"])
@pytest.mark.parametrize("filled", [True, False])
def test_missed_lens_recovered_from_printed_shape(kind, filled):
    found = recover_lenses(lens_diagram(kind, filled), [])
    assert [d["kind"] for d in found] == [kind]
    assert abs((found[0]["bbox"][0] + found[0]["bbox"][2]) / 2 - 300) < 3


def test_stems_and_rectangular_blocks_are_not_lenses():
    image = np.full((360, 600, 3), 255, np.uint8)
    cv2.rectangle(image, (270, 70), (330, 290), (50, 50, 50), -1)
    cv2.line(image, (20, 180), (580, 180), (0, 0, 0), 2)
    assert not recover_lenses(image, [])


def test_tinted_lens_occluding_the_axis_is_still_recognised():
    image = lens_diagram()
    cv2.ellipse(image, (300, 180), (29, 115), 0, 0, 360, (210, 205, 185), -1)
    found = recover_lenses(image, [])
    assert len(found) == 1 and found[0]["kind"] == "convex_lens"


def test_empty_document_layout_can_be_recovered_by_an_observed_lens_and_object(monkeypatch):
    monkeypatch.setattr(
        "backend.page.layout_detector.detect_page_layout", lambda *args: PageLayout(True)
    )
    monkeypatch.setattr(figures, "_detect", lambda *args: [])
    monkeypatch.setattr(figures, "_text_cues", lambda image: ({}, ""))
    monkeypatch.setattr(figures, "text_boxes", lambda image: [])
    found = figures.find_figures(lens_diagram())
    assert len(found) == 1 and found[0]["domain"] == "optics"
    assert found[0]["objects"]["convex_lens"] == 1


def test_false_confident_mechanics_still_reads_optical_labels(monkeypatch):
    calls = []
    monkeypatch.setattr(
        figures,
        "_detect",
        lambda domain, crop: (
            [
                {"kind": "ball", "bbox": [20 + i * 35, 70, 34 + i * 35, 84], "confidence": 0.95}
        for i in range(25)
            ]
            if domain == "mechanics"
            else []
        ),
    )
    monkeypatch.setattr(
        figures,
        "_text_cues",
        lambda crop: (calls.append(True) or {"optics": 2.0}, "convex lens ray diagram"),
    )
    result = figures.route(lens_diagram())
    assert calls
    assert result["domain"] == "optics"
    assert result["objects"]["convex_lens"] == 1


def test_crop_keeps_the_removed_optics_heading_as_domain_evidence(monkeypatch):
    monkeypatch.setattr(
        figures,
        "_detect",
        lambda domain, crop: (
            [
                {"kind": "ball", "confidence": 0.9, "bbox": [25 + i * 50, 35, 35 + i * 50, 45]}
                for i in range(3)
            ]
            if domain == "mechanics"
            else []
        ),
    )
    monkeypatch.setattr(figures, "_text_cues", lambda crop: ({}, ""))
    result = figures.route(np.full((180, 300, 3), 255, np.uint8), context="convex lens ray diagram")
    assert result["domain"] == "optics"
    assert result["text_cues"]["optics"] >= 2


def test_refraction_without_detector_class_survives_page_pipeline(monkeypatch):
    image = refraction_diagram()
    monkeypatch.setattr(figures, "_detect", lambda *args: [])
    monkeypatch.setattr(figures, "_text_cues", lambda crop: ({"optics": 0.9}, "normal air glass"))
    monkeypatch.setattr(figures, "text_boxes", lambda image: [])
    monkeypatch.setattr(
        "backend.page.layout_detector.detect_page_layout",
        lambda *args: PageLayout(True, [Region("image", 0.95, (0, 0, 500, 360))]),
    )
    found = figures.find_figures(image)
    assert len(found) == 1
    assert found[0]["domain"] == "optics"
    assert found[0]["objects"] == {"interface": 1}


def test_refraction_geometry_recovers_incident_ray_without_numeric_indices(monkeypatch):
    from backend.domains.optics import analysis

    monkeypatch.setattr(analysis, "detect", lambda image: [])
    monkeypatch.setattr(analysis, "read_text", lambda image: [])
    monkeypatch.setenv("OPTICS_SAM", "0")
    result = analysis.analyze(refraction_diagram(), lambda *args: None)
    (element,) = result["scene"]["elements"]
    assert element["kind"] == "interface"
    assert abs(element["rayTarget"]["y"] - 180) < 4
    assert element["rayOrigin"]["x"] < 250
    assert element["rayOrigin"]["y"] < 180


def test_connected_printed_image_arrow_extends_truncated_crop():
    image = lens_diagram()
    cv2.arrowedLine(image, (520, 180), (520, 250), (20, 20, 20), 2)
    box = complete_optics_box(image, [40, 50, 400, 310], anchors=[[272, 65, 328, 295]])
    assert box[2] >= 575
    assert box[3] >= 295


def test_focal_fit_keeps_initial_image_at_printed_2f_position():
    element = {
        "id": "lens",
        "kind": "convex_lens",
        "x": 300.0,
        "y": 180.0,
        "slope": 0.0,
        "aperture": 230.0,
        "provenance": {},
        "object_arrow": {"x": 100.0, "height": -70.0},
        "image_arrow": {"x": 500.0, "height": 70.0},
        "focal_markers": [{"value": 108.0}, {"value": 102.0}],
    }
    scene = compile_scene([element], 600, 360)
    assert scene["elements"][0]["focal"] == 100.0


def test_object_at_focus_uses_arrow_base_instead_of_offset_text_center():
    element = {
        "id": "lens",
        "kind": "convex_lens",
        "x": 300.0,
        "y": 180.0,
        "slope": 0.0,
        "aperture": 230.0,
        "provenance": {},
        "object_arrow": {"x": 200.0, "height": -70.0},
    }
    readings = [{"id": "f", "text": "F1", "bbox": [193.0, 188.0, 219.0, 205.0], "confidence": 0.99}]
    associate([element], readings, 600)
    scene = compile_scene([element], 600, 360)
    assert scene["elements"][0]["focal"] == 100.0


def test_compound_lens_system_does_not_claim_single_lens_simulation():
    from backend.page.suitability import reconstruction_issue

    elements = [
        {
            "id": str(i),
            "kind": "convex_lens",
            "x": 200.0 + i * 200,
            "y": 180.0,
            "slope": 0.0,
            "provenance": {},
        }
        for i in range(2)
    ]
    scene = compile_scene(elements, 600, 360)
    assert "multiple optical elements" in reconstruction_issue("optics", {"scene": scene})


def test_medium_label_spelling_does_not_fit_a_false_refractive_index():
    from backend.domains.optics.interface import _side_indices

    values = _side_indices(
        [
            {"text": "Air", "bbox": [200, 120, 250, 145]},
            {"text": "Watter", "bbox": [200, 190, 270, 220]},
        ],
        180,
    )
    assert values[-1][0] == 1.0
    assert values[1][0] == 1.33
