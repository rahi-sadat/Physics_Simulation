# SPDX-License-Identifier: AGPL-3.0-only
"""Image-space regressions on generated diagrams independent of checkpoint predictions."""

import cv2
import numpy as np
import pytest
from types import SimpleNamespace
from pathlib import Path

from backend.domains.mechanics.flight_path import measure, register_flight
from backend.domains.mechanics.geometry import fit_line
from backend.domains.mechanics.outlines import outline
from backend.domains.mechanics.relationships import pulley_runs
from backend.page.figures import _page_furniture


def test_user_dashed_projectile_is_not_discarded_for_the_solid_ground_line():
    image = cv2.imread(str(Path(__file__).parent / "assets/user-projectile-dashed.png"))
    assert image is not None
    # Native figure crop and model box from the reported upload. Its continuous
    # floor is stronger evidence for a straight line than the dashed arc is for
    # any one quadratic hypothesis; rejecting that line must not discard the arc.
    image = image[207:792, 43:1418]
    fit = measure(image, [89.14, 127.89, 1257.95, 547.46], [105.5, 543.5])
    points = np.asarray(fit["points"])
    assert points[-1, 0] > 1220
    assert np.interp(704, points[:, 0], points[:, 1]) == pytest.approx(143, abs=10)
    assert points[-1, 1] == pytest.approx(544, abs=8)

    scene = dict(
        bodies=[dict(id="B1", type="ball", anchor=[105.5, 543.5],
                     bbox=[85, 525, 124, 562], mask=[])],
        forces=[],
        annotations=[
            dict(id="trajectory_D4", geometry=dict(points=fit["points"])),
            dict(id="velocity_D6", geometry=dict(points=[[107, 540], [302, 264]])),
        ],
    )
    register_flight(scene, {"trajectory_D4": fit})
    track = scene["annotations"][0]
    assert track["id"].startswith("trajectory_printed_")
    assert track["geometry"]["points"][0] == [105.5, 543.5]
    assert track["geometry"]["points"][-1][0] > 1220


@pytest.mark.parametrize("colour", [(20, 20, 20), (150, 25, 160)])
@pytest.mark.parametrize("reverse", [False, True])
def test_dashed_flight_keeps_launch_apex_and_landing(colour, reverse):
    image = np.full((190, 360, 3), 242, np.uint8)
    x = np.arange(30, 331)
    y = np.rint(56 + 0.0033 * (x - 170) ** 2).astype(int)
    points = np.column_stack((x, y)).astype(np.int32)
    for offset in range(0, len(points), 14):
        cv2.polylines(image, [points[offset : offset + 10]], False, colour, 2)
    cv2.line(image, (10, 158), (349, 158), (12, 12, 12), 2)
    cv2.putText(image, "R", (180, 145), cv2.FONT_HERSHEY_SIMPLEX, 0.8, (20, 20, 20), 2)
    fit = measure(image, [27, 42, 334, 166])
    pts = np.array(fit["points"])
    assert np.max(np.abs(pts[:, 1] - (56 + 0.0033 * (pts[:, 0] - 170) ** 2))) < 5

    ends = [(int(x[0]), int(y[0])), (int(x[-1]), int(y[-1]))]
    start, end = ends[::-1] if reverse else ends
    bodies = [
        dict(id=ref, type="ball", anchor=[a, b], bbox=[a - 6, b - 6, a + 6, b + 6], mask=[])
        for ref, (a, b) in zip(("launch", "landing"), (start, end))
    ]
    scene = dict(
        bodies=bodies,
        forces=[],
        annotations=[
            dict(id="trajectory_D1", geometry=dict(points=fit["points"])),
            dict(
                id="velocity_D2",
                geometry=dict(points=[start, [start[0] + (-15 if reverse else 15), start[1] - 10]]),
            ),
        ],
    )
    register_flight(scene, {"trajectory_D1": fit})
    track = scene["annotations"][0]
    assert track["id"].startswith("trajectory_printed_")
    assert track["geometry"]["points"][0] == list(start)
    assert track["geometry"]["points"][-1] == list(end)
    assert [body["id"] for body in scene["bodies"]] == ["launch"]
    assert scene["annotations"][-1]["id"] == "landing_mark_landing"


def test_straight_hatching_does_not_establish_a_flight_path():
    image = np.full((160, 380, 3), 248, np.uint8)
    cv2.line(image, (5, 85), (365, 85), (0, 0, 0), 3)
    for x in range(10, 360, 12):
        cv2.line(image, (x - 4, 93), (x + 4, 85), (0, 0, 0), 1)
    with pytest.raises(ValueError, match="unmeasured"):
        measure(image, [0, 0, 380, 160])


def test_block_outline_excludes_connected_force_arrow_on_a_sloped_surface():
    image = np.full((220, 320, 3), 240, np.uint8)
    rect = cv2.boxPoints(((158, 110), (80, 46), -24)).round().astype(np.int32)
    cv2.fillConvexPoly(image, rect, (120, 180, 245))
    cv2.polylines(image, [rect], True, (15, 15, 15), 3)
    cv2.arrowedLine(image, (158, 110), (128, 43), (35, 90, 30), 3)
    lo, hi = rect.min(axis=0) - 3, rect.max(axis=0) + 4
    _, poly = outline(image, [*lo, *hi], "block", [(10, 200), (300, 71)])
    contour = np.array(poly, np.float32)
    expected = np.zeros(image.shape[:2], np.uint8)
    cv2.fillConvexPoly(expected, rect, 1)
    cv2.polylines(expected, [rect], True, 1, 3)
    actual = np.zeros_like(expected)
    cv2.fillConvexPoly(actual, np.rint(contour).astype(np.int32), 1)
    assert (actual & expected).sum() / (actual | expected).sum() > 0.9
    assert cv2.pointPolygonTest(contour, (128, 43), False) < 0


def test_page_furniture_keeps_graphics_and_suppresses_ocr_only_region():
    image = np.full((210, 420, 3), 255, np.uint8)
    cv2.putText(image, "abcd efgh ijkl", (14, 40), cv2.FONT_HERSHEY_SIMPLEX, 1, (0, 0, 0), 2)
    cv2.polylines(image, [np.int32([[70, 180], [340, 180], [70, 95]])], True, (0, 0, 0), 3)
    assert _page_furniture(image, (8, 10, 310, 56), [(10, 12, 304, 52)])
    assert not _page_furniture(image, (45, 85, 365, 197), [])


def test_rough_filled_ramp_uses_the_printed_edge_through_an_occlusion():
    rng = np.random.default_rng(813)
    image = np.full((210, 420, 3), 250, np.uint8)
    ramp = np.array([[25, 178], [395, 53], [395, 178]], np.int32)
    area = np.zeros(image.shape[:2], np.uint8)
    cv2.fillConvexPoly(area, ramp, 1)
    image[area > 0] = rng.integers(120, 208, size=(area.sum(), 1), dtype=np.uint8)
    cv2.polylines(image, [ramp], True, (15, 15, 15), 4)
    fit = fit_line(image, [10, 32, 409, 191], [[170, 76, 235, 143]], orientation="incline")
    for x, y in fit["points"]:
        assert abs(y - (178 - (x - 25) * 125 / 370)) < 3


@pytest.mark.parametrize("mirror", [False, True])
def test_separate_tangent_rope_segments_form_one_constraint_in_either_orientation(mirror):
    image = np.full((220, 360, 3), 255, np.uint8)

    def point(x, y):
        return [359 - x if mirror else x, y]

    def box(x0, y0, x1, y1):
        xs = sorted([point(x0, y0)[0], point(x1, y1)[0]])
        return [xs[0], y0, xs[1], y1]

    def block(ref, x, y):
        return dict(
            id=ref,
            anchor=point(x, y),
            bbox=box(x - 15, y - 10, x + 15, y + 10),
            mask=[
                point(x - 15, y - 10),
                point(x + 15, y - 10),
                point(x + 15, y + 10),
                point(x - 15, y + 10),
            ],
        )

    scene = dict(
        pulleys=[dict(center=point(240, 75), radius_px=20)],
        surfaces=[dict(type="incline")],
        bodies=[block("s", 95, 145), block("h", 260, 157)],
    )
    ropes = []
    for x, y, a, b in [(95, 145, 229, 58), (260, 75, 260, 157)]:
        cv2.line(image, point(x, y), point(a, b), (0, 0, 0), 3)
        ropes.append(
            SimpleNamespace(
                type="rope", bbox=box(min(x, a) - 4, min(y, b) - 4, max(x, a) + 4, max(y, b) + 4)
            )
        )
    link = pulley_runs(image, scene, ropes)
    assert link and (link["a"]["ref"], link["b"]["ref"]) == ("s", "h")
    arc = np.asarray(link["polyline"][1:-1])
    assert np.allclose(np.linalg.norm(arc - point(240, 75), axis=1), 20)
