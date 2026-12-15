# SPDX-License-Identifier: AGPL-3.0-only
"""Native-pixel measurements with explicit fit evidence; no detector-box angles."""

from collections import deque
import math

import cv2
import numpy as np
from scipy.signal import find_peaks

FIT_THRESHOLDS = {
    "printed": dict(line_band=3.5, line_gap=12, circle_band=2.5),
    "handwritten": dict(line_band=7.0, line_gap=20, circle_band=4.5),
}


def thresholds(style):
    return FIT_THRESHOLDS["handwritten" if style == "handwritten" else "printed"]


def foreground(image):
    gray = cv2.cvtColor(image, cv2.COLOR_BGR2GRAY) if image.ndim == 3 else image
    border = np.concatenate([gray[0], gray[-1], gray[:, 0], gray[:, -1]])
    return np.uint8(gray < min(220, float(np.median(border)) - 30)) * 255


def crop_mask(image, bbox, exclude=(), pad=3):
    h, w = image.shape[:2]
    x, y, z, v = bbox
    x, y, z, v = (
        max(0, int(x) - pad),
        max(0, int(y) - pad),
        min(w, math.ceil(z) + pad),
        min(h, math.ceil(v) + pad),
    )
    mask = foreground(image[y:v, x:z])
    for a, b, c, d in exclude:
        cv2.rectangle(
            mask, (max(0, int(a) - x), max(0, int(b) - y)), (int(c) - x, int(d) - y), 0, -1
        )
    return mask, np.array([x, y], float)


def _line_angle(line):
    a, b, c, d = line
    return math.degrees(math.atan2(-(d - b), c - a)) % 180.0


def fit_line(image, bbox, exclude=(), orientation=None, *, style="printed", reference_deg=None):
    """Best-supported straight line in bbox.

    reference_deg: angle of the measured floor. A photographed page tilts the floor
    by a few degrees; an incline must then differ from the floor, not from the
    image horizontal, or the hatched ground line wins over the slope.
    """
    settings = thresholds(style)
    mask, offset = crop_mask(image, bbox, exclude)
    if orientation == "incline" and np.count_nonzero(mask) > 0.12 * mask.size:
        # Hough votes inside a shaded ramp can support almost any diagonal.
        # Measure the strongest printed ridges on its surface instead.
        x, y = offset.astype(int)
        h, w = mask.shape
        crop = image[y : y + h, x : x + w]
        gray = cv2.cvtColor(crop, cv2.COLOR_BGR2GRAY) if crop.ndim == 3 else crop
        radius = max(9, min(33, round(0.035 * min(h, w)))) | 1
        contrast = cv2.morphologyEx(
            gray, cv2.MORPH_BLACKHAT, cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (radius, radius))
        )
        strong = np.where(
            (mask > 0) & (contrast > max(22, 0.48 * np.percentile(contrast, 99))), 255, 0
        ).astype(np.uint8)
        if (strong > 0).any(axis=0).mean() > 0.35:
            mask = strong
    lines = cv2.HoughLinesP(
        mask, 1, np.pi / 720, 12, minLineLength=12, maxLineGap=settings["line_gap"]
    )
    if lines is None:
        raise ValueError("line_unmeasured")
    candidates = list(lines[:, 0])
    if orientation:

        def allowed(line):
            dx, dy = abs(line[2] - line[0]), abs(line[3] - line[1])
            if orientation in {"floor", "ceiling"}:
                return dx > 3 * dy
            if orientation == "wall":
                return dy > 3 * dx
            if reference_deg is not None:
                rel = abs((_line_angle(line) - reference_deg + 90.0) % 180.0 - 90.0)
                return 4.5 < rel < 84.0
            return dx > 0 and 0.08 < dy / dx < 10

        candidates = [line for line in candidates if allowed(line)]
    if not candidates:
        raise ValueError("line_unmeasured")
    points = np.column_stack(np.where(mask > 0)[::-1]).astype(float)

    def support(line):
        a, b, c, d = line
        delta = points - [a, b]
        length = math.hypot(c - a, d - b)
        residual = np.abs((c - a) * delta[:, 1] - (d - b) * delta[:, 0]) / max(1, length)
        return int(np.count_nonzero(residual <= settings["line_band"])), length

    # An occluded incline can have two short collinear pieces, while its rope
    # is one longer piece. Rank all collinear ink, not one Hough span.
    a, b, c, d = max(candidates, key=support)
    direction = np.array([c - a, d - b], float)
    direction /= np.linalg.norm(direction)
    delta = points - np.array([a, b])
    residual = np.abs(direction[0] * delta[:, 1] - direction[1] * delta[:, 0])
    inliers = points[residual <= settings["line_band"]]
    if len(inliers) < 8:
        raise ValueError("line_unmeasured")
    vx, vy, x, y = cv2.fitLine(inliers.astype(np.float32), cv2.DIST_HUBER, 0, 0.01, 0.01).ravel()
    u = np.array([vx, vy], float)
    if u[0] < 0 or abs(u[0]) < 0.001 and u[1] < 0:
        u *= -1
    origin = np.array([x, y])
    t = (inliers - origin) @ u
    endpoints = [origin + u * t.min() + offset, origin + u * t.max() + offset]
    delta = inliers - origin
    error = float(np.median(np.abs(u[0] * delta[:, 1] - u[1] * delta[:, 0])))
    return {
        "points": [p.tolist() for p in endpoints],
        "angle_deg": math.degrees(math.atan2(-u[1], u[0])),
        "length_px": float(t.max() - t.min()),
        "residual_px": error,
        "confidence": min(0.95, 0.95 / (1 + error / 3)),
    }


def extend_along_ink(image, a, b, *, gaps=(), style="printed", max_gap=14):
    """Extend segment a-b along its own direction while printed ink continues.

    A detector box often covers only part of a slope, and the body drawn on it
    hides a stretch of the line. Walking along the fitted line in the full image
    recovers the whole printed slope. Gaps are bridged up to max_gap pixels, or
    across a gap box (the body resting on the line) when the walk enters one.
    The line is refitted to the recovered ink between walks, so a small angle
    error on a short detector box does not drift off a long slope.

    Returns (a, b, angle_deg) with the angle in the fit_line convention.
    """
    mask = foreground(image) > 0
    h, w = mask.shape
    band = max(2, int(round(thresholds(style)["line_band"])))
    a, b = np.asarray(a, float), np.asarray(b, float)
    if float(np.linalg.norm(b - a)) < 4:
        u = (b - a) / max(1e-6, float(np.linalg.norm(b - a)))
        return a.tolist(), b.tolist(), math.degrees(math.atan2(-u[1], u[0]))
    ys, xs = np.nonzero(mask)
    ink = np.column_stack([xs, ys]).astype(float)

    def in_gap_box(p):
        return any(x0 - 2 <= p[0] <= x1 + 2 and y0 - 2 <= p[1] <= y1 + 2 for x0, y0, x1, y1 in gaps)

    def walk(start, direction, normal):
        end, miss, p = start.copy(), 0, start.copy()
        while True:
            p = p + direction
            if not (0 <= p[0] < w and 0 <= p[1] < h):
                break
            hit = False
            for s_ in range(-band, band + 1):
                x, y = int(round(p[0] + normal[0] * s_)), int(round(p[1] + normal[1] * s_))
                if 0 <= x < w and 0 <= y < h and mask[y, x]:
                    hit = True
                    break
            if hit:
                end, miss = p.copy(), 0
            elif in_gap_box(p):
                continue
            else:
                miss += 1
                if miss > max_gap:
                    break
        return end

    original = (a.copy(), b.copy())
    for _ in range(3):
        length = float(np.linalg.norm(b - a))
        u = (b - a) / length
        n = np.array([-u[1], u[0]])
        a, b = walk(a, -u, n), walk(b, u, n)
        # refit to the ink within the band of the walked segment
        d = ink - a
        t = d @ u
        r = np.abs(d @ n)
        span = float(np.linalg.norm(b - a))
        sel = ink[(r <= band) & (t >= 0) & (t <= span)]
        if len(sel) < 12:
            break
        vx, vy, x0, y0 = cv2.fitLine(sel.astype(np.float32), cv2.DIST_HUBER, 0, 0.01, 0.01).ravel()
        v = np.array([vx, vy], float)
        if v @ u < 0:
            v = -v
        o = np.array([x0, y0], float)
        a, b = o + v * ((a - o) @ v), o + v * ((b - o) @ v)
    # never shorter than the measured detector segment
    u = (b - a) / max(1e-6, float(np.linalg.norm(b - a)))
    lo = min((original[0] - a) @ u, (original[1] - a) @ u, 0.0)
    hi = max((original[0] - a) @ u, (original[1] - a) @ u, float(np.linalg.norm(b - a)))
    a, b = a + u * lo, a + u * hi
    if u[0] < 0 or abs(u[0]) < 0.001 and u[1] < 0:
        u = -u
    return a.tolist(), b.tolist(), math.degrees(math.atan2(-u[1], u[0]))


def fit_circle(image, bbox, *, style="printed"):
    mask, offset = crop_mask(image, bbox, pad=2)
    points = np.column_stack(np.where(mask > 0)[::-1]).astype(float) + offset
    centre = np.array([(bbox[0] + bbox[2]) / 2, (bbox[1] + bbox[3]) / 2])
    radius = min(bbox[2] - bbox[0], bbox[3] - bbox[1]) / 2
    distances = np.linalg.norm(points - centre, axis=1)
    lower, upper = (0.5, 1.4) if style == "handwritten" else (0.65, 1.22)
    points = points[(distances > radius * lower) & (distances < radius * upper)]
    if len(points) < 12:
        raise ValueError("circle_unmeasured")
    for _ in range(4):
        A = np.column_stack([2 * points, np.ones(len(points))])
        cx, cy, c = np.linalg.lstsq(A, np.sum(points**2, axis=1), rcond=None)[0]
        radius2 = c + cx * cx + cy * cy
        if radius2 <= 0:
            raise ValueError("circle_unmeasured")
        centre, radius = np.array([cx, cy]), math.sqrt(radius2)
        residual = np.abs(np.linalg.norm(points - centre, axis=1) - radius)
        keep = residual <= max(thresholds(style)["circle_band"], float(np.median(residual)) * 2)
        if keep.all() or keep.sum() < 12:
            break
        points = points[keep]
    if (
        not min(bbox[2] - bbox[0], bbox[3] - bbox[1]) * 0.25
        <= radius
        <= max(bbox[2] - bbox[0], bbox[3] - bbox[1]) * 0.7
    ):
        raise ValueError("circle_unmeasured")
    return {
        "center": centre.tolist(),
        "radius_px": radius,
        "residual_px": float(np.median(residual)),
        "confidence": min(0.95, 0.95 / (1 + float(np.median(residual)) / 3)),
    }


def skeleton(mask):
    """One-pixel centre line that keeps strokes connected.

    The morphological skeleton (erode/open residue) splits thick diagonal
    strokes into short pieces, so a pendulum string drawn at 20-30 degrees lost
    the piece touching the bob and was rejected as unattached. Zhang-Suen
    thinning (scikit-image) preserves connectivity; the morphological version
    stays as a fallback.
    """
    try:
        from skimage.morphology import skeletonize

        return skeletonize(mask > 0).astype(np.uint8) * 255
    except ImportError:
        pass
    mask = mask.copy()
    result = np.zeros_like(mask)
    cross = cv2.getStructuringElement(cv2.MORPH_CROSS, (3, 3))
    while np.any(mask):
        eroded = cv2.erode(mask, cross)
        result |= cv2.subtract(mask, cv2.dilate(eroded, cross))
        mask = eroded
    return result


def trace(image, bbox, exclude=(), *, style="printed", min_segment_pixels=8, anchors=()):
    mask, offset = crop_mask(image, bbox, exclude, pad=4)
    if style == "handwritten":
        mask = cv2.morphologyEx(mask, cv2.MORPH_CLOSE, np.ones((3, 3), np.uint8))
    skel = skeleton(mask)
    count, labels, stats, _ = cv2.connectedComponentsWithStats(skel, 8)
    segments = []
    all_points = []
    for label in range(1, count):
        minimum = min_segment_pixels
        center = offset + [
            stats[label, cv2.CC_STAT_LEFT] + stats[label, cv2.CC_STAT_WIDTH] / 2,
            stats[label, cv2.CC_STAT_TOP] + stats[label, cv2.CC_STAT_HEIGHT] / 2,
        ]
        # Preserve observed short dashes at known junctions; never extend a
        # geometric endpoint across blank pixels to make an attachment fit.
        if any(math.dist(center, anchor) <= 20 for anchor in anchors):
            minimum = min(minimum, 3)
        if stats[label, cv2.CC_STAT_AREA] < minimum:
            continue
        points = set(zip(*np.where(labels == label)))

        def farthest(start):
            todo = deque([start])
            parent = {start: None}
            end = start
            while todo:
                end = todo.popleft()
                for dy, dx in (
                    (-1, -1),
                    (-1, 0),
                    (-1, 1),
                    (0, -1),
                    (0, 1),
                    (1, -1),
                    (1, 0),
                    (1, 1),
                ):
                    near = (end[0] + dy, end[1] + dx)
                    if near in points and near not in parent:
                        parent[near] = end
                        todo.append(near)
            return end, parent

        a, _ = farthest(min(points))
        b, parent = farthest(a)
        route = []
        p = b
        while p is not None:
            route.append([float(p[1] + offset[0]), float(p[0] + offset[1])])
            p = parent[p]
        if len(route) >= minimum:
            segments.append(route[::-1])
            all_points.extend(route)
    if not segments:
        raise ValueError("trace_unmeasured")
    return {"segments": segments, "points": all_points, "confidence": 0.8}


def spring(image, bbox, exclude=(), *, style="printed"):
    measured = trace(image, bbox, exclude, style=style)
    pts = np.array(measured["points"])
    vertical = (bbox[3] - bbox[1]) > (bbox[2] - bbox[0])
    axis = 1 if vertical else 0
    transverse = 1 - axis
    lo, hi = np.min(pts[:, axis]), np.max(pts[:, axis])
    span = max(1, hi - lo)
    start = pts[pts[:, axis] <= lo + max(3, span * 0.04)].mean(axis=0)
    end = pts[pts[:, axis] >= hi - max(3, span * 0.04)].mean(axis=0)
    samples = []
    for k in range(math.floor(lo), math.ceil(hi) + 1):
        selected = pts[np.abs(pts[:, axis] - k) < 0.6, transverse]
        samples.append(float(np.mean(selected)) if len(selected) else np.nan)
    samples = np.array(samples)
    valid = np.isfinite(samples)
    samples = np.interp(np.arange(len(samples)), np.flatnonzero(valid), samples[valid])
    if style == "handwritten":
        samples = cv2.GaussianBlur(samples.astype(np.float32)[None, :], (5, 1), 0.7)[0]
    peaks, _ = find_peaks(samples, prominence=max(2, float(np.ptp(samples)) * 0.35), distance=3)
    return {
        **measured,
        "endpoints": [start.tolist(), end.tolist()],
        "coils": max(1, len(peaks)),
        "vertical": vertical,
    }


def trajectory_arc(image, bbox, origin=None, exclude=()):
    from .flight_path import measure

    return measure(image, bbox, origin, exclude)


def pendulum(pivot, bob):
    dx, dy = np.array(bob) - np.array(pivot)
    return {"length_px": math.hypot(dx, dy), "angle_deg": math.degrees(math.atan2(dx, dy))}


def measure_style(image):
    mask = foreground(image)
    border = np.concatenate([image[0], image[-1], image[:, 0], image[:, -1]])
    paper = np.median(border, axis=0)
    pixels = image[mask > 0]
    ink = np.median(pixels, axis=0) if len(pixels) else np.array([32, 32, 32])
    distance = cv2.distanceTransform(mask, cv2.DIST_L2, 3)
    radii = distance[(distance > 0) & (distance < 8)]

    def colour(v):
        return "#" + "".join(f"{int(n):02x}" for n in v[::-1])

    return {
        "paper_color": colour(paper),
        "ink_color": colour(ink),
        "stroke_px": max(1.0, float(np.median(radii)) * 2 if len(radii) else 2.0),
    }
