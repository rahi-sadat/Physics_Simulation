# SPDX-License-Identifier: AGPL-3.0-only
"""Paper grain in a large photo must not read as printed resistors."""

import cv2
import numpy as np

from backend.domains.circuit.zigzags import printed_zigzags


def page_with_zigzag(side, pitch=6, angle=0.785):
    """A slanted resistor zigzag with straight leads, centred on a white page."""
    image = np.full((side, side, 3), 255, np.uint8)
    centre = np.array([side / 2, side / 2])
    along = np.array([np.cos(angle), np.sin(angle)])
    across = np.array([-along[1], along[0]])
    points = [centre - along * 7 * pitch, centre - along * 4 * pitch]
    for i in range(1, 8):
        points.append(centre + along * (i - 4) * pitch + across * (pitch if i % 2 else -pitch))
    points += [centre + along * 4 * pitch, centre + along * 7 * pitch]
    cv2.polylines(image, [np.rint(points).astype(np.int32)], False, (0, 0, 0), 2, cv2.LINE_AA)
    return image


def test_zigzag_is_found_when_it_spans_a_visible_share_of_the_figure():
    assert printed_zigzags(page_with_zigzag(600))


def test_the_same_tiny_zigzag_in_a_large_photo_is_grain():
    assert printed_zigzags(page_with_zigzag(4000)) == []
