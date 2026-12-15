# SPDX-License-Identifier: AGPL-3.0-only
"""Printed optical structure shared by page routing and optics reconstruction.

The detector has no plane-interface class. Geometry supplies that evidence, and
the symmetric silhouette of a filled lens can recover a missed detector box.
These checks use the drawing itself; a word such as 'image' is not an element.
"""

import re

import cv2
import numpy as np


LENSES = {"convex_lens", "concave_lens"}


def recover_lenses(image, detections):
    """Recover tall, symmetric lens silhouettes, excluding stems and rectangles."""
    h, w = image.shape[:2]
    scale = min(1.0, 1200 / max(h, w))
    sample = cv2.resize(image, None, fx=scale, fy=scale) if scale < 1 else image
    gray = cv2.cvtColor(sample, cv2.COLOR_BGR2GRAY)
    ink = np.uint8(gray < 240)
    found = [dict(d) for d in detections]
    # Filled bodies first: closing can bridge a nearby object and a lens when
    # the object is at the focus. Use it only as a second pass for hollow glass.
    masks = [
        ink,
        cv2.morphologyEx(
            ink, cv2.MORPH_CLOSE, np.ones((1, max(7, round(min(gray.shape) * 0.22)) | 1), np.uint8)
        ),
    ]
    for mask in masks:
        for kind, box in _lens_shapes(gray, mask):
            box = [float(v / scale) for v in box]
            overlapping = []
            for d in found:
                a = d["bbox"]
                shared = max(0, min(box[2], a[2]) - max(box[0], a[0])) * max(
                    0, min(box[3], a[3]) - max(box[1], a[1])
                )
                smaller = min((box[2] - box[0]) * (box[3] - box[1]), (a[2] - a[0]) * (a[3] - a[1]))
                if d["kind"] in LENSES | {"prism_body"} and shared > 0.60 * max(1, smaller):
                    overlapping.append(d)
            if any(d.get("source") == "symmetric printed lens silhouette" for d in overlapping):
                continue
            match = max(overlapping, key=lambda d: d["confidence"], default=None)
            for d in overlapping:
                found.remove(d)
            found.append(
                {
                    "id": match.get("id", f"lens{len(found)}") if match else f"lens{len(found)}",
                    "kind": kind,
                    "bbox": box,
                    "confidence": max(0.82, match["confidence"] if match else 0),
                    "source": "symmetric printed lens silhouette",
                }
            )
    return found


def _lens_shapes(gray, ink):
    # Remove the axis and oblique rays without cutting a filled glass body.
    opened = cv2.morphologyEx(
        ink, cv2.MORPH_OPEN, np.ones((max(5, round(gray.shape[0] * 0.045)), 1), np.uint8)
    )
    _, labels, stats, _ = cv2.connectedComponentsWithStats(opened)
    axis_ink = cv2.morphologyEx(
        np.uint8(gray < 180),
        cv2.MORPH_OPEN,
        np.ones((1, max(30, round(gray.shape[1] * 0.28))), np.uint8),
    )
    _, _, axes, _ = cv2.connectedComponentsWithStats(axis_ink)
    for index, (x, y, bw, bh, area) in enumerate(stats[1:], 1):
        if bh < max(35, gray.shape[0] * 0.16) or not 0.04 < bw / bh < 1.0:
            continue
        if area < 0.20 * bw * bh or min(x, y, gray.shape[1] - x - bw, gray.shape[0] - y - bh) < 2:
            continue
        widths, centers = [], []
        for position in (0.2, 0.5, 0.8):
            spans, mids = [], []
            for yy in range(y + round(bh * (position - 0.035)), y + round(bh * (position + 0.035))):
                xs = np.flatnonzero(labels[yy, x : x + bw] == index)
                if len(xs):
                    spans.append(xs[-1] - xs[0] + 1)
                    mids.append((xs[-1] + xs[0]) / 2)
            widths.append(float(np.median(spans)) if spans else 0)
            centers.append(float(np.median(mids)) if mids else 0)
        top, middle, bottom = widths
        if min(widths) < 3 or max(centers) - min(centers) > max(2, bw * 0.10):
            continue
        if abs(top - bottom) > bw * 0.20:
            continue
        cx = x + float(np.median(centers))
        near_axis = [a for a in axes[1:] if abs(a[1] + a[3] / 2 - y - bh / 2) < bh * 0.16]
        crosses = any(
            ax <= cx <= ax + aw and aw > 3 * max(widths) for ax, ay, aw, ah, _ in near_axis
        )
        # Many textbook lenses cover the principal axis with a tinted fill.
        # The matching runs on either side still establish one axis through it.
        flanks = any(
            0 <= cx - (left[0] + left[2]) <= max(widths) * 2
            and 0 <= right[0] - cx <= max(widths) * 2
            and abs(left[1] + left[3] / 2 - right[1] - right[3] / 2) <= 3
            and min(left[2], right[2]) > max(widths) * 1.2
            for left in near_axis
            for right in near_axis
        )
        if not (crosses or flanks):
            continue
        if middle > max(top, bottom) * 1.20:
            kind = "convex_lens"
        elif middle < min(top, bottom) * 0.82:
            kind = "concave_lens"
        else:
            continue
        profile = []
        for position in np.linspace(0.1, 0.9, 9):
            spans = []
            for yy in range(y + round(bh * (position - 0.025)), y + round(bh * (position + 0.025))):
                xs = np.flatnonzero(labels[yy, x : x + bw] == index)
                if len(xs):
                    spans.append(2 * min(cx - x - xs[0], x + xs[-1] - cx) + 1)
            profile.append(float(np.median(spans)) if spans else 0)
        # Lens curvature changes gradually over the aperture. Isolated bulges
        # where rays cross a hatched mirror must not turn its shaft into a lens.
        left, right = np.diff(profile[:5]), np.diff(profile[4:])
        if kind == "concave_lens":
            left, right = -left, -right
        if np.count_nonzero(left >= -2) + np.count_nonzero(right <= 2) < 7:
            continue
        if kind == "convex_lens" and max(profile[0], profile[-1]) > middle * 0.83:
            continue
        # Closing can attach a short stretch of an oblique ray. Symmetric rows
        # locate the glass centre and width without including that ray in its box.
        symmetric_widths = []
        for yy in range(y, y + bh):
            xs = np.flatnonzero(labels[yy, x : x + bw] == index)
            if len(xs) and abs(x + (xs[0] + xs[-1]) / 2 - cx) < 2:
                symmetric_widths.append(xs[-1] - xs[0] + 1)
        glass_width = (
            float(np.percentile(symmetric_widths, 98)) if symmetric_widths else max(widths)
        )
        if not 0.04 < glass_width / bh < 0.48:
            continue
        yield kind, (cx - glass_width / 2, y, cx + glass_width / 2, y + bh)


MIRRORS = {"concave_mirror", "convex_mirror", "plane_mirror"}


def recover_mirror(image, detections):
    """Recover a hatched mirror the detector missed: a long stroke across the
    principal axis with hatching along its back. Its bow gives the type.

    Only for an optics figure that already shows an object or image arrow and no
    optical body at all, so a hatched wall in another drawing is never a mirror.
    """
    from .optics_geometry import detect_optical_axis

    found = [dict(d) for d in detections]
    if any(d["kind"] in LENSES | MIRRORS | {"prism_body"} for d in found):
        return found
    if not any(d["kind"] in {"object_arrow", "image_arrow"} for d in found):
        return found
    h, w = image.shape[:2]
    scale = min(1.0, 1200 / max(h, w))
    sample = cv2.resize(image, None, fx=scale, fy=scale) if scale < 1 else image
    gray = cv2.cvtColor(sample, cv2.COLOR_BGR2GRAY)
    H, W = gray.shape
    axis = detect_optical_axis(gray, None)
    if not axis:
        return found
    slope = (axis.end["y"] - axis.start["y"]) / max(1, W - 1)
    ink = np.uint8(gray < 160)
    # Near-vertical strokes only: hatching, rays and the axis fall away; the slight
    # bow of a curved mirror survives a short vertical window.
    k = max(9, round(H * 0.03))
    stroke = cv2.morphologyEx(ink, cv2.MORPH_OPEN, np.ones((k, 1), np.uint8))
    stroke = cv2.morphologyEx(stroke, cv2.MORPH_CLOSE, np.ones((k, 1), np.uint8))
    count, labels, stats, _ = cv2.connectedComponentsWithStats(stroke)
    arrows = [[v * scale for v in d["bbox"]] for d in found if d["kind"] in {"object_arrow", "image_arrow"}]
    best = None
    for index in range(1, count):
        x, y, bw, bh, _ = stats[index]
        if bh < 0.35 * H or bw > 0.15 * bh:
            continue
        if min(x, y, W - x - bw, H - y - bh) < 2:
            continue  # a frame or page edge, not a mirror
        if any(a[0] - 3 <= x + bw / 2 <= a[2] + 3 for a in arrows):
            continue  # an arrow shaft
        ay = axis.start["y"] + slope * (x + bw / 2)
        if not (y + 0.25 * bh <= ay <= y + 0.75 * bh):
            continue  # the axis must cross it, with mirror on both sides
        rows, xs = [], []
        for yy in range(y, y + bh):
            cols = np.flatnonzero(labels[yy, x : x + bw] == index)
            if len(cols):
                rows.append(yy)
                xs.append(x + cols.mean())
        if len(rows) < 0.6 * bh:
            continue
        rows, xs = np.array(rows, float), np.array(xs, float)
        # Hatching: short marks touching most rows on one side of the surface.
        residual = ink & ~cv2.dilate(np.uint8(labels == index), np.ones((5, 5), np.uint8))
        band = max(6, round(0.06 * bh))
        sides = [0, 0]
        for yy, xx in zip(rows.astype(int), xs):
            c = int(round(xx))
            sides[0] += residual[yy, max(0, c - band) : max(0, c - 2)].any()
            sides[1] += residual[yy, c + 3 : c + band + 1].any()
        back = int(np.argmax(sides))
        if sides[back] < 0.45 * len(rows) or sides[back] < 2.5 * sides[1 - back]:
            continue
        a = np.polyfit(rows - ay, xs, 2)[0]
        sag = a * (bh / 2) ** 2
        if abs(sag) < max(1.5, 0.012 * bh):
            kind = "plane_mirror"
        else:
            front = -1 if back == 1 else 1
            # Ends bowed towards the reflecting side: the centre of curvature is
            # in front of the mirror, so it is concave.
            kind = "concave_mirror" if np.sign(sag) == front else "convex_mirror"
        if best is None or bh > best[0]:
            box = [xs.min() - 2, float(y), xs.max() + 2, float(y + bh)]
            best = (bh, kind, [float(v / scale) for v in box])
    if best:
        found.append(
            {
                "id": f"mirror{len(found)}",
                "kind": best[1],
                "bbox": best[2],
                "confidence": 0.7,
                "source": "hatched printed mirror on the principal axis",
            }
        )
    return found


def recover_optics(image, detections):
    """Recover lenses and the upright printed objects that sit on their axes."""
    from .optics_geometry import detect_optical_axis

    found = recover_lenses(image, detections)
    # A broad detector box clipped by the page edge can cover a candle, title
    # or watermark. It does not establish an additional optical element when
    # the actual complete glass silhouette has already been measured.
    if any(d.get("source") == "symmetric printed lens silhouette" for d in found):
        h, w = image.shape[:2]
        found = [
            d
            for d in found
            if not (
                d["kind"] in LENSES
                and not d.get("source")
                and min(d["bbox"][0], d["bbox"][1], w - d["bbox"][2], h - d["bbox"][3]) < 2
                and d["bbox"][3] - d["bbox"][1] > h * 0.4
            )
        ]
    bodies = [d for d in found if d["kind"] in LENSES]
    if not bodies:
        return found
    gray = cv2.cvtColor(image, cv2.COLOR_BGR2GRAY)
    opened = cv2.morphologyEx(
        np.uint8(gray < 240),
        cv2.MORPH_OPEN,
        np.ones((max(7, round(gray.shape[0] * 0.035)), 1), np.uint8),
    )
    _, _, stats, _ = cv2.connectedComponentsWithStats(opened)
    for lens in bodies:
        x0, y0, x1, y1 = lens["bbox"]
        cx, cy = (x0 + x1) / 2, (y0 + y1) / 2
        axis = detect_optical_axis(gray, [{"x": cx, "y": cy}])
        if not axis:
            continue
        slope = (axis.end["y"] - axis.start["y"]) / max(1, gray.shape[1] - 1)
        if len(bodies) == 1 and not any(d["kind"] == "image_arrow" for d in found):
            upright = [
                d
                for d in found
                if d["kind"] == "object_arrow"
                and d["bbox"][2] < x0
                and abs(d["bbox"][3] - axis.start["y"] - slope * (d["bbox"][0] + d["bbox"][2]) / 2)
                < max(8, (y1 - y0) * 0.025)
            ]
            upright.sort(key=lambda d: (d["bbox"][0] + d["bbox"][2]) / 2)
            if (
                len(upright) == 2
                and upright[0]["bbox"][2] + max(5, (y1 - y0) * 0.04) < upright[1]["bbox"][0]
            ):
                virtual = upright[1] if lens["kind"] == "concave_lens" else upright[0]
                virtual["kind"] = "image_arrow"
                virtual["role_source"] = "two upright arrows on the object side of a single lens"
        candidates = []
        for x, y, w, h, area in stats[1:]:
            ax = float(x + w / 2)
            ay = axis.start["y"] + slope * ax
            if (
                x0 - 3 <= ax <= x1 + 3
                or min(x, y, gray.shape[1] - x - w, gray.shape[0] - y - h) < 2
            ):
                continue
            if not max(15, gray.shape[0] * 0.055) <= h <= (y1 - y0) * 0.95 or w > max(
                12, gray.shape[1] * 0.065
            ):
                continue
            if min(abs(y - ay), abs(y + h - ay)) > max(4, gray.shape[0] * 0.018):
                continue
            if any(
                d["kind"] in {"object_arrow", "image_arrow"}
                and d["bbox"][0] - 4 <= ax <= d["bbox"][2] + 4
                and min(abs(y - d["bbox"][1]), abs(y + h - d["bbox"][3])) < max(8, h * 0.2)
                for d in found
            ):
                continue
            candidates.append((ax, y, w, h, ay))
        for side, role in ((-1, "object_arrow"), (1, "image_arrow")):
            # Recover conventional left-to-right drawings only when that role is
            # absent on this axis. Keep detector evidence for virtual images.
            if any(
                d["kind"] == role
                and min(
                    abs(axis.start["y"] + slope * ((d["bbox"][0] + d["bbox"][2]) / 2) - edge)
                    for edge in (d["bbox"][1], d["bbox"][3])
                )
                < max(8, (y1 - y0) * 0.1)
                for d in found
            ):
                continue
            eligible = [
                c
                for c in candidates
                if (c[0] - cx) * side > 0
                and (side < 0 and c[1] < c[4] - 8 or side > 0 and c[1] + c[3] > c[4] + 8)
            ]
            if not eligible:
                continue
            ax, y, w, h, ay = max(eligible, key=lambda c: c[3])
            found.append(
                {
                    "id": f"arrow{len(found)}",
                    "kind": role,
                    "confidence": 0.72,
                    "bbox": [float(ax - w / 2), float(y), float(ax + w / 2), float(y + h)],
                    "source": "printed upright object on the principal axis",
                }
            )
    return found


def interface_detection(image, text="", segments=None):
    """Require a boundary, a common ray crossing and media or a dashed normal."""
    from .interface import fit_interface
    from .rays import vectorize

    if re.search(r"\b(?:lens|mirror|prism)\b", text, re.I):
        return None
    h, w = image.shape[:2]
    scale = min(1.0, 1000 / max(h, w)) if segments is None else 1.0
    sample = cv2.resize(image, None, fx=scale, fy=scale) if scale < 1 else image
    segments = vectorize(sample, []) if segments is None else segments
    element = fit_interface(sample, [], segments)
    if not element or not element.get("rayTarget") or not element.get("rayOrigin"):
        return None
    target = element["rayTarget"]
    normal = any(
        s.get("dashed")
        and abs(s["a"]["x"] - s["b"]["x"]) < sample.shape[1] * 0.025
        and abs(s["a"]["x"] - target["x"]) < sample.shape[1] * 0.035
        and min(s["a"]["y"], s["b"]["y"]) - 8 <= target["y"] <= max(s["a"]["y"], s["b"]["y"]) + 8
        and abs(s["a"]["y"] - s["b"]["y"]) > sample.shape[0] * 0.15
        for s in segments
    )
    media = re.search(r"\b(?:air|glass|water|liquid|vacuum)\b", text, re.I)
    optical = re.search(r"refract|reflect|incident|\bnormal\b|\bray\b|\bn\s*[12]\s*=", text, re.I)
    if not normal and not (media and optical):
        return None
    points = [p for s in segments for p in (s["a"], s["b"])]
    return {
        "id": "interface",
        "kind": "interface",
        "confidence": 0.88,
        "bbox": [
            min(p["x"] for p in points) / scale,
            min(p["y"] for p in points) / scale,
            max(p["x"] for p in points) / scale,
            max(p["y"] for p in points) / scale,
        ],
        "source": "printed boundary, rays and normal or medium labels",
    }


def complete_optics_box(image, box, *, anchors=(), competitors=()):
    """Keep connected rays and arrows even when the text mask breaks the drawing."""
    if not anchors:
        return box
    gray = cv2.cvtColor(image, cv2.COLOR_BGR2GRAY)
    _, _, stats, _ = cv2.connectedComponentsWithStats(np.uint8(gray < 180))
    result = list(box)
    for x, y, w, h, count in stats[1:]:
        extent = [int(x), int(y), int(x + w), int(y + h)]
        if w < (box[2] - box[0]) * 0.35 or h < (box[3] - box[1]) * 0.15 or count > 0.65 * w * h:
            continue
        if not any(
            x <= (a[0] + a[2]) / 2 <= x + w and y <= (a[1] + a[3]) / 2 <= y + h for a in anchors
        ):
            continue
        if any(
            max(0, min(x + w, a[2]) - max(x, a[0])) * max(0, min(y + h, a[3]) - max(y, a[1]))
            > 0.1 * w * h
            for a in competitors
        ):
            continue
        result = [
            min(result[0], extent[0]),
            min(result[1], extent[1]),
            max(result[2], extent[2]),
            max(result[3], extent[3]),
        ]
    return result
