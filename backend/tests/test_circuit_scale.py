# SPDX-License-Identifier: AGPL-3.0-only
import cv2
import numpy as np

from backend.domains.circuit.scale import normalize_scale, target_stroke
from backend.domains.circuit.wire_geometry import binary_image, stroke_width


def drawing(side, thickness):
    """A white page with a rectangular loop and a zigzag resistor at the given line width."""
    image = np.full((int(side * 0.75), side, 3), 255, np.uint8)
    w, h = image.shape[1], image.shape[0]
    cv2.rectangle(image, (w // 8, h // 6), (w * 7 // 8, h * 5 // 6), (0, 0, 0), thickness)
    step = w // 40
    points = [(w // 3 + i * step, h // 6 + (step if i % 2 else -step)) for i in range(9)]
    cv2.polylines(image, [np.int32(points)], False, (0, 0, 0), thickness)
    return image


def test_ordinary_drawing_is_left_untouched():
    image = drawing(1280, 3)
    result, factor, _ = normalize_scale(image, 3.0)
    assert factor == 1.0 and result is image


def test_thick_large_drawing_is_reduced_to_target_stroke():
    image = drawing(2400, 9)
    result, factor, measured = normalize_scale(image, 3.0)
    assert measured > 3.5 and factor < 1
    assert max(result.shape[:2]) >= 900
    assert stroke_width(binary_image(result)) <= 4.5


def test_reduction_never_goes_below_minimum_long_side():
    image = drawing(1000, 12)
    result, factor, _ = normalize_scale(image, 3.0)
    assert max(result.shape[:2]) >= 900 or factor == 1.0


def test_small_drawings_are_never_enlarged():
    image = drawing(400, 1)
    result, factor, _ = normalize_scale(image, 3.0)
    assert factor == 1.0 and result.shape == image.shape


def test_zero_target_disables_and_env_overrides(monkeypatch):
    image = drawing(2400, 9)
    assert normalize_scale(image, 0)[1] == 1.0
    monkeypatch.delenv("CIRCUIT_NORMALIZE_STROKE", raising=False)
    assert target_stroke({"analysis": {"normalize_stroke_px": 2.5}}) == 2.5
    assert target_stroke({}) == 3.0
    monkeypatch.setenv("CIRCUIT_NORMALIZE_STROKE", "0")
    assert target_stroke({"analysis": {"normalize_stroke_px": 3}}) == 0.0
