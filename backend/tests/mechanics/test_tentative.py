# SPDX-License-Identifier: AGPL-3.0-only
"""Missing evidence yields a flagged tentative interpretation; conflicts stay unsupported.

Synthetic fixtures only. A tentative scene is never reported as extracted.
"""

import copy

import pytest

from circuit_sim.backend.domains.mechanics.archetypes import (
    CONFLICTING,
    MISSING,
    hypotheses,
    match,
)
from circuit_sim.backend.domains.mechanics.engine import analyze_mechanics_page
from circuit_sim.backend.domains.mechanics.scene import Scene
from circuit_sim.backend.domains.mechanics.validate import finalize, violations
from circuit_sim.backend.tests.mechanics.perception_fixtures import case
from circuit_sim.backend.tools.mechanics.build_fixtures import fixtures


def analyze_without(name, dropped):
    image, truth, detector, reader = case(name)
    boxes = [d for d in detector(image) if d.type not in dropped]
    assert len(boxes) < len(detector(image)), "the removed class must exist in the fixture"
    return (
        analyze_mechanics_page(
            image,
            # Strict mode: what recognition alone establishes, before completion.
            {"style": "printed", "always_simulate": False},
            detector=lambda *a, **k: copy.deepcopy(boxes),
            text_reader=reader,
        ),
        truth,
    )


@pytest.mark.parametrize(
    "name,dropped,expected",
    [
        ("projectile_ground", {"floor"}, "tentative"),
        ("projectile_cliff", {"arrow_velocity"}, "tentative"),
        ("collision", {"floor"}, "tentative"),
        ("pendulum", {"pivot"}, "recovered"),
        ("incline", {"incline"}, "unsupported"),
        ("spring_horizontal", {"spring"}, "unsupported"),
        ("atwood", {"pulley"}, "unsupported"),
        ("table_pulley", {"floor"}, "unsupported"),
    ],
)
def test_one_missing_class_is_tentative_recovered_or_honestly_unsupported(name, dropped, expected):
    result, truth = analyze_without(name, dropped)
    scene = Scene.model_validate(result["scene"])
    codes = {w["code"] for w in result["warnings"]}
    if expected == "unsupported":
        assert scene.archetype == "unsupported"
        assert result["provenance"] == "unsupported"
        assert "tentative_interpretation" not in codes
        row = next(
            h for h in result["diagnostics"]["hypotheses"] if h["archetype"] == truth.archetype
        )
        # The expected template lost evidence nothing may assume; no silent substitute.
        assert row["missing"] and not row["tentative_possible"]
        return
    assert scene.archetype == truth.archetype, result["reason"]
    assert result["provenance"] == "partial"  # never extracted
    assert result["readiness"]["physics_supported"]
    assert result["readiness"]["status"] == "needs_review"
    if expected == "tentative":
        assert result["readiness"]["tentative"] is True
        assert "tentative_interpretation" in codes
        assert result["readiness"]["assumptions"], "assumptions are listed for review"
        assert result["diagnostics"]["interpretation"]["tentative"] is True
        assert all(a["code"] in codes for a in result["readiness"]["assumptions"]), (
            "every listed assumption is a visible warning"
        )
    else:
        assert "pivot_recovered" in codes and "tentative_interpretation" not in codes
        assert result["diagnostics"]["recovered"][0]["type"] == "pivot"
        assert result["diagnostics"]["recovered"][0]["source"] == "recovered"


def test_tentative_assumed_values_stay_assumed_and_flagged():
    result, _ = analyze_without("projectile_cliff", {"arrow_velocity", "floor"})
    scene = result["scene"]
    assert scene["archetype"] == "projectile"
    # Without the arrow the printed "launch_angle: 45 deg" is the only angle owner:
    # it is placed (sole owner, flagged) instead of an assumed prior.
    assert scene["params"]["launch_angle"]["status"] == "given"
    assert scene["params"]["launch_angle"]["number"] == 45.0
    # Without a floor the drop cannot be measured: the height stays an assumption.
    assert scene["params"]["launch_height"]["status"] == "assumed"
    codes = {w["code"] for w in result["warnings"]}
    assert {"sole_owner_label", "launch_height_assumed", "tentative_interpretation"} <= codes
    assert result["provenance"] == "partial"


def test_contradicting_evidence_stays_unsupported():
    s = fixtures()["collision"].model_dump(mode="json", by_alias=True)
    s["links"].append(
        dict(
            id="rope_between",
            type="rope",
            a=dict(ref="B1", point=s["bodies"][0]["anchor"]),
            b=dict(ref="B2", point=s["bodies"][1]["anchor"]),
            polyline=[s["bodies"][0]["anchor"], s["bodies"][1]["anchor"]],
        )
    )
    s = Scene.model_validate(s).model_dump(mode="json", by_alias=True)
    found = match(s)
    assert found.archetype == "unsupported" and not found.tentative
    row = next(r for r in hypotheses(s) if r["archetype"] == "collision_1d")
    assert row["conflicting"] and not row["tentative_possible"]


def test_every_requirement_failure_is_classified():
    for name, scene in fixtures().items():
        s = scene.model_dump(mode="json", by_alias=True)
        for row in hypotheses(s):
            assert set(row["contradictions"]) == set(row["missing"]) | set(row["conflicting"])
            assert all(a["key"] for a in row["assumptions"])
            if row["tentative_possible"]:
                assert not row["conflicting"] and len(row["assumptions"]) == len(row["missing"])
    assert MISSING != CONFLICTING


def test_scene_level_missing_pivot_is_tentative_pendulum():
    s = fixtures()["pendulum"].model_dump(mode="json", by_alias=True)
    pivot = next(a for a in s["annotations"] if a["id"] == "pivot")
    pivot["id"] = "support_1"
    s["links"][0]["a"]["ref"] = "support_1"
    found = match(s)
    assert found.archetype == "pendulum" and found.tentative
    assert [a["key"] for a in found.assumptions] == ["pivot_at_link_end"]


def test_two_tied_tentative_templates_are_not_chosen_silently():
    s = fixtures()["collision"].model_dump(mode="json", by_alias=True)
    s["surfaces"] = []
    for b in s["bodies"]:
        b["on_surface"] = None
    s["repairs"] = []
    found = match(s)
    # Two carts without a floor: only collision can assume a floor; that is unique.
    assert found.archetype == "collision_1d" and found.tentative
    del s["bodies"][1]
    s["bindings"] = [b for b in s["bindings"] if "B2" not in b["path"]]
    s["annotations"] = [a for a in s["annotations"] if "B2" not in a["id"]]
    found = match(s)
    assert found.archetype == "unsupported"


def test_overlapping_collision_bodies_are_rejected_like_the_browser_solver():
    s = fixtures()["collision"].model_dump(mode="json", by_alias=True)
    s["bodies"][1]["bbox"] = [
        s["bodies"][0]["bbox"][0] + 10,
        s["bodies"][1]["bbox"][1],
        s["bodies"][0]["bbox"][2] + 10,
        s["bodies"][1]["bbox"][3],
    ]
    s["bodies"][1]["anchor"] = [s["bodies"][0]["anchor"][0] + 10, s["bodies"][1]["anchor"][1]]
    assert ("initial_body_overlap", "B2") in violations(s)
    assert finalize(s) and s["meta"]["provenance"] == "unsupported"
    assert not any(
        code == "initial_body_overlap"
        for code, _ in violations(fixtures()["collision"].model_dump(mode="json", by_alias=True))
    )


def test_collision_arrow_without_speed_gives_flagged_assumed_direction():
    from circuit_sim.backend.domains.mechanics.defaults import assumed
    from circuit_sim.backend.domains.mechanics.perception import calibrate

    s = fixtures()["collision"].model_dump(mode="json", by_alias=True)
    for b in s["bodies"]:
        b["initial"]["velocity"]["x"] = {**assumed("initial_speed")}
    left, right = sorted(s["bodies"], key=lambda b: b["anchor"][0])
    x, y = left["anchor"]
    s["annotations"].append(
        dict(id="velocity_T1", type="axis", geometry=dict(points=[[x, y], [x + 60, y]]))
    )
    s = calibrate(s, [], {})
    v_left = next(b for b in s["bodies"] if b["id"] == left["id"])["initial"]["velocity"]["x"]
    v_right = next(b for b in s["bodies"] if b["id"] == right["id"])["initial"]["velocity"]["x"]
    assert v_left["number"] == 1.0 and v_left["status"] == "assumed" and v_left["source"] == "prior"
    assert v_right["number"] == 0.0  # no arrow: stays at rest, never invented
    assert any(
        w["code"] == "speed_assumed_from_arrow" and w["ref"] == left["id"] for w in s["warnings"]
    )
    # A printed speed is never overridden by the arrow prior.
    s2 = fixtures()["collision"].model_dump(mode="json", by_alias=True)
    s2["annotations"].append(
        dict(id="velocity_T1", type="axis", geometry=dict(points=[[x, y], [x - 60, y]]))
    )
    s2 = calibrate(s2, [], {})
    assert s2["bodies"][0]["initial"]["velocity"]["x"]["number"] == 2.0


def test_ocr_value_outside_physical_range_stays_unplaced_for_review():
    from circuit_sim.backend.domains.mechanics.associate import associate
    from circuit_sim.backend.domains.mechanics.labels import parse

    s = fixtures()["collision"].model_dump(mode="json", by_alias=True)
    s["params"]["restitution"].update(status="assumed", source="prior", number=1.0)
    rows = associate(s, parse("e: 11", [600, 60, 640, 80]))
    assert not rows[0]["accepted"] and rows[0]["reason"] == "outside_physical_range"
    assert s["params"]["restitution"]["number"] == 1.0  # prior kept, never 11
    assert rows[0]["unplaced_path"]  # the reading stays visible for the person


def test_far_indexed_labels_go_to_bodies_left_to_right_as_assumptions():
    from circuit_sim.backend.domains.mechanics.associate import associate
    from circuit_sim.backend.domains.mechanics.defaults import assumed
    from circuit_sim.backend.domains.mechanics.labels import parse

    s = fixtures()["collision"].model_dump(mode="json", by_alias=True)
    for b in s["bodies"]:
        b["initial"]["velocity"]["x"] = {**assumed("initial_speed")}
        b["mass"] = {**assumed("mass")}
    far = [700, 40, 780, 60]
    rows = associate(s, [*parse("v2 = -1 m/s", far), *parse("m₁ = 3 kg", far)])
    left, right = sorted(s["bodies"], key=lambda b: b["anchor"][0])
    assert right["initial"]["velocity"]["x"]["number"] == -1.0
    assert right["initial"]["velocity"]["x"]["status"] == "assumed"
    assert left["mass"]["number"] == 3.0 and left["mass"]["status"] == "assumed"
    assert all(r["reason"] == "indexed_label_assumed" for r in rows)
    assert any(w["code"] == "indexed_label_assumed" for w in s["warnings"])
    # An unindexed far label is still never guessed onto a body.
    rows = associate(s, parse("4 kg", far))
    assert not rows[0]["accepted"]


def test_body_outline_resting_on_its_support_line_is_still_measured():
    import cv2
    import numpy as np

    from circuit_sim.backend.domains.mechanics.sprites import body_mask

    image = np.full((200, 300, 3), 255, np.uint8)
    cv2.line(image, (20, 150), (280, 150), (30, 30, 30), 2)
    cv2.rectangle(image, (100, 100), (160, 150), (30, 30, 30), 2)
    fit = body_mask(image, [99, 99, 161, 151], [([20, 150], [280, 150])])
    assert fit["warning"] is None and fit["confidence"] > 0
    xs = [p[0] for p in fit["polygon"]]
    ys = [p[1] for p in fit["polygon"]]
    assert min(xs) <= 101 and max(xs) >= 159 and min(ys) <= 101 and max(ys) >= 146


def test_static_friction_names_and_kinetic_only_readings():
    from circuit_sim.backend.domains.mechanics.associate import associate
    from circuit_sim.backend.domains.mechanics.labels import parse
    from circuit_sim.backend.domains.mechanics.validate import violations

    assert parse("mu_static: 0.3")[0].kind == "friction_static"
    assert parse("μk = 0.2")[0].kind == "friction_kinetic"
    s = fixtures()["incline"].model_dump(mode="json", by_alias=True)
    sf = s["surfaces"][0]
    for key in ("mu_s", "mu_k"):
        sf[key].update(number=0.0, status="assumed", source="prior", confidence=0.0)
    x, y = sf["polyline"][0]
    associate(s, parse("μk = 0.2", [x + 20, y - 30, x + 60, y - 10]))
    assert sf["mu_k"]["number"] == 0.2 and sf["mu_s"]["number"] == 0.2
    assert sf["mu_s"]["status"] == "assumed"
    assert not any(code == "invalid_friction" for code, _ in violations(s))
    assert any(w["code"] == "static_friction_assumed" for w in s["warnings"])


def test_tight_box_above_a_support_line_still_measures_the_body():
    import cv2
    import numpy as np

    from circuit_sim.backend.domains.mechanics.sprites import body_mask

    image = np.full((200, 300, 3), 255, np.uint8)
    cv2.line(image, (20, 150), (280, 150), (30, 30, 30), 2)
    cv2.rectangle(image, (100, 110), (160, 150), (30, 30, 30), 2)
    fit = body_mask(image, [99, 109, 161, 144], [([20, 150], [280, 150])])
    assert fit["warning"] is None
    assert body_mask(image, [99, 109, 161, 144])["warning"] == "mask_unmeasured"
