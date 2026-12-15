# SPDX-License-Identifier: AGPL-3.0-only
"""Owner rule: every upload ends in a running simulation, with visible assumptions.

Each synthetic fixture is analysed with each detected class removed, plus blank
and nonsense inputs. Every result must (1) be a supported archetype with
provenance `partial`, never `extracted`, (2) list what was assumed, and (3) be
accepted and moved by the product TypeScript solver itself.
"""

import copy
from pathlib import Path

import numpy as np
import pytest

from circuit_sim.backend.domains.mechanics.detect import Detection
from circuit_sim.backend.domains.mechanics.engine import analyze_mechanics_page
from circuit_sim.backend.tests.mechanics.perception_fixtures import case
from circuit_sim.backend.tools.mechanics.build_fixtures import fixtures
from circuit_sim.backend.tools.mechanics.diagnose_synthetic import simulate

ROOT = Path(__file__).resolve().parents[3]
CLASSES = ("floor", "incline", "pulley", "rope", "rod", "spring", "pivot", "ceiling", "wall")


def run(image, boxes, reader=lambda *a, **k: ([], [])):
    return analyze_mechanics_page(
        image,
        {"style": "printed"},
        detector=lambda *a, **k: copy.deepcopy(boxes),
        text_reader=reader,
    )


def cases():
    for name in fixtures():
        image, _, detector, _ = case(name)
        present = {d.type for d in detector(image)}
        for dropped in CLASSES:
            if dropped in present:
                yield name, dropped


def assert_simulated(results):
    for label, r in results:
        assert r["scene"]["archetype"] != "unsupported", (label, r["reason"])
        assert r["provenance"] == "partial", label
        assert r["readiness"]["physics_supported"], label
    outcomes = simulate([r["scene"] for _, r in results])
    for (label, _), outcome in zip(results, outcomes):
        assert outcome["supported"], (label, outcome["reason"])


def test_every_fixture_missing_any_one_class_still_simulates():
    results = []
    for name, dropped in cases():
        image, _, detector, reader = case(name)
        boxes = [d for d in detector(image) if d.type != dropped]
        results.append((f"{name}-{dropped}", run(image, boxes, reader)))
    assert len(results) > 20
    assert_simulated(results)
    forced = [r for _, r in results if r["readiness"]["tentative"]]
    assert all(r["readiness"]["assumptions"] for r in forced)


def test_nothing_detected_or_only_nonsense_still_simulates_an_assumed_body():
    blank = np.full((400, 600, 3), 255, np.uint8)
    results = [
        ("blank", run(blank, [])),
        ("unknown", run(blank, [Detection("u", "unseen", [20.0, 20.0, 50.0, 50.0])])),
        ("label only", run(blank, [Detection("t", "text_label", [100.0, 100.0, 160.0, 120.0])])),
    ]
    assert_simulated(results)
    for _, r in results:
        assert any(b["id"].startswith("assumed_") for b in r["scene"]["bodies"])
        assert any(w["code"] == "body_assumed" for w in r["warnings"])
        assert all(w["code"] != "unknown_type" for w in r["warnings"])


def test_assumed_parts_are_named_and_values_stay_assumed():
    image, _, detector, reader = case("pendulum")
    boxes = [d for d in detector(image) if d.type not in {"rod", "pivot", "ceiling"}]
    r = run(image, boxes, reader)
    assert r["scene"]["archetype"] == "pendulum"
    link = r["scene"]["links"][0]
    assert link["id"].startswith("assumed_")
    assert link["length_m"]["status"] == "assumed"
    codes = {w["code"] for w in r["warnings"]}
    assert {"forced_interpretation", "pivot_assumed", "link_assumed"} <= codes
    assert r["diagnostics"]["completion"]["archetype"] == "pendulum"


def test_strict_mode_still_reports_unsupported():
    blank = np.full((400, 600, 3), 255, np.uint8)
    r = analyze_mechanics_page(
        blank,
        {"always_simulate": False},
        detector=lambda *a, **k: [],
        text_reader=lambda *a, **k: ([], []),
    )
    assert r["provenance"] == "unsupported" and r["scene"]["archetype"] == "unsupported"


@pytest.mark.parametrize("name", list(fixtures()))
def test_complete_evidence_is_not_rewritten_by_completion(name):
    image, truth, detector, reader = case(name)
    r = run(image, detector(image), reader)
    assert r["scene"]["archetype"] == truth.archetype
    assert "forced_interpretation" not in {w["code"] for w in r["warnings"]}


def test_blank_image_is_a_falling_body():
    blank = np.full((400, 600, 3), 255, np.uint8)
    assert run(blank, [])["scene"]["archetype"] == "projectile"


def test_ambiguous_pendulum_candidates_simulate_the_first_and_keep_the_choice():
    import cv2

    from circuit_sim.backend.domains.mechanics.detect import WeightsUnavailable

    image = np.full((400, 600, 3), 255, np.uint8)
    cv2.line(image, (100, 50), (500, 50), (0, 0, 0), 3)
    for x in (220, 380):
        cv2.line(image, (300, 50), (x, 250), (0, 0, 0), 2)
        cv2.circle(image, (x, 250), 19, (0, 0, 0), -1)

    def missing(*a, **k):
        raise WeightsUnavailable("TEST no weights")

    def analyse(options):
        return analyze_mechanics_page(
            image, options, detector=missing, text_reader=lambda *a, **k: ([], [])
        )

    r = analyse({"style": "printed"})
    classical = r["diagnostics"]["classical"]
    assert r["scene"]["archetype"] == "pendulum"
    assert classical["accepted"] and classical["assumed_candidate"]
    assert not classical["confirmed_by_user"] and len(classical["candidates"]) >= 2
    assert "pendulum_candidate_assumed" in {w["code"] for w in r["warnings"]}
    assert r["readiness"]["tentative"]
    chosen = analyse({"style": "printed", "pendulum_candidate": 1})["diagnostics"]["classical"]
    assert chosen["confirmed_by_user"] and not chosen.get("assumed_candidate")
    strict = analyse({"style": "printed", "always_simulate": False})
    assert strict["diagnostics"]["classical"]["reason"] == "ambiguous_pendulum_candidates"
    assert strict["scene"]["archetype"] == "unsupported"
