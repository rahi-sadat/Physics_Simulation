# SPDX-License-Identifier: AGPL-3.0-only
"""Left-facing systems are the same physics mirrored, not unsupported scenes.

Synthetic fixtures with controlled detector boxes and printed label strings.
"""

import pytest

from circuit_sim.backend.domains.mechanics.engine import analyze_mechanics_page
from circuit_sim.backend.tests.mechanics.perception_fixtures import case, mirrored_case

PARAMS = {
    "incline": ["start_position"],
    "projectile_ground": ["launch_angle", "launch_height"],
    "spring_horizontal": ["initial_stretch"],
    "table_pulley": ["initial_displacement"],
    "incline_pulley": ["initial_displacement"],
}


def run(image, detector, reader):
    return analyze_mechanics_page(
        image, {"style": "printed"}, detector=detector, text_reader=reader
    )


@pytest.mark.parametrize("name", list(PARAMS))
def test_mirrored_system_has_same_archetype_and_parameters(name):
    image, truth, detector, reader = case(name)
    base = run(image, detector, reader)
    mirrored = run(*[mirrored_case(name)[i] for i in (0, 2, 3)])
    assert base["scene"]["archetype"] == truth.archetype
    assert mirrored["scene"]["archetype"] == truth.archetype, mirrored["reason"]
    assert mirrored["readiness"]["physics_supported"]
    assert mirrored["provenance"] == "partial"
    assert "direction" not in base["scene"]["params"]
    direction = mirrored["scene"]["params"]["direction"]
    assert direction["number"] == -1 and direction["source"] == "geometry"
    # A flipped raster maps column c to width-1-c while boxes reflect about width,
    # so measured lengths may differ by that pixel plus stroke-fitting noise.
    pixel = 2.5 / base["scene"]["frame"]["px_per_m"]["number"]
    for key in PARAMS[name]:
        a, b = base["scene"]["params"][key], mirrored["scene"]["params"][key]
        # A scale derived from a measured length carries that pixel noise too.
        tolerance = 1.0 if a["unit"] == "deg" else pixel + 0.05 * abs(a["number"])
        assert b["number"] == pytest.approx(a["number"], abs=tolerance), key
    for sf, other in zip(base["scene"]["surfaces"], mirrored["scene"]["surfaces"]):
        if sf["type"] == "incline":
            assert other["angle_deg"]["number"] == pytest.approx(sf["angle_deg"]["number"], abs=1)
            # Stored foot-first: the foot is the lower end on both sides.
            assert other["polyline"][0][1] > other["polyline"][-1][1]
            assert other["polyline"][0][0] > other["polyline"][-1][0]


def test_mirrored_pendulum_and_collision_need_no_direction():
    for name in ("pendulum", "collision"):
        image, _, detector, reader = mirrored_case(name)
        result = run(image, detector, reader)
        assert result["readiness"]["physics_supported"]
        assert "direction" not in result["scene"]["params"]


def test_parallel_incline_line_does_not_replace_the_supporting_slope():
    from circuit_sim.backend.domains.mechanics.validate import incline_of
    from circuit_sim.backend.tools.mechanics.build_fixtures import fixtures

    s = fixtures()["incline_pulley"].model_dump(mode="json", by_alias=True)
    slope = next(v for v in s["surfaces"] if v["type"] == "incline")
    ghost = {**slope, "id": "S_ghost", "polyline": [[x + 40, y - 70] for x, y in slope["polyline"]]}
    s["surfaces"].insert(0, ghost)
    assert incline_of(s)["id"] == slope["id"]
