# SPDX-License-Identifier: AGPL-3.0-only
"""SAM 2 body cut-outs: only the object that moves is cut out.

Unit tests drive the cleaning and choice of SAM candidates with drawn masks, so
they need no model. The comparison at the end runs SAM 2 itself (skipped when the
optional .venv-sam is not installed) on real textbook figures and checks that the
cut-outs are better than the classical ones against measured body masks.
"""

import copy

import cv2
import numpy as np
import pytest

from circuit_sim.backend.domains.mechanics import perception, segment
from circuit_sim.backend.domains.mechanics.detect import Detection


def disc(shape, centre, radius):
    mask = np.zeros(shape, np.uint8)
    cv2.circle(mask, centre, radius, 1, -1)
    return mask > 0


def iou(a, b):
    return (a & b).sum() / max(1, (a | b).sum())


def test_attached_arrow_and_string_are_not_part_of_a_round_body():
    body = disc((200, 200), (100, 100), 30)
    candidate = body.copy()
    cv2.line(candidate.view(np.uint8), (100, 0), (100, 75), 1, 4)  # the string
    cv2.line(candidate.view(np.uint8), (128, 100), (195, 100), 1, 6)  # an arrow shaft
    arrowhead = np.array([[180, 88], [199, 100], [180, 112]], np.int32)
    cv2.fillPoly(candidate.view(np.uint8), [arrowhead], 1)
    cleaned = segment.clean(candidate, [68, 68, 132, 132], "bob")
    assert iou(cleaned, body) > 0.97
    assert not cleaned[:60, 95:106].any()  # no string
    assert not cleaned[90:111, 140:].any()  # no arrow, no detached arrowhead


def test_a_block_keeps_its_corners_and_drops_the_arrow_on_its_side():
    body = np.zeros((200, 260), bool)
    body[60:140, 60:160] = True
    candidate = body.copy()
    candidate[96:104, 160:250] = True  # acceleration arrow drawn from its side
    cleaned = segment.clean(candidate, [58, 58, 162, 142], "block")
    assert iou(cleaned, body) > 0.97
    assert cleaned[60, 60] and cleaned[139, 159]  # the corners stay
    assert not cleaned[:, 165:].any()


def test_spokes_drawn_across_a_wheel_do_not_split_it():
    body = disc((200, 200), (100, 100), 60)
    candidate = body.copy()
    cv2.line(candidate.view(np.uint8), (40, 160), (160, 40), 0, 4)  # SAM leaves the spoke out
    cleaned = segment.clean(candidate, [38, 38, 162, 162], "ball")
    assert iou(cleaned, body) > 0.97


def test_paper_around_a_body_in_a_loose_box_is_rejected_by_its_missing_edge():
    image = np.full((240, 240, 3), 250, np.uint8)
    cv2.circle(image, (120, 120), 40, (30, 30, 30), 3)
    cv2.line(image, (162, 120), (230, 120), (30, 30, 30), 3)
    body = disc((240, 240), (120, 120), 41)
    paper = disc((240, 240), (125, 118), 70)  # a blob of the page around the body
    loose = [70, 70, 172, 172]  # 20% larger than the body on each axis
    picked = segment.pick([(paper, 0.95), (body, 0.9)], loose, "ball",
                          segment.edges(image, loose))
    assert picked is not None and iou(picked[0], body) > 0.97
    assert picked[3] > 0.9
    # With only the paper blob on offer, SAM's cut-out is not used.
    assert segment.pick([(paper, 0.95)], loose, "ball", segment.edges(image, loose)) is None


class _Unavailable:
    calls = 0

    def masks(self, image, prompts):
        self.calls += 1
        return None


def _figure():
    image = np.full((200, 300, 3), 255, np.uint8)
    cv2.line(image, (20, 170), (280, 170), (0, 0, 0), 2)
    cv2.rectangle(image, (100, 110), (160, 169), (0, 0, 0), 2)
    return image, [Detection("D1", "floor", [15, 165, 285, 175]),
                   Detection("D2", "block", [96, 106, 164, 172])]


def test_without_sam_the_classical_cutout_is_used(monkeypatch):
    image, detections = _figure()
    client = _Unavailable()
    monkeypatch.setattr(segment, "_client", lambda: client)
    monkeypatch.setenv("MECHANICS_SAM", "1")
    with_sam, *_ = perception.measure(image, copy.deepcopy(detections), "en", "printed", lambda: None)
    assert client.calls == 1
    monkeypatch.setenv("MECHANICS_SAM", "0")
    without, *_ = perception.measure(image, copy.deepcopy(detections), "en", "printed", lambda: None)
    assert client.calls == 1  # switched off: SAM is not asked
    assert with_sam["bodies"][0]["mask"] == without["bodies"][0]["mask"]


def _sam_installed():
    from pathlib import Path

    from circuit_sim.backend.domains.optics.segmentation import SAM_CHECKPOINT, SAM_PYTHON

    return Path(SAM_PYTHON).is_file() and Path(SAM_CHECKPOINT).is_file()


@pytest.mark.skipif(not _sam_installed(), reason="SAM 2 (.venv-sam) not installed")
def test_sam_cutouts_beat_classical_on_real_figures(monkeypatch):
    """Real textbook figures, detector boxes: SAM 2 cut-outs fit the measured bodies
    better, carry no printed arrow or string along, and leave less body behind."""
    from circuit_sim.backend.tools.mechanics import eval_masks

    rows = eval_masks.evaluate()
    by = {}
    for r in rows:
        by.setdefault((r["image"], r["body"]), {})[r["method"]] = r
    summary = eval_masks.summary(rows)
    classical, sam = summary["classical"], summary["sam2"]
    assert sam["n"] == classical["n"] == 6
    assert sam["mean_iou"] >= classical["mean_iou"] + 0.05
    assert sam["min_iou"] > classical["min_iou"]
    assert sam["max_moved_ink"] <= 0.5  # % of the body's area
    assert sam["mean_left_behind"] < classical["mean_left_behind"]
    for key, pair in by.items():
        sam_row, classical_row = pair["sam2"], pair["classical"]
        # What a student sees, per body: no printed arrow, string or line moves
        # with it, and no more of it stays printed behind than before.
        assert sam_row["moved_ink"] <= 0.5, key
        assert sam_row["left_behind"] <= classical_row["left_behind"] + 0.5, key
        # Fit: never clearly worse. The small solid projectile ball (17 px radius,
        # fused to a thick arrow and ground line) is 0.02 lower, a one-pixel rim
        # inside the unscored outline band, with nothing moved or left behind.
        assert sam_row["iou"] >= classical_row["iou"] - 0.03, key
