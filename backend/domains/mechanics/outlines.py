# SPDX-License-Identifier: AGPL-3.0-only
"""Refine detector proposals against complete body outlines in a padded neighbourhood."""

import math

import cv2
import numpy as np


def _coloured_block(crop, center, size):
    """Use the material colour as a foreground seed when it separates a block from its surroundings."""
    hue, saturation, _ = cv2.split(cv2.cvtColor(crop, cv2.COLOR_BGR2HSV))
    y, x = np.indices(hue.shape)
    distance = np.maximum(abs(x - center[0]) / size[0], abs(y - center[1]) / size[1])
    core = distance < 0.22
    coloured = saturation > 48
    active = core & coloured
    if active.sum() < 0.55 * core.sum():
        return None
    counts = np.bincount(hue[active], minlength=180)
    dominant = np.argmax(sum(np.roll(counts, j) for j in range(-5, 6)))
    material = coloured & (abs((hue.astype(int) - dominant + 90) % 180 - 90) < 14)
    surround = distance > 0.59
    if material[core].mean() < 0.56 or not surround.any() or material[surround].mean() > 0.20:
        return None
    width = max(3, round(0.035 * min(size))) | 1
    kernel = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (width, width))
    solid = cv2.morphologyEx(material.astype(np.uint8), cv2.MORPH_CLOSE, kernel)
    solid = cv2.morphologyEx(solid, cv2.MORPH_OPEN, kernel)
    contours, _ = cv2.findContours(solid, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
    inside = [c for c in contours if cv2.pointPolygonTest(c, tuple(center), False) >= 0]
    if not inside:
        return None
    contour = max(inside, key=cv2.contourArea)
    hull = cv2.convexHull(contour)
    if cv2.contourArea(contour) < max(0.28 * np.prod(size), 0.86 * cv2.contourArea(hull)):
        return None
    seed = np.zeros_like(solid)
    cv2.drawContours(seed, [hull], 0, 1, -1)
    # Recover the dark outline immediately around the coloured fill. Restrict the
    # transition band so neighbouring arrows and the ramp cannot join the sprite.
    band = cv2.dilate(seed, kernel, iterations=2)
    if band.all():
        return None
    trimap = np.where(band, cv2.GC_PR_BGD, cv2.GC_BGD).astype(np.uint8)
    trimap[seed > 0] = cv2.GC_PR_FGD
    trimap[cv2.erode(seed, kernel) > 0] = cv2.GC_FGD
    if not np.any(trimap == cv2.GC_FGD):
        return None
    cv2.grabCut(crop, trimap, None, np.zeros((1, 65)), np.zeros((1, 65)), 2, cv2.GC_INIT_WITH_MASK)
    silhouettes, _ = cv2.findContours(trimap % 2, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
    final = cv2.convexHull(max(silhouettes, key=cv2.contourArea))
    return cv2.approxPolyDP(final, max(0.8, 0.006 * min(size)), True).reshape(-1, 2)


def outline(image, bbox, kind, slope=None):
    x, y, r, b = bbox
    bw, bh = r - x, b - y
    if min(bw, bh) < 8:
        return None
    pad = 0.32 * max(bw, bh)
    left, top = np.maximum(0, np.floor([x - pad, y - pad])).astype(int)
    right, bottom = np.minimum(image.shape[1::-1], np.ceil([r + pad, b + pad])).astype(int)
    gray = cv2.cvtColor(image[top:bottom, left:right], cv2.COLOR_BGR2GRAY)
    k = min(1.0, 300 / max(gray.shape))
    gray = cv2.resize(gray, None, fx=k, fy=k, interpolation=cv2.INTER_AREA)
    gray = cv2.GaussianBlur(gray, (3, 3), 0.65)
    edges = cv2.Canny(gray, 22, 65)
    gx = cv2.Sobel(gray, cv2.CV_32F, 1, 0, ksize=3)
    gy = cv2.Sobel(gray, cv2.CV_32F, 0, 1, ksize=3)
    dt = cv2.distanceTransform((edges == 0).astype(np.uint8), cv2.DIST_L2, 3)
    center = np.array([(x + r) * 0.5 - left, (y + b) * 0.5 - top]) * k
    size = np.array([bw, bh]) * k
    best = None

    def consider(poly, samples):
        nonlocal best
        lo, hi = poly.min(axis=0), poly.max(axis=0)
        ratios = (hi - lo) / size
        shift = np.linalg.norm(((lo + hi) * 0.5 - center) / size)
        if shift > 0.32 or min(ratios) < 0.56 or max(ratios) > 1.5:
            return
        pts = np.rint(samples).astype(int)
        if (pts < 0).any() or (pts[:, 0] >= dt.shape[1]).any() or (pts[:, 1] >= dt.shape[0]).any():
            return
        hits = dt[pts[:, 1], pts[:, 0]] < max(1.6, min(size) * 0.021)
        if np.mean(hits) < 0.75 or min(np.mean(g) for g in np.array_split(hits, 4)) < 0.45:
            return
        tangent = np.roll(samples, -1, axis=0) - np.roll(samples, 1, axis=0)
        normal = (
            np.column_stack([-tangent[:, 1], tangent[:, 0]])
            / np.maximum(1e-6, np.linalg.norm(tangent, axis=1))[:, None]
        )
        strength = np.zeros(len(samples))
        for offset in (-2, -1, 0, 1, 2):
            px, py = np.rint(samples + offset * normal).astype(int).T
            px, py = np.clip(px, 0, gray.shape[1] - 1), np.clip(py, 0, gray.shape[0] - 1)
            strength = np.maximum(
                strength, abs(gx[py, px] * normal[:, 0] + gy[py, px] * normal[:, 1])
            )
        score = (
            np.mean(hits)
            + 0.42 * np.mean(np.minimum(strength / 350, 1))
            - 0.3 * shift
            - 0.18 * abs(np.log(ratios)).sum()
        )
        if best is None or score > best[0]:
            best = score, poly

    contours, _ = cv2.findContours(
        cv2.morphologyEx(edges, cv2.MORPH_CLOSE, np.ones((3, 3), np.uint8)),
        cv2.RETR_LIST,
        cv2.CHAIN_APPROX_NONE,
    )
    if kind == "ball" or kind == "bob" and 0.78 < bw / bh < 1.28:
        # Hough votes are local to the proposal and tolerate an occluded rim
        # (a thin launch arrow, platform top or tangent hatch).
        rr = 0.5 * min(size)
        circles = cv2.HoughCircles(
            gray,
            cv2.HOUGH_GRADIENT,
            1,
            max(6, rr * 0.35),
            param1=65,
            param2=max(10, round(0.45 * rr)),
            minRadius=max(3, round(0.65 * rr)),
            maxRadius=round(1.52 * rr),
        )
        angles = np.linspace(0, 2 * math.pi, 72, endpoint=False)
        unit = np.column_stack([np.cos(angles), np.sin(angles)])
        for cx, cy, rad in circles[0] if circles is not None else ():
            poly = [cx, cy] + unit * rad
            consider(poly, poly)
    elif kind in {"block", "cart"}:
        native_crop = cv2.resize(
            image[top:bottom, left:right], gray.shape[::-1], interpolation=cv2.INTER_AREA
        )
        tinted = _coloured_block(native_crop, center, size)
        if tinted is not None:
            samples = np.vstack(
                [np.linspace(a, b, 15) for a, b in zip(tinted, np.roll(tinted, -1, axis=0))]
            )
            consider(tinted, samples)
            if best is not None:
                poly = best[1] / k + [left, top]
                return [*poly.min(axis=0), *poly.max(axis=0)], poly.tolist()

        def rect(poly):
            samples = np.vstack(
                [np.linspace(p, q, 24) for p, q in zip(poly, np.roll(poly, -1, axis=0))]
            )
            consider(poly, samples)

        for contour in contours:
            if cv2.contourArea(contour) < 0.28 * np.prod(size):
                continue
            quad = cv2.approxPolyDP(contour, 0.025 * cv2.arcLength(contour, True), True).reshape(
                -1, 2
            )
            if len(quad) == 4 and cv2.isContourConvex(quad):
                rect(quad)
        if slope is not None:
            # Printed arrows may break the perimeter into four disjoint lines.
            # Search for pairs of parallel edges in the local frame of the ramp.
            tangent = np.subtract(slope[-1], slope[0]).astype(float)
            tangent /= max(1e-8, np.linalg.norm(tangent))
            axes = np.array([tangent, [-tangent[1], tangent[0]]])
            ys, xs = np.nonzero(edges)
            local = (np.column_stack([xs, ys]) - center) @ axes.T
            sides = []
            for col in local.T:
                vals = np.rint(col).astype(int)
                counts = np.bincount(vals - vals.min()) if vals.size else []
                peaks = np.argsort(counts)[::-1]
                for sign in (-1, 1):
                    found = []
                    for peak in peaks:
                        v = int(peak + vals.min())
                        if 0.1 * min(size) < sign * v < 0.78 * max(size) and all(
                            abs(v - i) > 3 for i in found
                        ):
                            found.append(v)
                            if len(found) == 4:
                                break
                    sides.append(found)
            from itertools import product

            for x0, x1, y0, y1 in product(*sides):
                rect(np.array([[x0, y0], [x1, y0], [x1, y1], [x0, y1]]) @ axes + center)
    if best is None:
        return None
    poly = best[1] / k + [left, top]
    return [*poly.min(axis=0), *poly.max(axis=0)], poly.tolist()
