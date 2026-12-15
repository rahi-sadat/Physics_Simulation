# SPDX-License-Identifier: AGPL-3.0-only
"""Optics perception plugin (copied from optics-sim). Ray solving stays in the browser."""

from .analysis import STAGES


class OpticsDomain:
    name = "optics"
    stages = STAGES

    def analyze(self, image, options: dict, progress=None) -> dict:
        from .analysis import analyze
        from ...core.config import load_config

        def report(stage, partial=None):
            if progress:
                progress(stage)

        bengali = options.get("bengali")
        if bengali is None:
            enabled = load_config().get("ocr", {}).get("bangla", {}).get("enabled", False)
            bengali = enabled and options.get("lang") == "bn"
        result = analyze(image, report, bool(bengali))
        return {**result, "domain": self.name}
