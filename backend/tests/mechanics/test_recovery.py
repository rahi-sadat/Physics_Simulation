# SPDX-License-Identifier: AGPL-3.0-only
"""Pixel recovery of missed classes is measured ink with its own provenance."""

import cv2
import numpy as np

from circuit_sim.backend.domains.mechanics.detect import Detection
from circuit_sim.backend.domains.mechanics.engine import analyze_mechanics_page
from circuit_sim.backend.domains.mechanics.recovery import recover, recover_floor, recover_pivot
from circuit_sim.backend.tests.mechanics.perception_fixtures import case


def test_pivot_recovered_from_rod_end_on_support_line_only():
    image, _, detector, _ = case("pendulum")
    boxes = [d for d in detector(image) if d.type != "pivot"]
    found = recover_pivot(image, boxes)
    assert found and found["warning"] == "pivot_recovered"
    truth = next(d for d in detector(image) if d.type == "pivot")
    cx, cy = (truth.bbox[0] + truth.bbox[2]) / 2, (truth.bbox[1] + truth.bbox[3]) / 2
    rx, ry = (
        (found["detection"].bbox[0] + found["detection"].bbox[2]) / 2,
        (found["detection"].bbox[1] + found["detection"].bbox[3]) / 2,
    )
    assert abs(rx - cx) < 6 and abs(ry - cy) < 6
    assert found["detection"].confidence <= 0.6
    # Erase the support line: the same rod end no longer justifies a pivot.
    ceiling = next(d for d in boxes if d.type == "ceiling")
    blank = image.copy()
    x0, y0, x1, y1 = map(int, ceiling.bbox)
    blank[y0 - 4 : y1 + 4, x0 - 4 : x1 + 4] = 255
    without = [d for d in boxes if d.type != "ceiling"]
    assert recover_pivot(blank, without) is None


def test_floor_recovered_from_line_above_hatching_not_from_hatching_alone():
    image = np.full((300, 500, 3), 255, np.uint8)
    cv2.line(image, (40, 220), (460, 220), (30, 30, 30), 2)
    for x in range(52, 460, 15):
        cv2.line(image, (x, 223), (x - 7, 231), (30, 30, 30), 1)
    cv2.rectangle(image, (120, 170), (170, 220), (30, 30, 30), 2)
    detections = [
        Detection("a", "cart", [120, 170, 170, 220], 0.9),
        Detection("b", "ground_hatch", [45, 221, 460, 232], 0.8),
    ]
    (found,) = recover_floor(image, detections)
    assert found["warning"] == "floor_recovered"
    a, b = found["detection"].bbox[1], found["detection"].bbox[3]
    assert abs((a + b) / 2 - 220) < 2.5
    assert found["method"] == "line_above_ground_hatch"
    hatch_only = image.copy()
    hatch_only[216:223, :] = 255
    assert recover_floor(hatch_only, detections) == []
    rows, report = recover(image, detections)
    assert len(rows) == 3 and report[0]["source"] == "recovered"


def test_missed_table_top_is_recovered_even_when_the_ground_floor_was_detected():
    image = np.full((320, 500, 3), 255, np.uint8)
    for y in (120, 280):
        cv2.line(image, (40, y), (300 if y == 120 else 460, y), (30, 30, 30), 2)
        for x in range(52, 300 if y == 120 else 460, 15):
            cv2.line(image, (x, y + 3), (x - 7, y + 11), (30, 30, 30), 1)
    detections = [
        Detection("g", "floor", [40, 277, 460, 283], 0.9),
        Detection("h1", "ground_hatch", [45, 281, 460, 292], 0.8),
        Detection("h2", "ground_hatch", [45, 121, 300, 132], 0.8),
    ]
    found = recover_floor(image, detections)
    assert len(found) == 1  # the ground floor's own hatching is not re-recovered
    a, b = found[0]["detection"].bbox[1], found[0]["detection"].bbox[3]
    assert abs((a + b) / 2 - 120) < 2.5


def test_recovered_box_is_visible_in_result_with_warning_and_partial_provenance():
    image, truth, detector, reader = case("pendulum")
    boxes = [d for d in detector(image) if d.type != "pivot"]
    result = analyze_mechanics_page(
        image, {"style": "printed"}, detector=lambda *a, **k: list(boxes), text_reader=reader
    )
    assert result["scene"]["archetype"] == "pendulum"
    assert result["provenance"] == "partial"
    assert any(w["code"] == "pivot_recovered" for w in result["warnings"])
    assert any(d["source"] == "recovered" for d in result["diagnostics"]["detections"])
    assert result["diagnostics"]["evidence"]["recovered"][0]["method"] == "rod_end_on_support"


def test_short_link_box_extends_only_along_ink_that_reaches_the_body():
    from circuit_sim.backend.domains.mechanics.recovery import extend_links

    image = np.full((200, 400, 3), 255, np.uint8)
    cv2.rectangle(image, (60, 80), (120, 120), (30, 30, 30), 2)
    cv2.line(image, (120, 100), (340, 100), (30, 30, 30), 2)
    body = Detection("b", "block", [59, 79, 121, 121], 0.9)
    rope = Detection("r", "rope", [150, 96, 340, 104], 0.9)
    rows, report = extend_links(image, [body, rope])
    extended = next(d for d in rows if d.id == "r")
    assert extended.bbox[0] <= 121 and report[0]["method"] == "link_box_extended_along_ink"
    blank = image.copy()
    blank[90:110, 124:148] = 255  # the drawn rope really stops short of the body
    rows, report = extend_links(blank, [body, rope])
    assert next(d for d in rows if d.id == "r").bbox == rope.bbox and not report
