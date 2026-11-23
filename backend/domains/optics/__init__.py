"""Optics perception plugin (copied from optics-sim). Ray solving stays in the browser."""

from .analysis import STAGES


class OpticsDomain:
    name = "optics"
    stages = STAGES

    def analyze(self, image, options: dict, progress=None) -> dict:
        from .analysis import analyze

        def report(stage, partial=None):
            if progress:
                progress(stage)

        result = analyze(image, report, bool(options.get("bengali", options.get("lang") == "bn")))
        return {**result, "domain": self.name}
