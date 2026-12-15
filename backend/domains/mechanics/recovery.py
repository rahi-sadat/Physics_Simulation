# SPDX-License-Identifier: AGPL-3.0-only
"""Recover missed detector classes from pixels, with explicit measured provenance.

A recovered box is a measurement of ink that the detector did not label, never
a fabricated detection: every proposal cites the ink support that justifies it,
is tagged ``source="recovered"`` and raises a scene warning so the result stays
``partial``. Nothing here reads filenames, hashes or expected values.
"""

import math

import cv2
import numpy as np

from . import geometry
from .classical import circle_support, route_support
from .detect import Detection


def _centre(box):
    return [(box[0] + box[2]) / 2, (box[1] + box[3]) / 2]


def _inside(point, box, pad=0.0):
    return box[0] - pad <= point[0] <= box[2] + pad and box[1] - pad <= point[1] <= box[3] + pad


def recover_pivot(image, detections, *, style="printed"):
    """A rod/rope end resting on a support line or dot is a measured pivot."""
    if any(d.type == "pivot" for d in detections):
        return None
    bobs = [d for d in detections if d.type in {"bob", "ball"}]
    links = [d for d in detections if d.type in {"rod", "rope"}]
    if len(bobs) != 1 or len(links) != 1 or any(d.type == "pulley" for d in detections):
        return None
    bob, link = bobs[0], links[0]
    try:
        fit = geometry.trace(image, link.bbox, [bob.bbox], style=style)
    except ValueError:
        return None
    segment = max(fit["segments"], key=len)
    centre = _centre(bob.bbox)
    far = max((segment[0], segment[-1]), key=lambda p: math.dist(p, centre))
    near = min((segment[0], segment[-1]), key=lambda p: math.dist(p, centre))
    if math.dist(far, near) < 20:
        return None
    ink = geometry.foreground(image)
    support = next(
        (d for d in detections if d.type == "ceiling" and _inside(far, d.bbox, pad=10)), None
    )
    evidence = []
    if support is not None:
        evidence.append(f"rod_end_inside_ceiling_{support.id}")
    else:
        # A support line through the end, or a filled pivot dot, must be measured.
        span = max(30.0, (link.bbox[2] - link.bbox[0]) * 0.6)
        horizontal = route_support(ink, [far[0] - span, far[1]], [far[0] + span, far[1]], 0)
        if horizontal and horizontal["coverage"] >= 0.85:
            evidence.append(f"support_line_coverage={horizontal['coverage']:.2f}")
        elif circle_support(ink, far, 5) >= 0.6:
            evidence.append("filled_dot_at_rod_end")
    if not evidence:
        return None
    confidence = min(0.6, link.confidence, bob.confidence)
    box = [far[0] - 4.0, far[1] - 4.0, far[0] + 4.0, far[1] + 4.0]
    return dict(
        detection=Detection("R_pivot", "pivot", box, confidence),
        method="rod_end_on_support",
        evidence=evidence,
        warning="pivot_recovered",
    )


def recover_floor(image, detections, *, style="printed"):
    """A long horizontal ink line directly above hatching is a measured floor.

    Each hatch that does not belong to an already detected surface is checked on
    its own, so a missed table top is found even when the ground floor was not.
    """
    surfaces = [d for d in detections if d.type in {"ceiling", "incline", "wall", "floor"}]

    def adjoins_surface(hatch):
        # Hatching along a detected (or recovered) surface belongs to that surface.
        x0, y0, x1, y1 = hatch.bbox
        for s in surfaces:
            a, b, c, d = s.bbox
            if min(x1, c) - max(x0, a) > 0 and max(y0, b) - min(y1, d) <= 12:
                return True
        return False

    h, w = image.shape[:2]
    exclude = [d.bbox for d in detections if d.type in {"block", "ball", "bob", "cart"}]
    found = []
    hatches = [d for d in detections if d.type == "ground_hatch"]
    for hatch in sorted(hatches, key=lambda d: d.bbox[0] - d.bbox[2]):
        if adjoins_surface(hatch):
            continue
        x0, y0, x1, _ = hatch.bbox
        box = [max(0.0, x0 - 12), max(0.0, y0 - 16), min(float(w), x1 + 12), min(float(h), y0 + 8)]
        try:
            fit = geometry.fit_line(image, box, exclude, orientation="floor", style=style)
        except ValueError:
            continue
        if fit["length_px"] < 0.7 * (x1 - x0) or abs(fit["angle_deg"]) > 8:
            continue
        a, b = fit["points"]
        confidence = min(0.6, hatch.confidence, fit["confidence"])
        rect = [min(a[0], b[0]), min(a[1], b[1]) - 3, max(a[0], b[0]), max(a[1], b[1]) + 3]
        detection = Detection(f"R_floor{len(found) + 1}", "floor", rect, confidence)
        surfaces.append(detection)
        found.append(
            dict(
                detection=detection,
                method="line_above_ground_hatch",
                evidence=[
                    f"line_length_px={fit['length_px']:.1f}",
                    f"residual_px={fit['residual_px']:.2f}",
                ],
                warning="floor_recovered",
            )
        )
    return found


LINKS = {"rope", "rod", "spring"}
BODIES = {"block", "ball", "bob", "cart"}


def recover_bob(image, detections, *, style="printed"):
    """A compact outline just beyond the free end of a measured pendulum string."""
    if any(d.type in BODIES | {"pulley", "spring"} for d in detections):
        return None
    pivots = [d for d in detections if d.type == "pivot"]
    links = [d for d in detections if d.type in {"rod", "rope"}]
    if len(pivots) != 1 or len(links) != 1:
        return None
    pivot = np.array(_centre(pivots[0].bbox))
    try:
        points = geometry.fit_line(image, links[0].bbox)["points"]
    except ValueError:
        return None
    tip = max(points, key=lambda p: math.dist(p, pivot))
    length = math.dist(tip, pivot)
    if length < 30 or min(math.dist(p, pivot) for p in points) > 0.20 * length:
        return None
    u = (tip - pivot) / length
    radius = max(14, 0.24 * length)
    left, top = np.maximum(0, np.floor(tip - radius)).astype(int)
    right, bottom = np.minimum(image.shape[1::-1], np.ceil(tip + radius)).astype(int)
    gray = cv2.cvtColor(image[top:bottom, left:right], cv2.COLOR_BGR2GRAY)
    edge = cv2.Canny(cv2.GaussianBlur(gray, (3, 3), 0), 25, 80)
    contours, _ = cv2.findContours(
        cv2.morphologyEx(edge, cv2.MORPH_CLOSE, np.ones((3, 3), np.uint8)),
        cv2.RETR_LIST,
        cv2.CHAIN_APPROX_SIMPLE,
    )
    candidates = []
    for c in contours:
        x, y, w, h = cv2.boundingRect(c)
        if x <= 0 or y <= 0 or x + w >= right - left or y + h >= bottom - top:
            continue
        if not 0.025 * length < min(w, h) <= max(w, h) < 0.38 * length:
            continue
        area = cv2.contourArea(c)
        delta = np.array([left + x + w / 2, top + y + h / 2]) - tip
        across = abs(u[0] * delta[1] - u[1] * delta[0])
        if (
            area > 0.48 * w * h
            and across < 0.55 * max(w, h)
            and -0.6 * max(w, h) < delta @ u < 1.15 * max(w, h)
        ):
            candidates.append(
                (area / (1 + across / max(w, h)), [left + x, top + y, left + x + w, top + y + h])
            )
    if not candidates:
        return None
    box = max(candidates, key=lambda c: c[0])[1]
    return dict(
        detection=Detection("R_bob", "bob", list(map(float, box)), 0.58),
        method="closed_outline_at_string_end",
        evidence=[links[0].id, pivots[0].id],
        warning="bob_recovered",
    )


def _bridge(ink, start, end, across, horizontal, band=False):
    """Ink coverage across the gap: along one straight run (rope, rod) or, for a
    zigzag spring, columns with ink anywhere within the spring's own band."""
    if end - start < 3:
        return 0.0
    if band:
        lo, hi = int(across[0]), int(across[1]) + 1
        region = (
            ink[lo:hi, int(start) : int(end)] if horizontal else ink[int(start) : int(end), lo:hi]
        )
        return float((region > 0).any(axis=0 if horizontal else 1).mean()) if region.size else 0.0
    best = 0.0
    for c in range(int(across[0]), int(across[1]) + 1):
        if horizontal:
            band = ink[max(0, c - 1) : c + 2, int(start) : int(end)]
        else:
            band = ink[int(start) : int(end), max(0, c - 1) : c + 2]
        if band.size:
            best = max(best, float((band > 0).any(axis=0 if horizontal else 1).mean()))
    return best


def extend_links(image, detections, max_gap=60, coverage=0.9):
    """Extend a rope/rod/spring box to a body only where unbroken ink bridges the gap."""
    ink = geometry.foreground(image)
    bodies = [d for d in detections if d.type in BODIES]
    rows, report = [], []
    for d in detections:
        if d.type not in LINKS:
            rows.append(d)
            continue
        box = list(d.bbox)
        for body in bodies:
            b = body.bbox
            y0, y1 = max(box[1], b[1]), min(box[3], b[3])
            x0, x1 = max(box[0], b[0]), min(box[2], b[2])
            for horizontal, gap, start, end, across, edge, value in (
                (True, box[0] - b[2], b[2], box[0], (y0, y1), 0, b[2] - 1),
                (True, b[0] - box[2], box[2], b[0], (y0, y1), 2, b[0] + 1),
                (False, box[1] - b[3], b[3], box[1], (x0, x1), 1, b[3] - 1),
                (False, b[1] - box[3], box[3], b[1], (x0, x1), 3, b[1] + 1),
            ):
                if not 2 < gap <= max_gap or across[0] > across[1]:
                    continue
                found = _bridge(ink, start, end, across, horizontal, band=d.type == "spring")
                if found >= coverage:
                    report.append(
                        dict(
                            id=d.id,
                            type=d.type,
                            bbox=None,
                            confidence=d.confidence,
                            method="link_box_extended_along_ink",
                            evidence=[
                                f"original_bbox={[round(v, 1) for v in d.bbox]}",
                                f"gap_px={gap:.1f}",
                                f"ink_coverage={found:.2f}",
                            ],
                            warning="link_extended",
                            source="recovered",
                        )
                    )
                    box[edge] = value
        if box != list(d.bbox):
            d = type(d)(d.id, d.type, box, d.confidence)
            for row in report:
                if row["id"] == d.id:
                    row["bbox"] = list(box)
        rows.append(d)
    return rows, report


def recover(image, detections, *, style="printed"):
    """Return (detections, report). Recovered boxes are added, never invented; a
    link box is only extended where measured ink continues to a body."""
    rows, report = extend_links(image, detections)
    for recoverer in (recover_bob, recover_pivot, recover_floor):
        result = recoverer(image, rows, style=style)
        for found in result if isinstance(result, list) else [result] if result else []:
            rows.append(found["detection"])
            report.append(
                dict(
                    id=found["detection"].id,
                    type=found["detection"].type,
                    bbox=list(found["detection"].bbox),
                    confidence=found["detection"].confidence,
                    method=found["method"],
                    evidence=found["evidence"],
                    warning=found["warning"],
                    source="recovered",
                )
            )
    return rows, report
