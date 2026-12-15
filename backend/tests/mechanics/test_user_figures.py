# SPDX-License-Identifier: AGPL-3.0-only
"""Regressions from user-reported textbook figures (2026-11-21).

Fig. 2 (simple pendulum, string at ~22 deg, legend "L = 20 cm, θ = 30°") and
Fig. 4 (block on a 30° incline with a "2 m" dimension line along the slope).
"""

import cv2
import numpy as np

from backend.domains.mechanics import geometry
from backend.domains.mechanics.associate import sole_length_path
from backend.domains.mechanics.fast_ocr import HATCH
from backend.domains.mechanics.relationships import body_endpoints


def test_diagonal_string_traces_as_one_piece_reaching_the_bob():
    image = np.full((900, 700, 3), 255, np.uint8)
    pivot, top_of_bob, centre = (333, 101), (598, 748), (612, 792)
    cv2.line(image, pivot, top_of_bob, (0, 0, 0), 4)
    cv2.circle(image, centre, 47, (0, 0, 0), 4)
    bob_box = [centre[0] - 50, centre[1] - 50, centre[0] + 50, centre[1] + 50]
    fit = geometry.trace(image, [326, 109, 615, 758], [bob_box], anchors=[list(pivot)])
    longest = max(fit["segments"], key=len)
    # The morphological skeleton broke this 4 px diagonal into ~15 px pieces.
    assert len(longest) > 550
    angles = np.linspace(0, 2 * np.pi, 48, endpoint=False)
    bob = dict(
        id="B1",
        mask=[[centre[0] + 47 * np.cos(a), centre[1] + 47 * np.sin(a)] for a in angles],
    )
    assert body_endpoints(np.array(fit["points"]), [bob])


def test_far_printed_length_belongs_only_to_a_string_or_a_slope():
    scene = dict(
        links=[dict(id="L1", type="rope"), dict(id="L2", type="spring")],
        surfaces=[dict(id="S1", type="incline"), dict(id="S2", type="floor")],
    )
    assert sole_length_path(scene, "links.L1.length_m")
    assert sole_length_path(scene, "surfaces.S1.length_m")
    assert not sole_length_path(scene, "links.L2.length_m")
    assert not sole_length_path(scene, "surfaces.S2.length_m")
    assert not sole_length_path(scene, "bodies.B1.mass")


def test_weak_mixed_line_is_reread_from_its_latin_tail(monkeypatch):
    from backend.domains.mechanics import fast_ocr

    image = np.full((90, 560, 3), 255, np.uint8)
    cv2.rectangle(image, (10, 30), (250, 60), (0, 0, 0), -1)  # stands in for Bangla words
    cv2.rectangle(image, (300, 30), (540, 60), (0, 0, 0), -1)  # "L = 20 cm"

    def fake(crop):
        # The full line is unreadable; from the second word on it reads cleanly.
        return ("L = 20 cm", 0.97) if crop.shape[1] < 300 else ("002= 3201", 0.55)

    monkeypatch.setattr(fast_ocr, "recognise", fake)
    row = dict(text="002= 3201", bbox=[0.0, 0.0, 560.0, 90.0], confidence=0.55)
    fast_ocr.reread_tail(image, row)
    assert row["text"] == "L = 20 cm"
    assert row["bbox"][0] >= 290 and row["engine"] == "rapidocr-page-reread"


def test_ceiling_hatching_read_as_text_is_dropped():
    for text in ("11111111", "//////", "lllll"):
        assert HATCH.fullmatch(text)
    for text in ("20 cm", "11", "1.1 m", "θ = 30°"):
        assert not HATCH.fullmatch(text)
