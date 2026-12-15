# SPDX-License-Identifier: AGPL-3.0-only
"""Geometric relationship candidates, independent of scene assembly and solvers."""

import numpy as np
import cv2
import math


def pulley_runs(image, scene, detections):
    """Join separately boxed straight rope runs at their tangencies on one wheel."""
    from . import geometry

    if len(scene["pulleys"]) != 1 or len(scene["bodies"]) != 2:
        return None
    slope = next((s for s in scene["surfaces"] if s["type"] == "incline"), None)
    if not slope or any(d.type == "spring" for d in detections):
        return None
    p = scene["pulleys"][0]
    center, r = np.array(p["center"]), p["radius_px"]
    ropes = [d for d in detections if d.type == "rope"]
    if len(ropes) != 2:
        return None
    # A short mounting bracket can share the axle. Preserve any separate rod
    # as an independent constraint rather than replacing it with this route.
    for rod in (d for d in detections if d.type == "rod"):
        lo, hi = np.reshape(rod.bbox, (2, 2))
        if (
            np.linalg.norm(np.clip(center, lo, hi) - center) > 0.4 * r
            or np.linalg.norm(hi - lo) > 3 * r
        ):
            return None
    runs = {}
    for d in ropes:
        try:
            fit = geometry.fit_line(image, d.bbox, [b["bbox"] for b in scene["bodies"]])
        except ValueError:
            continue
        a, b = np.asarray(fit["points"])
        u = (b - a) / max(1, math.dist(a, b))
        tangent = a + u * ((center - a) @ u)
        gap = math.dist(tangent, center)
        if abs(gap - r) > max(8, 0.35 * r):
            continue
        outer = max([a, b], key=lambda v: math.dist(v, center))
        body = min(scene["bodies"], key=lambda obj: math.dist(outer, obj["anchor"]))
        anchor = np.array(body["anchor"])
        size = np.subtract(body["bbox"][2:], body["bbox"][:2])
        if math.dist(outer, anchor) > 0.90 * max(size):
            continue
        poly = np.asarray(body["mask"], np.float32)
        u *= 1 if (anchor - tangent) @ u > 0 else -1
        contact = None
        for length in np.arange(
            max(0.0, (anchor - tangent) @ u - max(size)), (anchor - tangent) @ u + max(size), 1.5
        ):
            pt = tangent + u * length
            if cv2.pointPolygonTest(poly, tuple(pt), True) >= -2:
                contact = pt.tolist()
                break
        if contact:
            runs[body["id"]] = (abs(u[1]), contact, tangent)
    if len(runs) != 2:
        return None
    supported, hanging = sorted(runs, key=lambda ref: runs[ref][0])
    slant, start, first = runs[supported]
    vertical, end, last = runs[hanging]
    if vertical < 0.94 or not 0.12 < slant < 0.94:
        return None
    angles = [math.atan2(*(pt - center)[::-1]) for pt in (first, last)]
    turn = (angles[1] - angles[0] + math.pi) % (2 * math.pi) - math.pi
    arc = [
        list(center + r * np.array([math.cos(t), math.sin(t)]))
        for t in np.linspace(angles[0], angles[0] + turn, 41)
    ]
    return dict(
        id="routed_rope",
        type="rope",
        a=dict(ref=supported, point=start),
        b=dict(ref=hanging, point=end),
        polyline=[start, *arc, end],
        length_m=None,
        k=None,
        rest_length_m=None,
        coils=None,
        damping=None,
    )


def body_endpoints(points, bodies, reach=16.0):
    """Find observed trace points reaching each body's measured boundary.

    No endpoint is moved to a body solely because it is the nearest object.
    The returned gap remains available as evidence for ambiguous candidates.
    """
    ps = np.asarray(points, dtype=float)
    candidates = []
    for body in bodies:
        polygon = body["mask"]
        best = np.full(len(ps), np.inf)
        for a, b in zip(polygon, [*polygon[1:], polygon[0]]):
            a, b = np.asarray(a), np.asarray(b)
            d = b - a
            t = np.clip(((ps - a) @ d) / max(1e-9, d @ d), 0.0, 1.0)
            best = np.minimum(best, np.linalg.norm(ps - a - t[:, None] * d, axis=1))
        index = int(np.argmin(best))
        if best[index] <= reach:
            candidates.append(dict(body=body, point=ps[index].tolist(), gap=float(best[index])))
    return sorted(candidates, key=lambda r: (r["gap"], r["body"]["id"]))
