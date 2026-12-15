# SPDX-License-Identifier: AGPL-3.0-only
"""Measure a continuous or dashed printed flight path in native image coordinates."""

import math

import cv2
import numpy as np


def _curve(mask):
    """Fit thin runs across independent columns. Wide fills, captions and straight rails
    cannot establish a parabola just by contributing many foreground pixels."""
    h, w = mask.shape
    points = []
    for x in range(0, w, max(1, w // 180)):
        edges = np.flatnonzero(np.diff(np.r_[False, mask[:, x], False]))
        for top, bottom in edges.reshape(-1, 2):
            if bottom - top <= max(5, h * 0.05):
                points.append((x, (top + bottom - 1) * 0.5))
    if len(points) < 12:
        return None
    x, y = np.array(points).T
    # Three separated samples define a quadratic. Evaluate hypotheses by horizontal
    # coverage of the ink, giving a dashed stroke the same opportunity as a solid one.
    rng = np.random.default_rng(103)
    picks = rng.integers(len(x), size=(1500, 3))
    xs, ys = x[picks], y[picks]
    order = np.argsort(xs, axis=1)
    xs, ys = np.take_along_axis(xs, order, 1), np.take_along_axis(ys, order, 1)
    valid = np.min(np.diff(xs), axis=1) > 0.12 * w
    if not np.any(valid):
        return None
    left, middle, right = xs[valid].T
    yl, ym, yr = ys[valid].T
    first_slope = (ym - yl) / (middle - left)
    a = ((yr - ym) / (right - middle) - first_slope) / (right - left)
    b = first_slope - a * (left + middle)
    c = yl - a * left**2 - b * left
    valid = (a * w * w > max(9, 0.09 * h)) & (a * w * w < 14 * h)
    if not np.any(valid):
        return None
    models = np.column_stack([a[valid], b[valid], c[valid]])
    sample = np.linspace(0, w - 1, min(w, 160)).astype(int)
    heights = np.rint(models @ np.array([sample**2, sample, np.ones_like(sample)])).astype(int)
    # Limit perpendicular search to stroke width. Reject models that only hit an
    # isolated straight fragment or one of two separate illustrations.
    dist = cv2.distanceTransform((~mask).astype(np.uint8), cv2.DIST_L2, 3)
    tolerance = max(1.7, w * 0.004)
    distance = dist[np.clip(heights, 0, h - 1), sample]
    hits = (distance <= tolerance) & (heights >= 0) & (heights < h)
    quality = (hits * (1 - 0.35 * np.minimum(1, distance / tolerance))).mean(axis=1)
    for best in np.argsort(quality)[::-1]:
        if quality[best] < 0.40:
            break
        fit = _trace_candidate(x, y, models[best], hits[best], quality[best], tolerance, w, h)
        if fit is not None:
            return fit
    return None


def _trace_candidate(x, y, coeff, hits, quality, tolerance, w, h):
    """Reject a straight rail without discarding the other measured arc hypotheses.

    A solid ground line can outscore a dashed trajectory, then collapse to a
    straight line during refinement. Only this candidate is invalid in that case.
    """
    if sum(chunk.any() for chunk in np.array_split(hits, 10)) < 7:
        return None
    for _ in range(3):
        residual = abs(y - np.polyval(coeff, x))
        keep = residual < tolerance * 1.8
        if keep.sum() < 12 or np.ptp(x[keep]) < 0.65 * w:
            return None
        # Choose the closest stroke in each column before least squares.
        indices = np.flatnonzero(keep)
        nearest = indices[np.argsort(residual[indices])]
        _, first = np.unique(x[nearest], return_index=True)
        idx = nearest[first]
        coeff = np.polyfit(x[idx], y[idx], 2)
    if coeff[0] * w * w < max(9, 0.09 * h):
        return None
    seed = idx[np.argmin(abs(x[idx] - 0.5 * w))]

    def follow(side):
        history = [(x[seed], y[seed])]
        slope = 2 * coeff[0] * x[seed] + coeff[1]
        for column in sorted(set(x[side * (x - x[seed]) > 0]), reverse=side < 0):
            prev, last = history[-1]
            gap = column - prev
            if abs(gap) > 0.20 * w:
                break
            predicted = last + gap * slope + coeff[0] * gap * gap
            candidates = y[x == column]
            hit = candidates[np.argmin(abs(candidates - predicted))]
            if abs(predicted - hit) > tolerance * 2 + 0.13 * abs(gap):
                continue
            history.append((column, hit))
            old = next((p for p in reversed(history) if abs(p[0] - column) >= 0.045 * w), None)
            if old:
                slope = (hit - old[1]) / (column - old[0]) + coeff[0] * (column - old[0])
        return history

    traced = np.array(follow(-1)[:0:-1] + follow(1))
    span = np.ptp(traced[:, 0])
    if span < 0.65 * w:
        return None
    # A curved hypothesis can still snap onto a straight floor while tracing.
    # Require the observed ink itself to bend, not just the proposed quadratic.
    traced_coeff = np.polyfit(traced[:, 0], traced[:, 1], 2)
    if traced_coeff[0] * span * span < max(9, 0.09 * h):
        return None
    return (
        quality * np.ptp(traced[:, 0]) / w,
        coeff,
        traced,
        np.median(abs(y[idx] - np.polyval(coeff, x[idx]))),
    )


def measure(image, bbox, origin=None, exclude=()):
    h, w = image.shape[:2]
    x0, y0 = np.maximum([0, 0], np.floor(bbox[:2]).astype(int) - 3)
    x1, y1 = np.minimum([w, h], np.ceil(bbox[2:]).astype(int) + 4)
    if x1 - x0 < 16 or y1 - y0 < 6:
        raise ValueError("trajectory_unmeasured")
    k = min(1.0, 560 / (x1 - x0), 560 / (y1 - y0))
    crop = cv2.resize(image[y0:y1, x0:x1], None, fx=k, fy=k, interpolation=cv2.INTER_AREA)
    gray = cv2.cvtColor(crop, cv2.COLOR_BGR2GRAY)
    hue, sat, val = cv2.split(cv2.cvtColor(crop, cv2.COLOR_BGR2HSV))
    chromatic = (sat > 70) & (val > 65)
    masks = []
    for center in range(0, 180, 15):
        colour = chromatic & (abs((hue.astype(int) - center + 90) % 180 - 90) <= 10)
        if colour.any(axis=0).mean() > 0.30:
            masks.append(colour)
    dark = gray < min(215, np.percentile(gray, 85) - 35)
    masks.append(dark)
    best = None
    for mask in masks:
        for box in exclude:
            left, top, right, bottom = np.rint((np.array(box) - [x0, y0, x0, y0]) * k).astype(int)
            mask[max(0, top) : max(0, bottom + 1), max(0, left) : max(0, right + 1)] = False
        # Remove broad patches of paper/colour, retaining narrow strokes.
        width = max(7, int(0.035 * min(mask.shape)) | 1)
        thick = cv2.morphologyEx(
            mask.astype(np.uint8), cv2.MORPH_OPEN, np.ones((width, width), np.uint8)
        )
        fit = _curve(mask & ~thick.astype(bool))
        if fit and (best is None or fit[0] > best[0]):
            best = fit
    if best is None:
        raise ValueError("trajectory_unmeasured")
    score, coeff, traced, residual = best
    xs = np.linspace(traced[0, 0], traced[-1, 0], 65)
    points = np.column_stack([xs / k + x0, np.interp(xs, traced[:, 0], traced[:, 1]) / k + y0])
    a, b, c = np.polyfit(points[:, 0], points[:, 1], 2)
    start = origin[0] if origin is not None else points[0, 0]
    return dict(
        coefficients=[a, b, c],
        points=points.tolist(),
        angle_deg=math.degrees(math.atan(-(2 * a * start + b))),
        residual_px=float(residual / k),
        confidence=float(min(0.95, score)),
    )


def register_flight(scene, evidence):
    """Associate launch and landing marks before counting physical bodies."""
    tracks = [ann for ann in scene["annotations"] if ann["id"].startswith("trajectory_")]
    if len(tracks) != 1 or any(b["type"] not in {"ball", "bob"} for b in scene["bodies"]):
        return
    track = tracks[0]
    points = track["geometry"]["points"]
    ends = np.asarray([points[0], points[-1]], float)
    span = abs(ends[1, 0] - ends[0, 0])
    arrows = [
        a["geometry"]["points"] for a in scene["annotations"] if a["id"].startswith("velocity")
    ]
    markers = {}
    for body in scene["bodies"]:
        distances = np.linalg.norm(ends - body["anchor"], axis=1)
        i = int(distances.argmin())
        radius = max(np.subtract(body["bbox"][2:], body["bbox"][:2])) / 2
        bridged = any(
            math.dist(tail, body["anchor"]) < 2 * radius and math.dist(head, ends[i]) < 0.08 * span
            for tail, head in arrows
        )
        if (distances[i] > max(2.8 * radius, 0.10 * span) and not bridged) or i in markers:
            return
        markers[i] = body
    if arrows:
        closest = min(arrows, key=lambda p: np.linalg.norm(ends - p[0], axis=1).min())
        launch = int(np.linalg.norm(ends - closest[0], axis=1).argmin())
    elif len(markers) == 1:
        launch = next(iter(markers))
    elif abs(ends[0, 1] - ends[1, 1]) > 0.04 * span:
        launch = int(np.argmin(ends[:, 1]))
    else:
        # Without height or a vector, a larger drawn launch object is evidence
        # for the start. Equal symbols default to left-to-right.
        launch = (
            max(
                markers,
                key=lambda i: np.prod(np.subtract(markers[i]["bbox"][2:], markers[i]["bbox"][:2])),
            )
            if markers
            else 0
        )
    for i, body in markers.items():
        ends[i] = body["anchor"]
    if launch:
        ends = ends[::-1]
    fit = evidence[track["id"]]
    xs = np.linspace(ends[0, 0], ends[1, 0], 65)
    # Keep the measured shape, including curves stylised away from a parabola.
    source = np.asarray(points)
    left, right = sorted(ends, key=lambda p: p[0])
    interior = source[(source[:, 0] > left[0]) & (source[:, 0] < right[0])]
    source = np.vstack([left, interior, right])
    ys = np.interp(xs, source[:, 0], source[:, 1])
    track["geometry"]["points"] = np.column_stack([xs, ys]).tolist()
    fit["points"] = track["geometry"]["points"]
    a, b, _ = fit["coefficients"]
    fit["angle_deg"] = math.degrees(math.atan(-(2 * a * xs[0] + b)))
    old = track["id"]
    track["id"] = old.replace("trajectory_", "trajectory_printed_", 1)
    evidence[track["id"]] = evidence.pop(old)
    other = markers.get(1 - launch)
    if other and launch in markers:
        scene["bodies"].remove(other)
        scene["annotations"].append(
            dict(
                id="landing_mark_" + other["id"],
                type="axis",
                geometry=dict(points=other["mask"], bbox=other["bbox"]),
            )
        )
        scene["forces"] = [f for f in scene["forces"] if f["body"] != other["id"]]


def recover_flight(image, scene, evidence, texts):
    """A launch arrow or a pair of round markers can delimit a missed path."""
    bodies = scene["bodies"]
    if not bodies or len(bodies) > 2 or any(b["type"] != "ball" for b in bodies):
        return
    if any(s["type"] == "incline" for s in scene["surfaces"]):
        return
    h, w = image.shape[:2]
    arrow = next((a for a in scene["annotations"] if a["id"].startswith("velocity")), None)
    if len(bodies) == 2:
        start, end = sorted(b["anchor"][0] for b in bodies)
    elif arrow:
        tail, head = arrow["geometry"]["points"]
        x = bodies[0]["anchor"][0]
        start, end = (x, w - 1) if head[0] >= tail[0] else (0, x)
    else:
        return
    if end - start < 0.25 * w:
        return
    box = [start, 0, end, h]
    try:
        fit = measure(image, box, exclude=texts)
    except ValueError:
        return
    if fit["confidence"] < 0.55:
        return
    ends = [fit["points"][0], fit["points"][-1]]
    if not all(min(math.dist(b["anchor"], p) for p in ends) < 0.1 * (end - start) for b in bodies):
        return
    ref = "trajectory_recovered"
    scene["annotations"].append(
        dict(id=ref, type="axis", geometry=dict(points=fit["points"], bbox=box))
    )
    evidence[ref] = fit
