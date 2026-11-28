"""Exclude periodic dashed/dotted annotation strokes without erasing crossing wires."""

import math
import cv2
import numpy as np


def _runs(values):
    """(value, start, length) for each run of equal booleans."""
    runs = []
    start = 0
    for i in range(1, len(values) + 1):
        if i == len(values) or values[i] != values[start]:
            runs.append((values[start], start, i - start))
            start = i
    return runs


def dashed_mask(binary):
    """Mask the dashes of dashed annotation lines (boxes, guides), never solid wire.

    A dashed line alternates short ink dashes with gaps of *blank* paper. A resistor
    zig-zag sampled along its wire axis also alternates ink and gaps, but its gaps are
    flanked by the zig-zag's own strokes, so gaps must be clean across the line. Only
    the dash runs themselves are removed: a long solid run on the same line is a wire.
    """
    mask = np.zeros_like(binary)
    lines = cv2.HoughLinesP(binary, 1, np.pi / 180, threshold=18, minLineLength=55, maxLineGap=18)
    if lines is None:
        return mask
    h, w = binary.shape
    radii = cv2.distanceTransform((binary > 0).astype(np.uint8), cv2.DIST_L2, 5)
    values = radii[radii > 0]
    width = max(1.0, float(np.percentile(values, 75)) * 2 - 1) if len(values) else 1.0
    reach = max(5, int(round(width * 3)))

    def inked(a, b):
        return 0 <= a < w and 0 <= b < h and bool(binary[b, a])

    for entry in np.asarray(lines).reshape(-1, 4):
        x, y, x2, y2 = map(int, entry)
        length = math.hypot(x2 - x, y2 - y)
        if length < 55:
            continue
        ux, uy = (x2 - x) / length, (y2 - y) / length
        nx, ny = -uy, ux
        coords = [(round(x + ux * i), round(y + uy * i)) for i in range(round(length) + 1)]
        ink = [inked(a, b) for a, b in coords]
        runs = _runs(ink)
        dashes = [r for r in runs if r[0] and r[2] <= 24]
        gaps = [r for r in runs if not r[0]]
        if len(dashes) < 4 or len(gaps) < 3:
            continue

        def clean(run):
            _, start, n = run
            touched = 0
            for i in range(start, start + n):
                a, b = coords[i]
                if any(
                    inked(round(a + nx * d * s), round(b + ny * d * s))
                    for d in range(2, reach + 1)
                    for s in (-1, 1)
                ):
                    touched += 1
            return touched <= max(1, n // 4)

        # Interior gaps only: the ends of a Hough segment run into whatever is nearby.
        interior = [g for g in gaps if 0 < g[1] and g[1] + g[2] < len(ink)]
        if len(interior) < 3:
            continue
        clean_gaps = [g for g in interior if clean(g)]
        if len(clean_gaps) < max(3, 0.6 * len(interior)):
            continue
        gap_sizes = [g[2] for g in clean_gaps]
        dash_sizes = [d[2] for d in dashes]
        if not 1.5 <= np.median(gap_sizes) <= 18:
            continue
        if np.std(gap_sizes) / max(1, np.mean(gap_sizes)) > 0.65:
            continue
        if np.std(dash_sizes) / max(1, np.mean(dash_sizes)) > 0.75:
            continue
        clean_starts = {g[1] for g in clean_gaps}
        longest_dash = max(4, 2.5 * float(np.median(dash_sizes)))
        for index, (value, start, n) in enumerate(runs):
            if not value or n > longest_dash:
                continue
            # A dash sits between blank gaps; a run touching a solid wire is not a dash.
            before = runs[index - 1] if index > 0 else None
            after = runs[index + 1] if index + 1 < len(runs) else None
            neighbours = [r for r in (before, after) if r is not None]
            if not neighbours or not all(r[1] in clean_starts for r in neighbours):
                continue
            for a, b in coords[start : start + n]:
                if not (0 <= a < w and 0 <= b < h):
                    continue
                # Continuous ink on both perpendicular sides is a real crossing wire.
                crossing = all(inked(round(a + nx * d), round(b + ny * d)) for d in [-7, -5, 5, 7])
                if not crossing:
                    cv2.circle(mask, (a, b), 2, 255, -1)
    # A neighboring removal disk must not nick an uninterrupted crossing wire.
    protected = cv2.bitwise_or(
        cv2.morphologyEx(binary, cv2.MORPH_OPEN, np.ones((30, 1), np.uint8)),
        cv2.morphologyEx(binary, cv2.MORPH_OPEN, np.ones((1, 30), np.uint8)),
    )
    mask[protected > 0] = 0
    return mask


def preserve_terminal_leads(binary, mask, components, stroke):
    """Keep continuous ink leaving a terminal when a dashed guide overlaps its axis."""
    if not mask.any():
        return
    height, width = binary.shape
    radius = max(1.5, min(4, 1.5 * stroke))
    for part in components:
        ends = [np.array(t.xy, dtype=float) for t in part.terminals]
        length = float(np.linalg.norm(ends[1] - ends[0]))
        if length < 2:
            continue
        for tip, other in (ends, ends[::-1]):
            axis = (tip - other) / length
            end = tip + axis * min(70, max(15, 1.6 * length))
            lo = np.maximum(0, np.floor(np.minimum(tip, end) - radius - 3)).astype(int)
            hi = np.minimum((width, height), np.ceil(np.maximum(tip, end) + radius + 3)).astype(int)
            x, y = lo
            r, b = hi
            if x >= r or y >= b or not mask[y:b, x:r].any():
                continue
            yy, xx = np.ogrid[y:b, x:r]
            dx, dy = xx - tip[0], yy - tip[1]
            axial = dx * axis[0] + dy * axis[1]
            perp = np.abs(dy * axis[0] - dx * axis[1])
            corridor = (axial >= -2) & (perp <= radius) & (binary[y:b, x:r] != 0)
            _, labels = cv2.connectedComponents(corridor.astype(np.uint8))
            touched = np.unique(labels[(np.abs(axial) <= 2) & (perp <= radius)])
            # Selecting only the connected ink prevents jumping a blank gap to
            # a separate dash or to the opposite contact of an open switch.
            touched = touched[touched != 0]
            if touched.size:
                mask[y:b, x:r][np.isin(labels, touched)] = 0
