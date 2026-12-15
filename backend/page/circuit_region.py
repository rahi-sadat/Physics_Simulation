# SPDX-License-Identifier: AGPL-3.0-only
"""Isolate a connected wiring diagram within a large printed exercise."""

import cv2
import numpy as np


def printed_circuit_sample(crop, page_height):
    """Suppress the paper screen at camera resolution before reducing small print."""
    target = min(crop.shape[1], max(1, round(crop.shape[1] * 950 / page_height)))
    height = max(1, round(crop.shape[0] * target / crop.shape[1]))
    # Colored wires or annotations carry information on some circuit drawings.
    hsv = cv2.cvtColor(cv2.GaussianBlur(crop, (3, 3), 0), cv2.COLOR_BGR2HSV)
    if np.mean((hsv[:, :, 1] > 85) & (hsv[:, :, 2] > 65)) > 0.002:
        return cv2.resize(crop, (target, height), interpolation=cv2.INTER_AREA)
    gray = cv2.cvtColor(crop, cv2.COLOR_BGR2GRAY)
    smooth = cv2.GaussianBlur(gray, (0, 0), max(0.5, page_height * 0.00045))
    background = cv2.GaussianBlur(smooth, (0, 0), max(8, page_height * 0.009))
    relative = cv2.divide(smooth, np.maximum(background, 1), scale=235)
    gray = np.uint8(np.clip((relative.astype(np.float32) - 80) * (255 / 90), 0, 255))
    ink = cv2.threshold(gray, 0, 255, cv2.THRESH_BINARY_INV | cv2.THRESH_OTSU)[1]
    _, labels, stats, _ = cv2.connectedComponentsWithStats(ink)
    size = max(2, round(min(gray.shape) * 0.014))
    keep = stats[:, 4] >= max(5, size**2 // 2)
    keep[0] = False
    # Preserve punctuation close to text and antialiasing around the wire edges.
    near = cv2.dilate(keep[labels].astype(np.uint8), np.ones((size | 1, size | 1), np.uint8))
    keep[np.unique(labels[near > 0])] = True
    keep[0] = False
    gray[cv2.dilate(keep[labels].astype(np.uint8), np.ones((5, 5), np.uint8)) == 0] = 255
    sample = cv2.resize(gray, (target, height), interpolation=cv2.INTER_AREA)
    return cv2.cvtColor(sample, cv2.COLOR_GRAY2BGR)


def circuit_region(page, region):
    """Find a single wire network. Keep the layout crop if the evidence is ambiguous."""
    height, width = page.shape[:2]
    if height < 1.12 * width or height < 900:
        return None
    scale = min(1, 950 / height)
    x, y, r, b = region
    if (r - x) * (b - y) < width * height * 0.13:
        return None
    gray = cv2.cvtColor(page[y:b, x:r], cv2.COLOR_BGR2GRAY)
    gray = cv2.resize(gray, None, fx=scale, fy=scale, interpolation=cv2.INTER_AREA)
    ink = cv2.adaptiveThreshold(
        gray, 255, cv2.ADAPTIVE_THRESH_GAUSSIAN_C, cv2.THRESH_BINARY_INV, 35, 12
    )
    _, labels, stats, _ = cv2.connectedComponentsWithStats(ink)
    candidates = []
    for index, (left, top, w, h, area) in enumerate(stats[1:], 1):
        if (
            w < 0.17 * width * scale
            or not 0.06 * height * scale < h < 0.64 * height * scale
            or w < 0.8 * h
            or not 0.012 < area / (w * h) < 0.45
        ):
            continue
        mask = (labels[top : top + h, left : left + w] == index).astype(np.uint8)
        inset = max(2, round(min(w, h) * 0.09))
        if mask[inset:-inset, inset:-inset].sum() < 0.29 * area:
            continue  # an exercise frame or column boundary
        horizontal = np.ones((1, max(10, w // 12)), np.uint8)
        vertical = np.ones((max(10, h // 12), 1), np.uint8)
        if any(
            cv2.morphologyEx(mask, cv2.MORPH_OPEN, k).sum() < 0.09 * area
            for k in (horizontal, vertical)
        ):
            continue
        candidates.append((left, top, w, h))
    if len(candidates) != 1:
        return None

    left, top, w, h = candidates[0]
    # Keep nearby component values while excluding the next line of prose.
    pad_x, pad_y = max(12, 0.085 * w), max(8, 0.07 * h)
    box = (
        max(x, int(x + (left - pad_x) / scale)),
        max(y, int(y + (top - pad_y) / scale)),
        min(r, int(np.ceil(x + (left + w + pad_x) / scale))),
        min(b, int(np.ceil(y + (top + h + pad_y) / scale))),
    )
    if (box[2] - box[0]) * (box[3] - box[1]) >= 0.73 * (r - x) * (b - y):
        return None
    return box
