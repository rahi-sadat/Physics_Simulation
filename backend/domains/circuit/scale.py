# SPDX-License-Identifier: AGPL-3.0-only
"""Bring oversized circuit drawings to the line thickness the tracer is tuned for.

High-resolution originals (camera frames, 2x screenshots) draw wires 5-8 px wide. The
skeleton, junction and crossing rules expect about 3 px, and every extra pixel costs
OCR and tracing time. Images already near that thickness are returned unchanged, so
ordinary uploads behave exactly as before. Small drawings are never enlarged.
"""

import os

import cv2

from .wire_geometry import binary_image, stroke_width

# Only reduce when lines are clearly thicker than the target; at or below this the
# image is left untouched.
REDUCE_ABOVE = 3.5
# Never reduce the long side below this, so small labels stay readable.
MIN_LONG_SIDE = 900


def target_stroke(config=None):
    """Target wire thickness in pixels; 0 disables normalization."""
    value = os.getenv("CIRCUIT_NORMALIZE_STROKE")
    if value is None:
        value = ((config or {}).get("analysis") or {}).get("normalize_stroke_px", 3.0)
    try:
        return max(0.0, float(value))
    except (TypeError, ValueError):
        return 3.0


def normalize_scale(image, target=3.0):
    """Return (image, factor, measured stroke). factor < 1 means the image was reduced."""
    if not target or image is None or image.size == 0:
        return image, 1.0, None
    measured = stroke_width(binary_image(image))
    if measured <= max(target, REDUCE_ABOVE):
        return image, 1.0, measured
    long_side = max(image.shape[:2])
    factor = max(target / measured, min(1.0, MIN_LONG_SIDE / long_side))
    if factor >= 0.95:
        return image, 1.0, measured
    size = (max(1, round(image.shape[1] * factor)), max(1, round(image.shape[0] * factor)))
    reduced = cv2.resize(image, size, interpolation=cv2.INTER_AREA)
    return reduced, size[0] / image.shape[1], measured
