# SPDX-License-Identifier: AGPL-3.0-only
"""One published mechanics execution contract for jobs and the image pipeline."""

STAGES = (
    "received",
    "preprocess",
    "understand",
    "detect",
    "text",
    "geometry",
    "associate",
    "archetype",
    "validate",
    "done",
)
