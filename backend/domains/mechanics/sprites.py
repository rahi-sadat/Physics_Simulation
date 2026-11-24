"""Conservative native body cut-outs and measured static-line repairs."""

import cv2
import numpy as np

from .geometry import foreground


def _rests_on_line(bbox, lines, reach=10.0):
    """True when a measured line runs along the box within reach of its edge."""
    x0, y0, x1, y1 = bbox
    for a, b in lines:
        a, b = np.asarray(a, float), np.asarray(b, float)
        for t in np.linspace(0, 1, 25):
            px, py = a + (b - a) * t
            dx = max(x0 - px, 0, px - x1)
            dy = max(y0 - py, 0, py - y1)
            if dx <= 1 and (min(abs(py - y0), abs(py - y1)) <= reach or dy <= reach):
                return True
    return False


def _rejoin_cut_pieces(main, contours, box_area, crop=None, reach=14):
    """A support line drawn through a body (a block sunk into its slope) splits it.

    Erasing the line leaves the body's strip on the far side cut off, and it would
    stay printed on the page when the body moves. Ink next to the outline that has
    the body's own colours (its fill or outline paint) is added back; printed force
    arrows and the support line have other colours and stay on the page. Bodies
    move as one piece and are convex, so the result is the convex hull.
    """
    if crop is None or crop.ndim != 3:
        return main
    h, w = crop.shape[:2]
    inside = np.zeros((h, w), np.uint8)
    cv2.drawContours(inside, [main], -1, 1, -1)
    fg = foreground(crop) > 0
    lab = cv2.cvtColor(crop, cv2.COLOR_BGR2LAB).reshape(-1, 3).astype(np.float32)
    own = lab[(inside.ravel() > 0) & fg.ravel()]
    if len(own) < 30:
        return main
    k = 2 if len(own) >= 60 else 1
    _, _, centres = cv2.kmeans(
        own, k, None, (cv2.TERM_CRITERIA_EPS + cv2.TERM_CRITERIA_MAX_ITER, 20, 1.0), 3,
        cv2.KMEANS_PP_CENTERS,
    )
    distance = cv2.distanceTransform(1 - inside, cv2.DIST_L2, 3)
    near = fg & (inside == 0) & (distance <= reach)
    if not near.any():
        return main
    idx = np.flatnonzero(near.ravel())
    delta = np.min(np.linalg.norm(lab[idx, None, :] - centres[None, :, :], axis=2), axis=1)
    keep = idx[delta < 22]
    if len(keep) < 12:
        return main
    ys, xs = np.divmod(keep, w)
    points = np.vstack([main.reshape(-1, 2), np.column_stack([xs, ys])]).astype(np.int32)
    hull = cv2.convexHull(points)
    area = cv2.contourArea(main)
    return hull if cv2.contourArea(hull) <= 1.35 * area + 0.02 * box_area else main


def body_mask(image, bbox, static_lines=(), *, style="printed"):
    h, w = image.shape[:2]
    x, y, z, v = map(int, bbox)
    x, y, z, v = max(0, x - 3), max(0, y - 3), min(w, z + 4), min(h, v + 4)
    mask = foreground(image[y:v, x:z])
    for a, b in static_lines:
        cv2.line(
            mask,
            tuple(np.rint(np.array(a) - [x, y]).astype(int)),
            tuple(np.rint(np.array(b) - [x, y]).astype(int)),
            0,
            3,
        )
    gap = min(7, max(3, int(min(z - x, v - y) * 0.1) | 1)) if style == "handwritten" else 3
    mask = cv2.morphologyEx(mask, cv2.MORPH_CLOSE, np.ones((gap, gap), np.uint8))
    contours, _ = cv2.findContours(mask, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
    candidates = [c for c in contours if cv2.contourArea(c) > 0.12 * (z - x) * (v - y)]
    if not candidates and _rests_on_line(bbox, static_lines):
        # The body's open side lies on a support line (erased above, or just
        # outside a tight detector box). The hull of the body's own remaining
        # ink restores that side. A drawn gap with no support line stays open.
        ys, xs = np.nonzero(mask)
        if len(xs) >= 12:
            hull = cv2.convexHull(np.column_stack([xs, ys]).astype(np.int32))
            if cv2.contourArea(hull) > 0.35 * (z - x) * (v - y):
                polygon = cv2.approxPolyDP(hull, 0.6, True).reshape(-1, 2).astype(float) + [x, y]
                if len(polygon) >= 3:
                    return {"polygon": polygon.tolist(), "confidence": 0.6, "warning": None}
    if not candidates:
        return {
            "polygon": [
                [float(bbox[0]), float(bbox[1])],
                [float(bbox[2]), float(bbox[1])],
                [float(bbox[2]), float(bbox[3])],
                [float(bbox[0]), float(bbox[3])],
            ],
            "confidence": 0.0,
            "warning": "mask_unmeasured",
        }
    contour = max(candidates, key=cv2.contourArea)
    contour = _rejoin_cut_pieces(contour, contours, (z - x) * (v - y), image[y:v, x:z])
    polygon = cv2.approxPolyDP(contour, 0.6, True).reshape(-1, 2).astype(float) + [x, y]
    if len(polygon) < 3:
        raise ValueError("mask_unmeasured")
    return {
        "polygon": polygon.tolist(),
        "confidence": 0.75 if style == "handwritten" else 0.85,
        "warning": None,
    }


def repairs(bodies, surfaces):
    result = []
    for surface in surfaces:
        segments = []
        for body in bodies:
            x, y, z, v = body["bbox"]
            rect = (int(x), int(y), max(1, int(z - x) + 1), max(1, int(v - y) + 1))
            for a, b in zip(surface["polyline"], surface["polyline"][1:]):
                hit, p, q = cv2.clipLine(rect, tuple(map(round, a)), tuple(map(round, b)))
                if hit and p != q:
                    segments.append([[float(n) for n in p], [float(n) for n in q]])
        if segments:
            result.append({"surface_or_line_id": surface["id"], "segments": segments})
    return result
