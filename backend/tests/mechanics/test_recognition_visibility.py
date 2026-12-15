# SPDX-License-Identifier: AGPL-3.0-only
"""Which recogniser ran, and why a fallback happened, is always reported."""

import numpy as np

from circuit_sim.backend.domains.mechanics.engine import analyze_mechanics_page
from circuit_sim.backend.tests.mechanics.perception_fixtures import case


def test_missing_checkpoint_reports_fallback_reason(monkeypatch, tmp_path):
    monkeypatch.setenv("MECHANICS_MODEL", str(tmp_path / "absent.pt"))
    result = analyze_mechanics_page(np.full((120, 160, 3), 255, np.uint8))
    summary = result["diagnostics"]["recognition"]["summary"]
    assert summary["checkpoint_status"] == "missing"
    assert summary["fallback_reason"] == "checkpoint_missing"
    assert summary["method"] == "unresolved"
    assert summary["checkpoint_path"].endswith("absent.pt")


def test_controlled_detector_is_named_without_fallback():
    image, _, detector, reader = case("pendulum")
    result = analyze_mechanics_page(
        image, {"style": "printed"}, detector=detector, text_reader=reader
    )
    summary = result["diagnostics"]["recognition"]["summary"]
    assert summary["method"] == "controlled_perception"
    assert summary["fallback_reason"] is None
    assert result["diagnostics"]["evidence"]["recognition"]["summary"] == summary
