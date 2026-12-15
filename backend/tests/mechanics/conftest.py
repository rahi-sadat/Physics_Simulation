# SPDX-License-Identifier: AGPL-3.0-only
import pytest


@pytest.fixture(autouse=True)
def classical_cutouts_by_default(monkeypatch):
    """Mechanics tests measure the classical cut-outs unless a test turns SAM 2 on.

    Results must not depend on whether the optional SAM 2 environment is installed.
    """
    monkeypatch.setenv("MECHANICS_SAM", "0")
