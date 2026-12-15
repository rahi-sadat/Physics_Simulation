# SPDX-License-Identifier: AGPL-3.0-only
"""Ray vectorizer: turn the printed line work of an optics figure into segments.

Solid lines come from a probabilistic Hough transform on the ink mask, merged
so that one thick stroke gives one segment. Dashed lines are recovered by
grouping short, elongated ink blobs that are collinear and evenly spaced.
Text boxes are masked out first. The result is used to

  * erase exactly the printed construction (rays, normals, extensions) in the
    augmented view, and
  * recover the incident and emergent rays of a prism (and fit its refractive
    index when the figure does not print one).
"""
from __future__ import annotations

import math

import cv2
import numpy as np


def _paper(gray):
    """The paper's brightness: the dominant grey level of the figure. Not its border,
    which in a photo or a screenshot crop is often the table or a dark frame."""
    hist = np.bincount(gray.ravel(), minlength=256).astype(float)
    smooth = np.convolve(hist, np.ones(9), mode="same")
    smooth[:60] = 0
    return float(np.argmax(smooth)) if smooth.any() else 255.0


def _ink(image, texts):
    gray = cv2.cvtColor(image, cv2.COLOR_BGR2GRAY)
    h, w = gray.shape
    paper = _paper(gray)
    ink = (np.abs(gray.astype(np.int16) - paper) > 60).astype(np.uint8)
    for x0, y0, x1, y1 in texts:
        ink[max(0, int(y0) - 2):min(h, int(y1) + 3), max(0, int(x0) - 2):min(w, int(x1) + 3)] = 0
    return ink


def _width(ink, a, b):
    """Median stroke thickness measured perpendicular to the segment."""
    d = np.array(b, float) - np.array(a, float)
    length = np.linalg.norm(d)
    if length < 1:
        return 1.0
    n = np.array([-d[1], d[0]]) / length
    runs = []
    h, w = ink.shape
    for t in np.linspace(.15, .85, 9):
        p = np.array(a, float) + d * t
        run = 0
        for s in np.arange(-6, 6.5, .5):
            x, y = int(round(p[0] + n[0] * s)), int(round(p[1] + n[1] * s))
            if 0 <= x < w and 0 <= y < h and ink[y, x]:
                run += .5
        if 0 < run < 6:
            runs.append(run)
    return float(np.median(runs)) if runs else 1.0


def _merge(lines, angle_tol=2.5, dist_tol=3.0, gap=6.0):
    """Merge near-duplicate Hough segments (the two edges of a thick stroke, overlaps)."""
    segs = [np.array(l, float) for l in lines]
    merged = True
    while merged:
        merged = False
        out = []
        used = [False] * len(segs)
        for i, s in enumerate(segs):
            if used[i]:
                continue
            a, b = s[:2], s[2:]
            d = (b - a) / max(1e-9, np.linalg.norm(b - a))
            group = [a, b]
            for j in range(i + 1, len(segs)):
                if used[j]:
                    continue
                c, e = segs[j][:2], segs[j][2:]
                d2 = (e - c) / max(1e-9, np.linalg.norm(e - c))
                if abs(np.degrees(np.arcsin(np.clip(abs(d[0] * d2[1] - d[1] * d2[0]), 0, 1)))) > angle_tol:
                    continue
                n = np.array([-d[1], d[0]])
                if max(abs(np.dot(c - a, n)), abs(np.dot(e - a, n))) > dist_tol:
                    continue
                t = sorted([0, np.dot(b - a, d)])
                u = sorted([np.dot(c - a, d), np.dot(e - a, d)])
                if u[0] > t[1] + gap or u[1] < t[0] - gap:  # must overlap or nearly touch
                    continue
                group += [c, e]
                used[j] = True
                merged = True
            pts = np.array(group)
            proj = (pts - a) @ d
            out.append(np.concatenate([a + d * proj.min(), a + d * proj.max()]))
            used[i] = True
        segs = out
    return segs


def _dashes(ink, solid, diag):
    """Group short collinear blobs into dashed segments.

    Printed dashes range from thin streaks to chunky bars (a dashed image arrow), so
    a dash only needs to be modestly elongated. Dashes are chained along the line
    through their centres, refitted as each dash joins: one short blob's own axis
    is too noisy to steer the chain.
    """
    rest = ink.copy()
    for s in solid:
        cv2.line(rest, tuple(int(v) for v in s[:2]), tuple(int(v) for v in s[2:]), 0, 5)
    count, labels, stats, _ = cv2.connectedComponentsWithStats(rest, connectivity=8)
    blobs = []
    for k in range(1, count):
        x, y, bw, bh, area = stats[k]
        if area < 4 or max(bw, bh) > diag * .07:
            continue
        ys, xs = np.nonzero(labels[y:y + bh, x:x + bw] == k)
        pts = np.column_stack([xs + x, ys + y]).astype(float)
        c = pts.mean(axis=0)
        u, sv, vt = np.linalg.svd(pts - c, full_matrices=False)
        d = vt[0]
        proj = (pts - c) @ d
        length = proj.max() - proj.min() + 1
        thick = np.ptp((pts - c) @ np.array([-d[1], d[0]])) + 1
        if length < 3 or length / thick < 1.4:
            continue
        blobs.append((c, d, length, thick))
    groups, used = [], [False] * len(blobs)
    order = sorted(range(len(blobs)), key=lambda i: -blobs[i][2])
    for i in order:
        if used[i]:
            continue
        c, d, length, thick = blobs[i]
        members = [i]
        used[i] = True
        direction, origin = d.copy(), c.copy()
        grew = True
        while grew:
            grew = False
            for j, (c2, d2, l2, t2) in enumerate(blobs):
                if used[j]:
                    continue
                # a dash lies along the chain (its own axis roughly agrees)...
                if abs(direction[0] * d2[1] - direction[1] * d2[0]) > .3:
                    continue
                n = np.array([-direction[1], direction[0]])
                tol = max(2.5, .6 * max(thick, t2))
                if abs(np.dot(c2 - origin, n)) > tol:
                    continue
                # ...and close to a dash already in it (a regular dash pattern)
                along = [np.dot(blobs[m][0] - origin, direction) for m in members]
                t = np.dot(c2 - origin, direction)
                if min(abs(t - a) for a in along) > max(l2, length) * 3.5 + 6:
                    continue
                members.append(j)
                used[j] = True
                grew = True
                centres = np.array([blobs[m][0] for m in members])
                origin = centres.mean(axis=0)
                if len(members) >= 2:
                    _, _, v = np.linalg.svd(centres - origin, full_matrices=False)
                    fitted = v[0] if v[0] @ direction >= 0 else -v[0]
                    if np.ptp((centres - origin) @ fitted) > length:
                        direction = fitted
        if len(members) >= 3:
            pts = np.array([blobs[m][0] for m in members])
            proj = (pts - origin) @ direction
            half = max(blobs[m][2] for m in members) / 2
            groups.append(np.concatenate([origin + direction * (proj.min() - half),
                                          origin + direction * (proj.max() + half)]))
        else:
            for m in members[1:]:
                used[m] = False  # free them for a better chain
    return groups


def vectorize(image, texts=()):
    """Return [{"a": {x, y}, "b": {x, y}, "width": px, "dashed": bool}] for the figure's line work."""
    h, w = image.shape[:2]
    diag = math.hypot(w, h)
    ink = _ink(image, texts)
    found = cv2.HoughLinesP(ink * 255, 1, np.pi / 720, threshold=max(15, int(diag * .02)),
                            minLineLength=diag * .035, maxLineGap=2)
    # one segment per stroke: join the two edges of a thick line and pieces split by an arrowhead
    solid = _merge(found.reshape(-1, 4), dist_tol=5.0, gap=max(12.0, diag * .022)) if found is not None else []
    dashed = _merge(_dashes(ink, solid, diag), angle_tol=4, dist_tol=4)
    out = []
    for s, is_dashed in [(s, False) for s in solid] + [(s, True) for s in dashed]:
        a, b = s[:2], s[2:]
        if np.linalg.norm(b - a) < diag * .03:
            continue
        out.append({"a": {"x": float(a[0]), "y": float(a[1])}, "b": {"x": float(b[0]), "y": float(b[1])},
                    "width": _width(ink, a, b), "dashed": is_dashed})
    return out


# --------------------------------------------------------------------------- prism rays

def _refract(d, n, n1, n2):
    cos_i = -float(np.dot(d, n))
    eta = n1 / n2
    k = 1 - eta * eta * (1 - cos_i * cos_i)
    if k < 0:
        return None
    t = eta * d + (eta * cos_i - math.sqrt(k)) * n
    return t / np.linalg.norm(t)


def _trace_prism(vertices, origin, direction, n_glass, n_out=1.0):
    """Return (entry face, exit face, exit point, emergent direction) or None."""
    poly = np.array(vertices, float)
    centroid = poly.mean(axis=0)
    p, d, inside = np.array(origin, float), np.array(direction, float), False
    faces = []
    for _ in range(4):
        best = None
        for i in range(3):
            a, b = poly[i], poly[(i + 1) % 3]
            e = b - a
            den = d[0] * e[1] - d[1] * e[0]
            if abs(den) < 1e-12:
                continue
            w = a - p
            t = (w[0] * e[1] - w[1] * e[0]) / den
            s = (w[0] * d[1] - w[1] * d[0]) / den
            if t > 1e-6 and -1e-9 <= s <= 1 + 1e-9 and (best is None or t < best[0]):
                best = (t, i, e)
        if best is None:
            return None
        t, i, e = best
        p = p + d * t
        n = np.array([-e[1], e[0]]) / np.linalg.norm(e)
        if np.dot(n, p - centroid) < 0:
            n = -n  # outward
        n_face = n if np.dot(d, n) < 0 else -n
        out = _refract(d, n_face, n_out if not inside else n_glass, n_glass if not inside else n_out)
        faces.append(i)
        if out is None:
            d = d - 2 * np.dot(d, n_face) * n_face
            continue
        d, inside = out, not inside
        if not inside:
            return faces[0], i, p, d
    return None


def fit_prism(vertices, segments, known_n=None, ink=None):
    """Find the printed incident and emergent rays of a prism.

    Candidates are line segments with one end on a prism face and the other end
    outside. Each (incident, emergent) pair on different faces is traced with
    Snell's law for n in [1.2, 2.0] (or the printed n); the pair and n whose
    emergent direction matches the printed emergent ray best win.
    Returns {"rayOrigin", "rayTarget", "n", "residual_deg", "fitted_n"} or None.
    """
    poly = np.array([(v["x"], v["y"]) for v in vertices], float)
    if len(poly) != 3:
        return None
    contour = poly.astype(np.float32).reshape(-1, 1, 2)
    size = float(np.ptp(poly, axis=0).max())
    candidates = []
    tol = max(6.0, size * .04)
    for s in segments:
        a = np.array([s["a"]["x"], s["a"]["y"]]); b = np.array([s["b"]["x"], s["b"]["y"]])
        seg_len = float(np.linalg.norm(b - a))
        if seg_len < 1:
            continue
        for far, other in ((a, b), (b, a)):
            if cv2.pointPolygonTest(contour, (float(far[0]), float(far[1])), True) > -size * .05:
                continue  # this end must lie clearly outside the prism
            d = (other - far) / seg_len
            for face in range(3):
                # where does this printed line cross the face? (it may stop short or run on inside)
                c = _intersect(far, other, poly[face], poly[(face + 1) % 3])
                if c is None:
                    continue
                along = float(np.dot(c - far, d))
                e = poly[(face + 1) % 3] - poly[face]
                on_edge = float(np.dot(c - poly[face], e) / np.dot(e, e))
                if not (.03 <= on_edge <= .97) or not (size * .05 < along <= seg_len + tol):
                    continue
                # the crossing must be the first face met when coming from outside
                mid = far + d * along * .5
                if cv2.pointPolygonTest(contour, (float(mid[0]), float(mid[1])), False) > 0:
                    continue
                # a printed normal: perpendicular to the face and drawn on through it
                normal_like = abs(float(np.dot(d, e / np.linalg.norm(e)))) < math.sin(math.radians(6))
                if normal_like and seg_len - along > size * .05:
                    continue
                candidates.append({"near": c, "far": far, "face": face, "len": along, "normal": normal_like})
    # printed normals look like rays at normal incidence; keep them only when a face has nothing else
    candidates = [c for c in candidates
                  if not c["normal"] or not any(o["face"] == c["face"] and not o["normal"] for o in candidates)]
    best = None
    # arrowheads printed on a candidate: +1 light travels towards the prism, -1 away, 0 none
    if ink is not None:
        from .interface import arrow_direction
        for c in candidates:
            direction = arrow_direction(ink, c["far"], c["near"])
            c["arrow"] = direction
    has_arrows = any(c.get("arrow") for c in candidates)
    ns = [known_n] if known_n else np.arange(1.2, 2.0001, .005)
    for inc in candidates:
        d = (inc["near"] - inc["far"]) / np.linalg.norm(inc["near"] - inc["far"])
        for out in candidates:
            if out is inc or out["face"] == inc["face"]:
                continue
            want = (out["far"] - out["near"]) / np.linalg.norm(out["far"] - out["near"])
            for n in ns:
                if known_n is None and not 1.21 <= n <= 1.99:
                    continue  # a fit pinned to the search limit means the pairing is wrong
                traced = _trace_prism(poly, inc["far"], d, float(n))
                if not traced or traced[0] != inc["face"] or traced[1] != out["face"]:
                    continue
                err = math.degrees(math.acos(np.clip(np.dot(traced[3], want), -1, 1)))
                # also require the traced exit point to land near the printed emergent ray
                miss = _point_line(traced[2], out["near"], out["far"]) / size
                # light paths are reversible; prefer the textbook left-to-right reading
                backwards = 1.0 if inc["far"][0] > inc["near"][0] else 0.0
                score = err + 40 * miss - .002 * (inc["len"] + out["len"]) + 4 * backwards
                if has_arrows:
                    # the incident ray's arrow points into the prism, the emergent ray's points away
                    score += 6 * (inc.get("arrow", 0) != 1) + 3 * (out.get("arrow", 0) == 1)
                # only fits that reproduce the printed emergent ray within 6 degrees qualify
                if err <= 6 and (best is None or score < best[0]):
                    best = (score, err, inc, out, float(n))
    if not best:
        return None
    _, err, inc, _, n = best
    return {"rayOrigin": {"x": float(inc["far"][0]), "y": float(inc["far"][1])},
            "rayTarget": {"x": float(inc["near"][0]), "y": float(inc["near"][1])},
            "n": n, "residual_deg": err, "fitted_n": known_n is None}


def _point_line(p, a, b):
    d = b - a
    length = np.linalg.norm(d)
    if length < 1e-9:
        return float(np.linalg.norm(p - a))
    return float(abs(d[0] * (p - a)[1] - d[1] * (p - a)[0]) / length)


def prism_from_segments(bbox, segments):
    """Recover the prism triangle as the largest triangle whose three sides are
    supported by printed line segments inside the detector's prism box."""
    x0, y0, x1, y1 = bbox
    pad = .12 * max(x1 - x0, y1 - y0)
    box = (x0 - pad, y0 - pad, x1 + pad, y1 + pad)
    inside = lambda p: box[0] <= p[0] <= box[2] and box[1] <= p[1] <= box[3]
    size = max(x1 - x0, y1 - y0)
    # group collinear pieces: a prism side is often printed broken (labels, scan gaps)
    pieces = []
    for s in segments:
        a = np.array([s["a"]["x"], s["a"]["y"]]); b = np.array([s["b"]["x"], s["b"]["y"]])
        if not s["dashed"] and np.linalg.norm(b - a) >= size * .06 and inside(a) and inside(b):
            pieces.append((a, b))
    groups = []
    for a, b in pieces:
        d = (b - a) / np.linalg.norm(b - a)
        for g in groups:
            ga, gb = g[0]
            gd = (gb - ga) / np.linalg.norm(gb - ga)
            n = np.array([-gd[1], gd[0]])
            if abs(d[0] * gd[1] - d[1] * gd[0]) < .045 and max(abs(np.dot(a - ga, n)), abs(np.dot(b - ga, n))) < 4:
                g.append((a, b))
                break
        else:
            groups.append([(a, b)])
    lines = []
    for g in groups:
        ga, gb = max(g, key=lambda p: np.linalg.norm(p[1] - p[0]))
        gd = (gb - ga) / np.linalg.norm(gb - ga)
        ts = [np.dot(p - ga, gd) for seg in g for p in seg]
        rep_line = (ga + gd * min(ts), ga + gd * max(ts))
        if np.linalg.norm(rep_line[1] - rep_line[0]) >= size * .25:
            lines.append((rep_line, g))
    best = None
    for i in range(len(lines)):
        for j in range(i + 1, len(lines)):
            for k in range(j + 1, len(lines)):
                trio = [lines[i][0], lines[j][0], lines[k][0]]
                members = [lines[i][1], lines[j][1], lines[k][1]]
                corners = []
                for p, q in ((0, 1), (1, 2), (2, 0)):
                    c = _intersect(*trio[p], *trio[q])
                    if c is None or not inside(c):
                        break
                    corners.append(c)
                if len(corners) != 3:
                    continue
                angles = [_angle(corners[m], corners[(m + 1) % 3], corners[(m + 2) % 3]) for m in range(3)]
                if min(angles) < 15:
                    continue
                # each side must be covered by its supporting segment
                sides = [(corners[2], corners[0]), (corners[0], corners[1]), (corners[1], corners[2])]
                cover = min(_coverage_union(group, side) for group, side in zip(members, sides))
                if cover < .55:
                    continue
                u, v = corners[1] - corners[0], corners[2] - corners[0]
                area = abs(u[0] * v[1] - u[1] * v[0]) / 2
                score = area * cover
                if best is None or score > best[0]:
                    best = (score, corners)
    if not best:
        return None
    return [{"x": float(c[0]), "y": float(c[1])} for c in best[1]]


def _intersect(a, b, c, d):
    r, s = b - a, d - c
    den = r[0] * s[1] - r[1] * s[0]
    if abs(den) < 1e-9 * np.linalg.norm(r) * np.linalg.norm(s) + 1e-12:
        return None
    t = ((c - a)[0] * s[1] - (c - a)[1] * s[0]) / den
    return a + r * t


def _angle(p, q, r):
    u, v = q - p, r - p
    return math.degrees(math.acos(np.clip(np.dot(u, v) / (np.linalg.norm(u) * np.linalg.norm(v)), -1, 1)))


def _coverage_union(group, side):
    """Fraction of a triangle side covered by the union of its collinear pieces."""
    a, b = side
    length = np.linalg.norm(b - a)
    if length < 1:
        return 0.0
    d = (b - a) / length
    spans = sorted(tuple(sorted((np.dot(p - a, d), np.dot(q - a, d)))) for p, q in group)
    covered, end = 0.0, 0.0
    for lo, hi in spans:
        lo, hi = max(lo, end, 0.0), min(hi, length)
        if hi > lo:
            covered += hi - lo
            end = hi
    return covered / length


def _coverage(seg, side):
    a, b = side
    d = b - a
    length = np.linalg.norm(d)
    if length < 1:
        return 0.0
    d = d / length
    t = sorted([np.dot(seg[0] - a, d), np.dot(seg[1] - a, d)])
    return max(0.0, min(length, t[1]) - max(0.0, t[0])) / length
