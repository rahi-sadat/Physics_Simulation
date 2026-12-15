# SPDX-License-Identifier: AGPL-3.0-only
"""Synthetic v2 engine: deterministic pages and boxes equal to rendered ink."""

import numpy as np
import pytest

from circuit_sim.backend.tools.mechanics.common import NAMES
from circuit_sim.backend.tools.mechanics.synth import text as T
from circuit_sim.backend.tools.mechanics.synth.canvas import Canvas, box_from_ss
from circuit_sim.backend.tools.mechanics.synth.scenes import ABSENT_CLASSES, PLAN

try:
    T.check_assets()
    ASSETS = True
except FileNotFoundError:
    ASSETS = False
needs_assets = pytest.mark.skipif(not ASSETS, reason="run render_bangla.mjs first")


def test_element_box_is_exact_ink_of_that_element_only():
    cv = Canvas(200, 120, (255, 255, 255))
    with cv.element("rope") as e:
        e.line([(20, 30), (150, 90)], (0, 0, 0), 2)
    with cv.element(None) as e:  # unlabeled ink never enlarges a labelled box
        e.line([(5, 5), (195, 5)], (0, 0, 0), 2)
    _, records = cv.finish()
    rope = next(r for r in records if r["cls"] == "rope")
    x0, y0, x1, y1 = box_from_ss(rope["box_ss"], cv.ss, 200, 120)
    assert 18 <= x0 <= 20 and 28 <= y0 <= 30 and 150 <= x1 <= 152 and 90 <= y1 <= 92


def test_plan_covers_only_projectile_pendulum_incline():
    assert {k.split("_")[0] for k in PLAN} == {"projectile", "pendulum", "incline"}
    assert set(ABSENT_CLASSES) <= set(NAMES)


@needs_assets
@pytest.mark.parametrize("key", ["projectile_cliff", "pendulum_forces", "incline_block"])
def test_pages_are_deterministic_and_every_box_holds_ink(key):
    from circuit_sim.backend.tools.mechanics.synth.page import render_page

    a = render_page(3, key, 99)
    b = render_page(3, key, 99)
    assert np.array_equal(np.asarray(a[0]), np.asarray(b[0])) and a[1] == b[1]
    image, boxes, info = a
    gray = np.asarray(image.convert("L"), np.int16)
    assert {"text_label"} <= {x["cls"] for x in boxes}
    for x in boxes:
        x0, y0, x1, y1 = [int(round(v)) for v in x["bbox_xyxy"]]
        patch = gray[y0:y1, x0:x1]
        ring = np.concatenate([patch[0], patch[-1], patch[:, 0], patch[:, -1]])
        assert np.abs(patch - np.median(ring)).max() >= 35, x["cls"]
        assert x["visible_fraction"] >= 0.35


@needs_assets
def test_bangla_label_is_shaped_sprite_not_missing_glyphs():
    img = T.render(
        [(" ", "bn:kon"), ("θ", "i"), (" = 30°", "r")], 24, (0, 0, 0), "times", "nirmala"
    )
    alpha = np.asarray(img.split()[3])
    assert alpha.shape[1] > alpha.shape[0] * 3 and alpha.max() == 255
