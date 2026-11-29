"""Ink-based body masks and outward terminal axes, in native pixel space."""

import math

import cv2
import numpy as np


def stroke_width(binary):
    radii = cv2.distanceTransform(binary, cv2.DIST_L2, 5)
    values = radii[radii > 0]
    return max(1.0, float(np.percentile(values, 75)) * 2 - 1) if len(values) else 1.0


def binary_image(image, alternative=False):
    gray = cv2.cvtColor(image, cv2.COLOR_BGR2GRAY) if image.ndim == 3 else image.copy()
    background = cv2.GaussianBlur(gray, (0, 0), max(8, min(gray.shape) / 30))
    normalized = cv2.divide(gray, np.maximum(background, 1), scale=255)
    rough = cv2.threshold(normalized, 0, 255, cv2.THRESH_BINARY_INV + cv2.THRESH_OTSU)[1]
    width = stroke_width(rough)
    block = int(np.clip(round(width * 16 + 15), 15, 101)) | 1
    constant = 6 if alternative else 12
    return cv2.adaptiveThreshold(
        normalized,
        255,
        cv2.ADAPTIVE_THRESH_GAUSSIAN_C,
        cv2.THRESH_BINARY_INV,
        block,
        constant,
    )


def ink_at(binary, xy, radius=1):
    x, y = map(lambda v: int(round(v)), xy)
    h, w = binary.shape
    return bool(
        binary[
            max(0, y - radius) : min(h, y + radius + 1),
            max(0, x - radius) : min(w, x + radius + 1),
        ].any()
    )


def _sample(binary, points):
    """Nearest-pixel sampling with a blank border for out-of-image locations."""
    x, y = np.rint(points).astype(np.int32).T
    h, w = binary.shape
    valid = (x >= 0) & (x < w) & (y >= 0) & (y < h)
    result = np.zeros(len(points), dtype=bool)
    result[valid] = binary[y[valid], x[valid]] > 0
    return result


def refine_terminals(binary, components):
    """Fit a shared lead axis using ink outside both ends, then find body edges.

    An axis change needs support on both sides. Uncertain/missing ink keeps the
    detector axis; refinement never searches an arbitrary neighboring wire.
    """
    width = stroke_width(binary)
    masks = []
    for c in components:
        x, y, right, bottom = c.bbox
        if right <= x or bottom <= y:
            continue
        center = np.array([(x + right) / 2, (y + bottom) / 2])
        original = np.array(c.terminals[1].xy) - np.array(c.terminals[0].xy)
        if c.type in {"battery", "dc_source", "capacitor"} and max(abs(original)) > 3 * min(
            abs(original)
        ):
            vertical = abs(original[1]) > abs(original[0])
            face = binary.T if vertical else binary
            a, t, r, b = map(round, (y, x, bottom, right) if vertical else c.bbox)
            reach = max(9, min(32, round(0.6 * (r - a))))
            a, t = max(0, a), max(0, t)
            r, b = min(face.shape[1] - 1, r), min(face.shape[0] - 1, b)
            bands = (face[t : b + 1, max(0, a - reach) : a], face[t : b + 1, r + 1 : r + reach + 1])
            if all(region.shape[1] >= 0.75 * reach and region.shape[0] for region in bands):
                locations = []
                for region in bands:
                    scores = (region > 0).mean(axis=1)
                    rows = np.flatnonzero(scores >= max(0.75, scores.max() - 0.055))
                    if rows.size:
                        locations.append(t + float(np.median(rows)))
                if len(locations) == 2 and abs(locations[0] - locations[1]) < max(4, 0.3 * (b - t)):
                    ends = [(a, locations[0]), (r, locations[1])]
                    if original[int(vertical)] < 0:
                        ends.reverse()
                    for terminal, p in zip(c.terminals, ends):
                        terminal.xy = p[::-1] if vertical else p
                    masks.append(np.int32([[x, y], [right, y], [right, bottom], [x, bottom]]))
                    continue
        if c.type in {"ammeter", "voltmeter", "galvanometer"} or getattr(
            c, "_measured_contacts", False
        ):
            # Text beside a meter can resemble another lead. Its measured face
            # and external leads already determine its terminals.
            masks.append(
                np.array([(x, y), (right, y), (right, bottom), (x, bottom)])
                .round()
                .astype(np.int32)
            )
            continue
        if c.type == "resistor" and min(abs(original)) > 0.28 * np.linalg.norm(original):
            length = np.linalg.norm(original)
            axis = original / length
            normal = np.array([-axis[1], axis[0]])
            a, b = (np.array(t.xy) for t in c.terminals)
            pad = min(length * 0.19, max(4, min(right - x, bottom - y) * 0.23))
            masks.append(
                np.array([a - normal * pad, b - normal * pad, b + normal * pad, a + normal * pad])
                .round()
                .astype(np.int32)
            )
            continue
        angle = math.atan2(original[1], original[0]) if np.linalg.norm(original) else 0.0
        candidates = [angle, 0.0, math.pi / 4, math.pi / 2, 3 * math.pi / 4]
        # A symbol drawn at an arbitrary slant (a resistor on a diagonal branch): its
        # box diagonals and the principal axis of its own ink are candidate axes too.
        if right - x > 2 and bottom - y > 2:
            diagonal = math.atan2(bottom - y, right - x)
            candidates += [diagonal, math.pi - diagonal]
            body = binary[int(max(0, y)) : int(bottom) + 1, int(max(0, x)) : int(right) + 1]
            ys, xs = np.nonzero(body)
            if len(xs) >= 12:
                spread = np.cov(np.stack([xs, ys]).astype(float))
                values, vectors = np.linalg.eigh(spread)
                if values[1] > 1.5 * max(values[0], 1e-9):
                    major = vectors[:, 1]
                    candidates.append(math.atan2(major[1], major[0]))
        corners = np.array([[x, y], [right, y], [right, bottom], [x, bottom]]) - center
        best = None
        for theta in candidates:
            axis = np.array([math.cos(theta), math.sin(theta)])
            normal = np.array([-axis[1], axis[0]])
            half = float(np.max(np.abs(corners @ axis)))
            # A switch lever can put the axis near one side of a large box.
            reach = int(min(right - x, bottom - y) * 0.45)
            offsets = np.arange(-reach, reach + 1)
            distances = half + np.arange(2, 19)
            probes = (
                center
                + offsets[:, None, None, None] * normal
                + np.array([-1, 1])[None, :, None, None] * distances[None, None, :, None] * axis
            )
            supports = (
                _sample(binary, probes.reshape(-1, 2)).reshape(len(offsets), 2, -1).mean(axis=2)
            )
            for offset, support in zip(offsets, supports):
                origin = center + normal * offset
                quality = min(support) + 0.2 * sum(support) - 0.004 * abs(offset)
                if min(support) >= 0.25 and (best is None or quality > best[0] + 1e-9):
                    best = quality, origin, axis, normal, half
        if best is None:
            axis = original / max(1e-9, np.linalg.norm(original))
            if not np.linalg.norm(axis):
                axis = np.array([1.0, 0.0])
            normal = np.array([-axis[1], axis[0]])
            origin = center
            half = float(np.max(np.abs(corners @ axis)))
        else:
            _, origin, axis, normal, half = best
            if np.dot(axis, original) < 0:
                axis = -axis
                normal = -normal
        across = float(np.max(np.abs((corners + center - origin) @ normal))) + 2
        axial = np.arange(-half, half + 1)
        lateral = np.arange(-across, across + 1)
        # Bound scratch space when a loose box covers a large part of a page.
        body_rows = np.zeros(len(axial), dtype=bool)
        batch = max(1, 65536 // len(lateral))
        for start in range(0, len(axial), batch):
            chunk = axial[start : start + batch]
            probes = origin + chunk[:, None, None] * axis + lateral[None, :, None] * normal
            occupied = _sample(binary, probes.reshape(-1, 2)).reshape(len(chunk), len(lateral))
            span = len(lateral) - 1 - occupied.argmax(axis=1) - occupied[:, ::-1].argmax(axis=1)
            body_rows[start : start + batch] = occupied.any(axis=1) & (span > max(3, width * 2.2))
        profile = axial[body_rows]
        # No recognizable body: retain the detector's full cut, never join its ends.
        lo, hi = (min(profile) - 1, max(profile) + 1) if len(profile) >= 2 else (-half, half)
        lo, hi = max(-half, lo), min(half, hi)
        for t, distance in zip(c.terminals, (lo, hi)):
            t.xy = tuple(float(v) for v in origin + axis * distance)
        c.orientation_deg = math.degrees(math.atan2(axis[1], axis[0])) % 180
        polygon = np.array(
            [
                origin + axis * d + normal * n
                for d, n in [
                    (lo, -across - 1),
                    (hi, -across - 1),
                    (hi, across + 1),
                    (lo, across + 1),
                ]
            ]
        )
        masks.append(polygon.round().astype(np.int32))
    return masks


def erase_label_preserving_wires(binary, bbox, width):
    """Erase tight glyph ink while retaining a straight continuation on both sides."""
    h, w = binary.shape
    x, y, right, bottom = map(int, bbox)
    x, y, right, bottom = max(0, x), max(0, y), min(w - 1, right), min(h - 1, bottom)
    if right <= x or bottom <= y:
        return
    margin = max(12, int(width * 5))
    a, b, c, d = (
        max(0, x - margin),
        max(0, y - margin),
        min(w, right + margin + 1),
        min(h, bottom + margin + 1),
    )
    crop = binary[b:d, a:c].copy()
    lines = cv2.HoughLinesP(
        crop,
        1,
        np.pi / 360,
        threshold=max(10, margin),
        minLineLength=max(12, min(right - x, bottom - y) + margin),
        maxLineGap=3,
    )
    retained = np.zeros_like(crop)
    # Padded label boxes can graze a rail that ends at a component inside the
    # box. Preserve its measured ink near the parallel edge if the rail also
    # extends outside the label. Never draw across a gap between pixels.
    for ink, keep, left, top, end, base in (
        (crop, retained, x - a, y - b, right - a, bottom - b),
        (crop.T, retained.T, y - b, x - a, bottom - b, right - a),
    ):
        band = max(2, min(10, round((base - top) * 0.15)))
        for row in (*range(top, min(top + band, base)), *range(max(top, base - band), base + 1)):
            switches = np.diff(np.r_[False, ink[row] > 0, False].astype(np.int8))
            for start, stop in zip(np.flatnonzero(switches == 1), np.flatnonzero(switches == -1)):
                outside = (start <= left - 5 and stop > left) or (stop > end + 5 and start <= end)
                if outside and stop - start >= max(16, 7 * width):
                    keep[row, start:stop] = 255
    if lines is not None:
        for xx, yy, xx2, yy2 in lines.reshape(-1, 4):
            p = np.array([xx + a, yy + b], float)
            q = np.array([xx2 + a, yy2 + b], float)
            delta = q - p
            length = np.linalg.norm(delta)
            if length < 1:
                continue
            unit = delta / length
            # Intersect the measured line with the erased rectangle. Ink must
            # continue outside *both* ends, not merely touch one glyph edge.
            samples = [p + unit * v for v in np.arange(0, length + 1)]
            inside = [
                i for i, r in enumerate(samples) if x <= r[0] <= right and y <= r[1] <= bottom
            ]
            if not inside or min(inside) < 4 or max(inside) > len(samples) - 5:
                continue
            left = samples[max(0, min(inside) - 6) : min(inside)]
            after = samples[max(inside) + 1 : max(inside) + 7]
            if (
                min(sum(ink_at(binary, r) for r in side) / len(side) for side in (left, after))
                < 0.8
            ):
                continue
            cv2.line(retained, (xx, yy), (xx2, yy2), 255, max(1, round(width) + 1))
    # The foreground test shrinks a padded OCR rectangle to its actual glyph ink.
    target = binary[y : bottom + 1, x : right + 1]
    target[target > 0] = 0
    restored = cv2.bitwise_and(crop, retained)
    target[:] = restored[y - b : bottom - b + 1, x - a : right - a + 1]


def terminal_hit(terminal, other, candidates, tolerance, width):
    if not len(candidates):
        return None
    origin = np.array(terminal.xy)
    axis = origin - np.array(other.xy)
    axis /= max(1e-9, np.linalg.norm(axis))
    delta = candidates - origin
    along = delta @ axis
    normal = np.abs(delta[:, 0] * axis[1] - delta[:, 1] * axis[0])
    distance = np.linalg.norm(delta, axis=1)
    allowed = (
        (along >= -max(2, width))
        & (along <= tolerance)
        & (normal <= max(2.5, width * 1.5) + np.maximum(0, along) * 0.08)
    )
    indices = np.flatnonzero(allowed)
    if not len(indices):
        return None
    selected = min(indices, key=lambda i: (max(0, along[i]) + normal[i] * 3, distance[i]))
    return tuple(map(int, candidates[selected])), float(normal[selected])
