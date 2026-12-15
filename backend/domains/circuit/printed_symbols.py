# SPDX-License-Identifier: AGPL-3.0-only
"""Independent pixel evidence for conventional printed electrical symbols."""

import cv2
import numpy as np
from functools import lru_cache


def _ink(image):
    gray = cv2.cvtColor(image, cv2.COLOR_BGR2GRAY) if image.ndim == 3 else image
    return cv2.threshold(gray, 0, 255, cv2.THRESH_BINARY_INV | cv2.THRESH_OTSU)[1]


def _lead_pair(ink, box, vertical):
    x, y, w, h = box
    if vertical:
        return _lead_pair(ink.T, (y, x, h, w), False)
    reach = max(5, min(24, round(h * 0.45)))
    cy = y + h // 2
    band = max(1, round(h * 0.08))
    if x < reach or x + w + reach > ink.shape[1]:
        return False
    strip = ink[max(0, cy - band) : cy + band + 1]
    return all(
        part.any(axis=0).mean() >= 0.8
        for part in (strip[:, x - reach : x], strip[:, x + w : x + w + reach])
    )


def _glyph_bitmap(mask):
    x, y, w, h = cv2.boundingRect(mask)
    if not w or not h:
        return None
    return cv2.resize(mask[y : y + h, x : x + w], (24, 32), interpolation=cv2.INTER_AREA) > 80


@lru_cache(maxsize=1)
def _letters():
    templates = []
    for letter in "AVGOWHYC":
        for font in (cv2.FONT_HERSHEY_SIMPLEX, cv2.FONT_HERSHEY_COMPLEX, cv2.FONT_HERSHEY_TRIPLEX):
            for thickness in (1, 2):
                glyph = np.zeros((48, 48), np.uint8)
                cv2.putText(glyph, letter, (5, 36), font, 1.3, 255, thickness, cv2.LINE_AA)
                templates.append((letter, _glyph_bitmap(glyph)))
    # Textbooks frequently use a serif typeface for instrument letters.
    from PIL import Image, ImageDraw, ImageFont

    for font_name in ("DejaVuSerif.ttf", "times.ttf", "LiberationSerif-Regular.ttf"):
        try:
            font = ImageFont.truetype(font_name, 32)
        except OSError:
            continue
        for size in (13, 17, 24, 32):
            face = font.font_variant(size=size)
            for letter in "AVGOWHYC":
                tile = Image.new("L", (48, 48))
                ImageDraw.Draw(tile).text((3, 2), letter, font=face, fill=255)
                templates.append(
                    (letter, _glyph_bitmap((np.asarray(tile) > 100).astype(np.uint8) * 255))
                )
    return templates


def meter_letter(image, bbox):
    x, y, r, b = map(int, bbox)
    dx, dy = int((r - x) * 0.17), int((b - y) * 0.17)
    face = _ink(image[y + dy : b - dy, x + dx : r - dx])
    # Discard pieces of the surrounding circle at the corners of the crop.
    _, labels, stats, _ = cv2.connectedComponentsWithStats(face)
    interior = [
        i
        for i, (a, top, w, h, _) in enumerate(stats[1:], 1)
        if a > 0 and top > 0 and a + w < face.shape[1] and top + h < face.shape[0]
    ]
    if len(interior) != 1:
        return None
    face = (labels == interior[0]).astype(np.uint8) * 255
    _, _, w, h = cv2.boundingRect(face)
    if not (0.22 * (b - y) < h < 0.65 * (b - y) and 0.22 * (r - x) < w < 0.65 * (r - x)):
        return None
    return {"A": "ammeter", "V": "voltmeter", "G": "galvanometer"}.get(_read_glyph(face))


def _read_glyph(face):
    glyph = _glyph_bitmap(face)
    scores = {}
    for letter, template in _letters():
        score = (glyph & template).sum() / (glyph | template).sum()
        scores[letter] = max(scores.get(letter, 0), score)
    # O encloses a counter. A printed G has an opening and may lose its
    # small serif during scanning, leaving O its nearest optical rival.
    contours, hierarchy = cv2.findContours(
        glyph.astype(np.uint8), cv2.RETR_CCOMP, cv2.CHAIN_APPROX_SIMPLE
    )
    open_face = not any(
        h[-1] >= 0 and cv2.contourArea(c) > 10 for c, h in zip(contours, hierarchy[0])
    )
    if open_face:
        scores.pop("O", None)
    winner, runner = sorted(scores, key=scores.get, reverse=True)[:2]
    if winner == "G" and open_face and scores["G"] > 0.52 and scores["G"] - scores[runner] > 0.025:
        return "G"
    if scores[winner] >= 0.60 and scores[winner] - scores[runner] >= 0.07:
        return winner


def standalone_letter(image, box):
    """Check the proposed body itself even if a separate wire enters the padded box."""
    x, y, r, b = map(round, box)
    w, h = r - x, b - y
    if min(w, h) < 4 or max(w, h) > 2 * min(w, h):
        return False
    pad = max(4, round(max(w, h) * 0.5))
    left, top = max(0, x - pad), max(0, y - pad)
    patch = image[top : b + pad + 1, left : r + pad + 1]
    if not patch.size:
        return False
    _, labels, stats, _ = cv2.connectedComponentsWithStats(_ink(patch))
    for i, (a, t, ww, hh, _) in enumerate(stats[1:], 1):
        if (
            abs(left + a + ww / 2 - (x + r) / 2) > 0.30 * w
            or abs(top + t + hh / 2 - (y + b) / 2) > 0.30 * h
        ):
            continue
        if 0.50 * w <= ww <= 1.25 * w and 0.55 * h <= hh <= 1.25 * h:
            glyph = (labels == i).astype(np.uint8) * 255
            if _read_glyph(glyph) in {"A", "V", "G", "H", "Y", "C"}:
                return True
    return False


def meter_mark(image, bounds):
    inside = meter_letter(image, bounds)
    if inside:
        return inside
    # Needle meters and meters with coil resistance inside often carry the G
    # outside the rim. Read a single glyph, constrained by the face diameter.
    x, y, r, b = [int(v) for v in bounds]
    size = min(r - x, b - y)
    h, w = image.shape[:2]
    left_edge = max(0, r - size // 4)
    top_edge = max(0, y - size // 4)
    region = image[top_edge : min(h, b + size // 2), left_edge : min(w, r + size)]
    if not region.size:
        return None
    ink = _ink(region)
    # A letter set against the lower-right arc can start left of the rim's
    # rightmost point. Remove the meter face while retaining the whole letter.
    yy, xx = np.ogrid[:ink.shape[0], :ink.shape[1]]
    cx, cy = (x + r) / 2 - left_edge, (y + b) / 2 - top_edge
    ink[((xx - cx) / ((r - x) / 2 + 2)) ** 2 + ((yy - cy) / ((b - y) / 2 + 2)) ** 2 <= 1] = 0
    _, labels, stats, _ = cv2.connectedComponentsWithStats(ink)
    for i, (left, top, gw, gh, _) in enumerate(stats[1:], 1):
        if (
            left + left_edge - r < size * 0.55
            and 0.26 * size < gh < 0.85 * size
            and 0.22 * size < gw < 0.8 * size
            and _read_glyph((labels == i).astype(np.uint8) * 255) == "G"
        ):
            return "galvanometer"
    return None


def outlined_symbols(image):
    """Locate empty IEC rectangles and round meter faces with two opposite leads."""
    ink = _ink(image)
    contours, hierarchy = cv2.findContours(ink, cv2.RETR_TREE, cv2.CHAIN_APPROX_SIMPLE)
    result = []
    if hierarchy is None:
        return result
    for index, contour in enumerate(contours):
        if hierarchy[0, index, 3] < 0:
            continue  # use the interior outline of a printed body
        x, y, w, h = cv2.boundingRect(contour)
        small, large = sorted((w, h))
        if small < 10 or large > min(image.shape[:2]) * 0.5:
            continue
        fraction = cv2.contourArea(contour) / ((w - 1) * (h - 1))
        ratio = large / small
        if 1.7 <= ratio <= 6 and fraction >= 0.93:
            vertical = h > w
            inset = max(2, round(small * 0.15))
            if ink[y + inset : y + h - inset, x + inset : x + w - inset].any():
                continue
            kind = "resistor"
        elif ratio <= 1.25 and 0.70 < fraction < 0.86:  # scans flatten circles slightly
            horizontal, vertical = (_lead_pair(ink, (x, y, w, h), v) for v in (False, True))
            if horizontal == vertical:
                continue
            kind = "meter_face"  # the enclosed letter must identify the instrument
        else:
            continue
        if _lead_pair(ink, (x, y, w, h), vertical):
            result.append((kind, [x, y, x + w, y + h], vertical))
    return result


def wired_dot(image, box, include_inline=False):
    """Recognize a filled wire junction or a marked point on a straight lead."""
    x, y, r, b = box
    radius = (r - x + b - y) / 4
    if radius < 2 or min(r - x, b - y) < 0.65 * max(r - x, b - y):
        return False
    cx, cy = (x + r) / 2, (y + b) / 2
    extent = int(np.ceil(2.5 * radius)) + 2
    h, w = image.shape[:2]
    left, top = max(0, int(cx) - extent), max(0, int(cy) - extent)
    local = image[top : min(h, int(cy) + extent + 1), left : min(w, int(cx) + extent + 1)]
    if not local.size:
        return False
    ink = _ink(local)
    cx, cy = cx - left, cy - top
    yy, xx = np.ogrid[: ink.shape[0], : ink.shape[1]]
    disk = (xx - cx) ** 2 + (yy - cy) ** 2 <= (radius * 0.57) ** 2
    if not disk.any() or np.mean(ink[disk] > 0) < 0.85:
        return False
    # A fan of rays handles rotated junctions; count runs of supported angles.
    angles = np.arange(64) * np.pi / 32
    distances = np.linspace(1.15 * radius, 2.3 * radius, 9)
    px = np.rint(cx + np.cos(angles[:, None]) * distances).astype(int)
    py = np.rint(cy + np.sin(angles[:, None]) * distances).astype(int)
    valid = (px >= 0) & (py >= 0) & (px < ink.shape[1]) & (py < ink.shape[0])
    probes = np.zeros_like(valid)
    probes[valid] = ink[py[valid], px[valid]] > 0
    arms = probes.mean(axis=1) >= 0.75
    rays = np.count_nonzero(arms & ~np.roll(arms, 1))
    return rays >= 3 or (include_inline and rays == 2 and np.any(arms & np.roll(arms,32)))


def plate_evidence(image, bbox):
    """Measure full continuous plate strokes and their alignment in both orientations."""
    x, y, r, b = bbox
    pad = max(2, round(0.12 * max(r - x, b - y)))
    crop = image[max(0, int(y) - pad) : int(b) + pad + 1, max(0, int(x) - pad) : int(r) + pad + 1]
    if not crop.size:
        return None
    ink = _ink(crop)
    candidates = []
    for vertical in (False, True):
        rows = ink if vertical else ink.T
        span = r - x if vertical else b - y
        # Opening along a plate excludes its leads, text fragments and edge noise.
        long_lines = cv2.morphologyEx(
            rows, cv2.MORPH_OPEN, np.ones((1, max(6, round(span * 0.30))), np.uint8)
        )
        _, _, stats, centers = cv2.connectedComponentsWithStats(long_lines)
        measurements = [
            (s, center) for s, center in zip(stats[1:], centers[1:])
            if s[2] >= max(6, 3 * s[3])
            and abs(center[0] - (rows.shape[1] - 1) / 2) <= 0.26 * span
        ]
        # A cropped polarity mark just outside the cell may contribute a third
        # stroke at the edge. Prefer complete plates on the component axis.
        interior = [
            (s, center) for s, center in measurements
            if 0 < s[1] and s[1] + s[3] < rows.shape[0]
        ]
        if len(interior) >= 2:
            measurements = interior
        strokes = sorted(
            (cy, cx, w)
            for (_, _, w, h, _), (cx, cy) in measurements
        )
        if (
            len(strokes) < 2
            or max(s[1] for s in strokes) - min(s[1] for s in strokes) > 0.18 * span
        ):
            continue
        lengths = [s[2] for s in strokes]
        if max(lengths) < 0.67 * span or strokes[-1][0] - strokes[0][0] < 3:
            continue
        if (
            len(strokes) == 2
            and min(lengths) / max(lengths) >= 0.95
            and abs(strokes[0][1] - strokes[1][1]) <= max(1.25, 0.075 * max(lengths))
        ):
            candidates.append(("capacitor", vertical, None))
        elif len(strokes) % 2 == 0 and (
            min(lengths[::2]) > 1.23 * max(lengths[1::2])
            or min(lengths[1::2]) > 1.23 * max(lengths[::2])
        ):
            candidates.append(("voltage_source", vertical, lengths[0] > lengths[-1]))
    return candidates[0] if len(candidates) == 1 else None


def resistor_annotation(image, bbox, confidence):
    """Reject a printed equals sign or a weak proposal on a solid arrow tip."""
    x, y, r, b = map(int, bbox)
    # Insets and centers come from the detector. A tip must occupy the box in
    # both directions; a small triangle elsewhere in a loose crop is irrelevant.
    crop = image[max(0, y) : max(0, b) + 1, max(0, x) : max(0, r) + 1]
    if not crop.size or min(crop.shape[:2]) < 7:
        return False
    ink = _ink(crop)
    # Two separate, solid horizontal strokes in the same columns are an equals
    # sign, even if the figure crop clipped the top of a printed equation.
    _, _, stats, _ = cv2.connectedComponentsWithStats(ink)
    strokes = [
        (x, w)
        for x, _, w, h, area in stats[1:]
        if w >= 0.65 * ink.shape[1] and w >= 3 * h and area >= 0.85 * w * h
    ]
    if len(stats) == 3 and len(strokes) == 2:
        (left, width), (other_left, other_width) = strokes
        if abs(left - other_left) + abs(width - other_width) <= max(2, width * 0.10):
            return True
    if confidence >= 0.65:
        return False
    # Remove thin adjoining strokes before approximating the arrowhead contour.
    kernel = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (3, 3))
    blobs, _ = cv2.findContours(
        cv2.morphologyEx(ink, cv2.MORPH_OPEN, kernel), cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE
    )
    for blob in blobs:
        area = cv2.contourArea(blob)
        if area < 0.2 * ink.size:
            continue
        poly = cv2.approxPolyDP(blob, 0.065 * cv2.arcLength(blob, True), True)
        if len(poly) == 3 and area >= 0.90 * cv2.contourArea(cv2.convexHull(blob)):
            return True
    return False


def refine_from_labels(image, components, texts):
    """Resolve a plate or meter using an explicit, locally owned printed unit/letter."""
    import math
    import re
    from ...core.matching import center
    from .label_assignment import parse_item
    from .netlist import Component, Terminal, Value

    # A low-confidence part lying inside a value label ("10Ω", "15 V") is a glyph
    # of that label: an Ω read as a switch, a 4 read as a cell.
    labels = []
    for item in texts:
        value = parse_item(item) if "bbox" in item else None
        if value and value.get("number") is not None and value.get("unit"):
            labels.append(item["bbox"])

    def inside_label(part):
        x, y, r, b = part.bbox
        area = max(1e-9, (r - x) * (b - y))
        return any(
            max(0, min(r, t[2]) - max(x, t[0])) * max(0, min(b, t[3]) - max(y, t[1])) > 0.6 * area
            for t in labels
        )

    components[:] = [
        c for c in components
        # A switch is named K or S, never "20 Ω": inside a value label it is a glyph.
        if not ((c.type == "switch" or (c.confidence < 0.5 and c.type in {
                    "dc_source", "voltage_source", "battery", "capacitor", "resistor"}))
                and inside_label(c))
    ]

    letters = []
    for item in texts:
        if item.get("confidence", 0) < 0.55 or "bbox" not in item:
            continue
        box = item["bbox"]
        marker = item["text"].strip()
        # OCR can join a zigzag to a value as "W10Ω". Require both an explicit
        # resistance unit and a box starting on a resistor and ending beside it.
        if item.get("wire_overlap") and re.fullmatch(
            r"[wWmM]+\s*\d+(?:[.,]\d+)?\s*[kKMm]?(?:Ω|Ω|ohms?)", marker
        ):
            owner = next(
                (
                    c
                    for c in components
                    if c.type == "resistor"
                    and c.bbox[0] - 2 <= box[0] <= c.bbox[2] < center(box)[0]
                    and c.bbox[1] <= center(box)[1] <= c.bbox[3]
                ),
                None,
            )
            if owner:
                item.setdefault("raw_text", marker)
                item["text"] = re.sub(r"^[wWmM]+\s*", "", marker)
                item["normalized_text"] = item["text"]
                item["normalizations"] = [
                    *item.get("normalizations", []),
                    "leading_resistor_stroke",
                ]
        if marker in {"A", "V", "G"}:
            letters.append((marker, box))
        if re.fullmatch(r"[A-Z]", marker):
            # A nearby wire can enter the detector's padded box. Test the
            # actual text body for leads before accepting a resistor on it.
            for c in list(components):
                if c.type != "resistor":
                    continue
                x, y, r, b = c.bbox
                a, t, u, v = box
                overlap = max(0, min(r, u) - max(x, a)) * max(0, min(b, v) - max(y, t))
                if (
                    overlap >= 0.59 * (r - x) * (b - y)
                    and overlap >= 0.54 * (u - a) * (v - t)
                    and isolated_mark(image, box)
                ):
                    components.remove(c)
        value = parse_item(item)
        if (
            not value
            or value.get("unit") != "F"
            or value.get("unit_inferred")
            or value.get("number") is None
        ):
            continue
        # An explicit farad label belongs to the nearest plate symbol, provided
        # its edge is close and no second plate is similarly close.
        nearby = []
        for c in components:
            if c.type not in {"capacitor", "dc_source", "battery"}:
                continue
            x, y, r, b = c.bbox
            distance = math.hypot(max(0, box[0] - r, x - box[2]), max(0, box[1] - b, y - box[3]))
            if distance <= max(12, 0.8 * max(r - x, b - y)):
                nearby.append((distance, c))
        nearby.sort(key=lambda entry: entry[0])
        if not nearby or (len(nearby) > 1 and nearby[1][0] < 1.5 * nearby[0][0] + 5):
            continue
        part = nearby[0][1]
        if part.type == "capacitor":
            continue
        evidence = plate_evidence(image, part.bbox)
        if evidence and evidence[0] == "voltage_source":
            continue
        part.type = "capacitor"
        part.polarity = None
        part.value = Value(unit="F")
        part.id = _next_id(components, "C")
        for t, suffix in zip(part.terminals, (".a", ".b")):
            t.id = part.id + suffix

    if not letters:
        return
    for kind, box, vertical in outlined_symbols(image):
        if kind != "meter_face":
            continue
        x, y, r, b = box
        cx, cy = center(box)
        markers = {
            m
            for m, rect in letters
            if x <= rect[0] < rect[2] <= r
            and y <= rect[1] < rect[3] <= b
            and math.dist(center(rect), (cx, cy)) <= 0.22 * min(r - x, b - y)
        }
        if not markers:
            # Some meter faces contain a pointer or the coil resistance, with
            # the identifying G printed immediately beside the circular rim.
            markers = {
                m
                for m, rect in letters
                if m == "G"
                and 0 <= rect[0] - r <= 0.45 * (r - x)
                and abs(center(rect)[1] - cy) <= 0.45 * (b - y)
            }
        if len(markers) != 1:
            continue
        marker = markers.pop()
        instrument = {"A": "ammeter", "V": "voltmeter", "G": "galvanometer"}[marker]
        # A circled, centered letter with opposed leads identifies one part.
        # Remove contradictory detections occupying the same meter face.
        occupants = [
            c
            for c in components
            if x <= center(c.bbox)[0] <= r
            and y <= center(c.bbox)[1] <= b
            and max(c.bbox[2] - c.bbox[0], c.bbox[3] - c.bbox[1]) < 1.7 * max(r - x, b - y)
        ]
        keep = next((c for c in occupants if c.type == instrument), None)
        components[:] = [c for c in components if c not in occupants or c is keep]
        if keep:
            continue
        name = _next_id(components, marker)
        ends = [(cx, y), (cx, b)] if vertical else [(x, cy), (r, cy)]
        components.append(
            Component(
                id=name,
                type=instrument,
                bbox=box,
                orientation_deg=90 if vertical else 0,
                terminals=[
                    Terminal(id=name + s, xy=p, node="pending") for s, p in zip((".a", ".b"), ends)
                ],
                confidence=0.75,
            )
        )


def _next_id(components, prefix):
    used = {c.id for c in components}
    return next(f"{prefix}{i}" for i in range(1, len(used) + 2) if f"{prefix}{i}" not in used)


def open_contacts(image):
    """Find an open blade ending in a dot beside a separated fixed contact."""
    from scipy.spatial import cKDTree

    ink = _ink(image)
    dist = cv2.distanceTransform(ink, cv2.DIST_L2, 5)
    radii = dist[dist > 0]
    if not radii.size:
        return []
    cutoff = max(2.35, 2.1 * float(np.percentile(radii, 75)))
    maxima = (dist >= cutoff) & (dist >= cv2.dilate(dist, np.ones((5, 5), np.uint8)) - 0.02)
    _, _, _, centers = cv2.connectedComponentsWithStats(maxima.astype(np.uint8))
    centers = centers[1:]
    if len(centers) < 2:
        return []
    h, w = ink.shape
    tree = cKDTree(centers)

    steps = np.arange(18, dtype=float)

    def samples(a, b):
        """Ink fraction along each segment a[k]→b[k] (18 points, as np.linspace)."""
        a, b = np.atleast_2d(a), np.atleast_2d(b)
        pts = steps[None, :, None] * ((b - a) / 17)[:, None, :] + a[:, None, :]
        pts[:, -1] = b
        pts = pts.round().astype(int)
        return (ink[pts[..., 1].clip(0, h - 1), pts[..., 0].clip(0, w - 1)] > 0).mean(axis=1)

    # Every blade direction is tried at once (same order as one angle at a time).
    thetas = np.arange(0, 2 * np.pi, np.pi / 24)
    axes = np.stack((np.cos(thetas), np.sin(thetas)), axis=1)
    normals = np.stack((-axes[:, 1], axes[:, 0]), axis=1)

    result = []
    used = set()
    for i, fixed in enumerate(centers):
        radius = float(dist[round(fixed[1]), round(fixed[0])])
        for j in tree.query_ball_point(fixed, radius * 7):
            if i == j or tuple(sorted((i, j))) in used:
                continue
            tip = centers[j]
            other = float(dist[round(tip[1]), round(tip[0])])
            gap = np.linalg.norm(tip - fixed)
            if not (0.65 * radius < other < 1.55 * radius and 2.7 * radius < gap < 7 * radius):
                continue
            if samples(fixed + (tip - fixed) * 0.33, fixed + (tip - fixed) * 0.68)[0] > 0.27:
                continue
            # The fixed contact's own lead, and the blade lying across the gap.
            lead = samples(fixed + axes * radius * 1.5, fixed + axes * radius * 3.4) >= 0.85
            lateral = np.abs((normals * (tip - fixed)).sum(axis=1))
            ok = axes[lead & (0.30 * gap < lateral) & (lateral < 1.02 * gap)]
            best = None
            if len(ok):
                lengths = np.linspace(gap * 0.85, gap * 2.05, 10)
                axis = np.repeat(ok, len(lengths), axis=0)
                hinge = fixed - axis * np.tile(lengths, len(ok))[:, None]
                pivot = samples(hinge - axis * radius, hinge - axis * radius * 3.2) >= 0.80
                open_gap = samples(fixed - axis * radius * 1.5, hinge + axis * radius)
                blade = samples(hinge, np.broadcast_to(tip, hinge.shape))
                good = pivot & (blade > 0.65) & (open_gap < 0.35)
                if good.any():
                    score = np.where(good, blade - open_gap, -np.inf)
                    best = (score.max(), hinge[int(np.argmax(score))])
            if best:
                hinge = best[1]
                pts = np.vstack((fixed, tip, hinge))
                box = np.r_[
                    np.maximum(0, pts.min(axis=0) - radius),
                    np.minimum((w - 1, h - 1), pts.max(axis=0) + radius),
                ]
                result.append((box.tolist(), [hinge.tolist(), fixed.tolist()]))
                used.add(tuple(sorted((i, j))))
    return result


def direction_arrow(image, bbox):
    x, y, r, b = bbox
    if _arrow_fins(image, bbox):
        return True
    # At textbook scale a one-pixel shift can crop a fin or move a Hough
    # segment onto the shaft edge. Recheck with a stroke-sized margin.
    size = max(r - x, b - y)
    if not 6 <= size <= min(image.shape[:2]) * 0.18:
        return False
    pad = max(1, round(0.08 * size))
    if _arrow_fins(
        image,
        (
            max(0, x - pad),
            max(0, y - pad),
            min(image.shape[1] - 1, r + pad),
            min(image.shape[0] - 1, b + pad),
        ),
    ):
        return True
    # A box can hold the arrowhead off-centre together with a bend in the wire
    # beside it; the bend then interrupts the shaft. Check each half on its own.
    w, h = r - x, b - y
    if max(w, h) < 1.5 * min(w, h):
        return False
    if w >= h:
        halves = ((x, y, x + w / 2, b), (x + w / 2, y, r, b))
    else:
        halves = ((x, y, r, y + h / 2), (x, y + h / 2, r, b))
    return any(_arrow_fins(image, half) for half in halves)


def _arrow_fins(image, bbox):
    """A continuous shaft with two sloping fins meeting on the same side."""
    x, y, r, b = [int(round(z)) for z in bbox]
    size = max(r - x, b - y)
    if size < 6 or min(r - x, b - y) < 4:
        return False
    h, w = image.shape[:2]
    margin = max(6, round(size * 0.45))
    left, top = max(0, x - margin), max(0, y - margin)
    ink = _ink(image[top : min(h, b + margin + 1), left : min(w, r + margin + 1)])
    lines = cv2.HoughLinesP(
        ink, 1, np.pi / 180, max(7, int(size * 0.65)), minLineLength=int(size * 0.92), maxLineGap=1
    )
    if lines is None:
        return False
    center = np.array([(x + r) / 2 - left, (y + b) / 2 - top])
    for x1, y1, x2, y2 in lines.reshape(-1, 4):
        vec = np.array([x2 - x1, y2 - y1])
        length = np.linalg.norm(vec)
        unit = vec / length
        normal = np.array([-unit[1], unit[0]])
        if abs((center - [x1, y1]) @ normal) > max(2, size * 0.16):
            continue
        extent = (abs(unit[0]) * (r - x) + abs(unit[1]) * (b - y)) / 2
        start = (np.array([x1, y1]) - center) @ unit
        if start > -extent - 2 or start + length < extent + 2:
            continue
        iy, ix = np.nonzero(ink[y - top : b - top + 1, x - left : r - left + 1])
        points = np.stack((ix + x - left, iy + y - top), axis=1) - [x1, y1]
        along = points @ unit
        side = points @ normal
        # Hough often returns an edge of a thick shaft. Estimate its centre
        # from the portions on both sides of the proposed arrowhead.
        oy, ox = np.nonzero(ink)
        outside = np.column_stack((ox, oy)) - center
        across = outside @ normal
        sample = (np.abs(outside @ unit) > extent + 1) & (np.abs(across) <= max(2.5, 0.19 * size))
        if sample.sum() >= 4:
            side -= np.median(across[sample]) + (center - [x1,y1]) @ normal
        thickness = max(1.3, min(3, size * 0.09))
        slopes = []
        for sign in (-1, 1):
            mask = sign * side > thickness
            if np.count_nonzero(mask) < 3:
                break
            a = along[mask]
            v = sign * side[mask]
            if np.ptp(v) < 1.6 or np.ptp(a) < 2.4 or np.ptp(a) > extent * 2.05:
                break
            if np.std(a) < 1e-5 or np.std(v) < 1e-5:
                break
            slopes.append((float(np.corrcoef(a, v)[0, 1]), np.mean(a), np.max(v)))
        if (
            len(slopes) == 2
            and slopes[0][0] * slopes[1][0] > 0.34
            and abs(slopes[0][1] - slopes[1][1]) < max(3, extent * 0.38)
            and min(slopes[0][2], slopes[1][2]) > 0.47 * max(slopes[0][2], slopes[1][2])
        ):
            return True
    return False


def separated_cells(image):
    """Recover wide cell symbols from opposed leads and two unequal parallel plates."""
    from scipy.spatial import cKDTree

    ink = _ink(image)
    result = []
    for turned in (False, True):
        m = ink.T.copy() if turned else ink
        lines = cv2.morphologyEx(m, cv2.MORPH_OPEN, np.ones((7, 1), np.uint8))
        _, _, stats, _ = cv2.connectedComponentsWithStats(lines)
        plates = [
            (x + (w - 1) / 2, y + (h - 1) / 2, h, w)
            for x, y, w, h, area in stats[1:]
            if h >= 8 and h >= 3 * w and h < min(m.shape) * 0.4
        ]
        if len(plates) < 2:
            continue
        tree = cKDTree([p[:2] for p in plates])
        H, W = m.shape

        def lead(x, y, height, sign):
            # Oblique connecting wires can meet an upright cell on a slant.
            reach = max(6, min(16, height * 0.63))
            steps = np.linspace(2.5, reach, 12)
            slopes = np.linspace(-1.2, 1.2, 21)
            xx = np.rint(x + sign * steps).astype(int)
            yy = np.rint(y + slopes[:, None] * steps).astype(int)
            ok = (xx >= 0) & (xx < W) & (yy >= 0) & (yy < H)
            return np.max(np.mean(ok & (m[yy.clip(0, H - 1), xx.clip(0, W - 1)] > 0), axis=1))

        for i, (x, y, h, w) in enumerate(plates):
            for j in tree.query_ball_point((x, y), h * 2.7):
                r, b, hh, ww = plates[j]
                big, small = max(h, hh), min(h, hh)
                if not (
                    0.27 * big < r - x < 1.75 * big
                    and 1.19 * small < big < 2.75 * small
                    and abs(b - y) < 0.15 * big
                ):
                    continue
                if min(lead(x, y, h, -1), lead(r, b, hh, 1)) < 0.74:
                    continue
                if max(lead(x, y, h, 1), lead(r, b, hh, -1)) > 0.48:
                    continue
                box = [
                    x - w / 2,
                    min(y - h / 2, b - hh / 2),
                    r + ww / 2,
                    max(y + h / 2, b + hh / 2),
                ]
                if turned:
                    box = [box[1], box[0], box[3], box[2]]
                result.append((box, turned, h > hh))
    return result


def plug_key(image, bbox):
    """Return contact state for opposed arcs, or None for a different symbol."""
    x, y, r, b = map(int, bbox)
    if min(r - x, b - y) < 4 or max(r - x, b - y) > 2.8 * min(r - x, b - y):
        return None
    h, w = image.shape[:2]
    ink = _ink(image[max(0, y - 2) : min(h, b + 3), max(0, x - 2) : min(w, r + 3)])
    if min(ink.shape) < 7:
        return None
    for face in (ink, np.rot90(ink), np.rot90(ink, 3)):
        _, labels, stats, centers = cv2.connectedComponentsWithStats(face)
        height, width = face.shape
        arcs = []
        for i, (left, top, gw, gh, _) in enumerate(stats[1:], 1):
            if gh < height * 0.49 or gw > width * 0.42 or gh < gw * 1.55:
                continue
            rows, cols = np.where(labels == i)
            rel = (rows - top) / max(1, gh - 1)
            mid = cols[(rel > 0.33) & (rel < 0.67)]
            upper = cols[rel < 0.20]
            lower = cols[rel > 0.80]
            if not len(mid) or not len(upper) or not len(lower):
                continue
            bend = min(abs(mid.mean() - upper.mean()), abs(mid.mean() - lower.mean()))
            if (
                bend < max(0.8, 0.07 * gh)
                or (mid.mean() - upper.mean()) * (mid.mean() - lower.mean()) <= 0
            ):
                continue
            arcs.append((mid.mean(), np.sign(mid.mean() - upper.mean()), top + gh / 2, gh))
        for a, sa, ya, ha in arcs:
            for c, sc, yc, hc in arcs:
                if sa != -1 or sc != 1 or c - a < 0.55 * min(ha, hc) or abs(ya - yc) > 0.2 * ha:
                    continue
                if (
                    c - a < 0.38 * width
                    or c - a > 2.5 * max(ha, hc)
                    or min(ha, hc) < 0.70 * max(ha, hc)
                ):
                    continue
                interior = []
                for i, (xx, yy, ww, hh, area) in enumerate(stats[1:], 1):
                    cx, cy = centers[i]
                    if a + 0.12 * (c - a) < cx < c - 0.12 * (c - a) and abs(cy - ya) < ha / 2:
                        interior.append(i)
                    if (
                        abs(cx - (a + c) / 2) < 0.19 * (c - a)
                        and abs(cy - (ya + yc) / 2) < 0.2 * ha
                        and 0.1 * ha < min(ww, hh)
                        and max(ww, hh) < 0.48 * ha
                        and area >= 0.52 * ww * hh
                    ):
                        return True
                if not interior:
                    return False
                if len(interior) == 1:
                    glyph = _glyph_bitmap((labels == interior[0]).astype(np.uint8) * 255)
                    scores = [
                        (
                            np.count_nonzero(glyph & template) / np.count_nonzero(glyph | template),
                            letter,
                        )
                        for letter, template in _key_letters()
                    ]
                    if max(scores)[1].lower() == "k" and max(scores)[0] >= 0.55:
                        # A printed K identifies the key. A separated pair of
                        # contacts without a visible plug starts open.
                        return False
    return None


@lru_cache(maxsize=1)
def _key_letters():
    templates = list(_letters())
    from PIL import Image, ImageDraw, ImageFont

    for name in ("times.ttf", "DejaVuSerif.ttf", "DejaVuSans.ttf"):
        try:
            font = ImageFont.truetype(name, 24)
        except OSError:
            continue
        for letter in "kK":
            tile = Image.new("L", (48, 48))
            ImageDraw.Draw(tile).text((4, 2), letter, font=font, fill=255)
            templates.append((letter, _glyph_bitmap(np.asarray(tile))))
    return templates


def printed_keys(image):
    """Search gaps between aligned printed leads even without a detector proposal."""
    ink = _ink(image)
    for vertical, face in ((False, ink), (True, ink.T)):
        minimum = max(7, round(min(face.shape) * 0.022))
        lines = cv2.morphologyEx(face, cv2.MORPH_OPEN, np.ones((1, minimum), np.uint8))
        _, _, stats, _ = cv2.connectedComponentsWithStats(lines)
        leads = sorted(
            (x, y + h // 2, x + w, h) for x, y, w, h, _ in stats[1:] if w >= minimum and w >= 3 * h
        )
        for i, (left, cy, end, thick) in enumerate(leads):
            for start, oy, right, other_thick in leads[i + 1 :]:
                gap = start - end
                if gap > max(34, min(max(face.shape) * 0.22, min(face.shape) * 0.52)):
                    break
                if gap < 7 or abs(oy - cy) > max(2, thick, other_thick):
                    continue
                # Use the lead tips to locate the gap. Trim projecting leads
                # from the midline while retaining each curved contact body.
                mid = (cy + oy) // 2
                pad = max(4, round(0.66 * gap))
                x = max(0, end - 2)
                r = min(face.shape[1], start + 2)
                y = max(0, mid - pad)
                b = min(face.shape[0], mid + pad + 1)
                patch = face[y:b, x:r].copy()
                _, _, parts, _ = cv2.connectedComponentsWithStats(patch)
                band = max(3, thick, other_thick)
                crossing = [
                    (top, top + h)
                    for _, top, w, h, _ in parts[1:]
                    if y + top <= mid + band
                    and y + top + h >= mid - band
                    and h >= 5
                    and h > 1.35 * w
                ]
                if len(crossing) < 2:
                    continue
                y0, y1 = y + min(v[0] for v in crossing), y + max(v[1] for v in crossing)
                bounds = tuple(map(int, (x, y0, r, y1) if not vertical else (y0, x, y1, r)))
                if plug_key(image, bounds) is not None:
                    yield bounds, vertical


def isolated_mark(image, box):
    """A small standalone glyph or fraction bar has no lead leaving its body."""
    x, y, r, b = map(int, box)
    h, w = image.shape[:2]
    size = max(r - x, b - y)
    if size < 3 or min(x, y, w - r, h - b) < 5:
        return False
    margin = max(5, round(size * 0.55))
    left, top = max(0, x - margin), max(0, y - margin)
    ink = _ink(image[top : min(h, b + margin + 1), left : min(w, r + margin + 1)])
    _, labels, stats, _ = cv2.connectedComponentsWithStats(ink)
    # A fraction bar can share its detector box with the tip of a digit. The
    # digit then reaches the crop boundary even though the bar has no leads.
    cx, cy = (x + r) / 2 - left, (y + b) / 2 - top
    for a, t, ww, hh, _ in stats[1:]:
        if not (
            a <= cx <= a + ww
            and abs(t + hh / 2 - cy) <= max(2, (b - y) * 0.3)
            and ww >= 2.5 * hh
            and x - left - 1 <= a
            and a + ww <= r - left + 2
        ):
            continue
        above = ink[max(0, t - ww) : max(0, t - 1), a : a + ww]
        below = ink[t + hh + 1 : t + hh + ww + 1, a : a + ww]
        if above.any() and below.any():
            return True
    parts = np.unique(labels[y - top : b - top + 1, x - left : r - left + 1])
    for k in parts:
        if not k:
            continue
        a, t, ww, hh, _ = stats[k]
        if max(x - left - a, y - top - t, a + ww - (r - left), t + hh - (b - top)) >= margin * 0.70:
            return False
    return True


def repeated_resistors(image, boxes):
    """Match a printed resistor against the same typeface elsewhere on the page."""
    gray = cv2.cvtColor(image, cv2.COLOR_BGR2GRAY)
    ink = _ink(image)
    matched = []
    for _, box in sorted(boxes, key=lambda row: -row[0])[:12]:
        x, y, r, b = [int(round(v)) for v in box]
        width, height = r - x, b - y
        if min(width, height) < 5 or max(width, height) < 13:
            continue
        if not (
            _lead_pair(ink, (x, y, width, height), False)
            or _lead_pair(ink, (x, y, width, height), True)
        ):
            continue
        pattern = gray[y:b, x:r]
        if not pattern.size or pattern.std() < 18:
            continue
        scores = cv2.matchTemplate(gray, pattern, cv2.TM_CCOEFF_NORMED)
        peaks = (scores >= 0.84) & (scores >= cv2.dilate(scores, np.ones((5, 5), np.uint8)))
        for top, left in np.argwhere(peaks):
            if (left == x and top == y) or any(
                abs(left - a) < width * 0.65 and abs(top - t) < height * 0.65
                for a, t, _, _ in matched
            ):
                continue
            if _lead_pair(ink, (left, top, width, height), False) or _lead_pair(
                ink, (left, top, width, height), True
            ):
                matched.append([int(left), int(top), int(left + width), int(top + height)])
    return matched
