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
    for letter in "AVOWHY":
        for font in (cv2.FONT_HERSHEY_SIMPLEX, cv2.FONT_HERSHEY_COMPLEX, cv2.FONT_HERSHEY_TRIPLEX):
            for thickness in (1, 2):
                glyph = np.zeros((48, 48), np.uint8)
                cv2.putText(glyph, letter, (5, 36), font, 1.3, 255, thickness, cv2.LINE_AA)
                templates.append((letter, _glyph_bitmap(glyph)))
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
    glyph = _glyph_bitmap(face)
    scores = {}
    for letter, template in _letters():
        score = (glyph & template).sum() / (glyph | template).sum()
        scores[letter] = max(scores.get(letter, 0), score)
    winner, runner = sorted(scores, key=scores.get, reverse=True)[:2]
    if scores[winner] >= 0.60 and scores[winner] - scores[runner] >= 0.09:
        return {"A": "ammeter", "V": "voltmeter"}.get(winner)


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
        elif ratio <= 1.18 and 0.70 < fraction < 0.86:
            horizontal, vertical = (_lead_pair(ink, (x, y, w, h), v) for v in (False, True))
            if horizontal == vertical:
                continue
            kind = "meter_face"  # the enclosed letter must identify the instrument
        else:
            continue
        if _lead_pair(ink, (x, y, w, h), vertical):
            result.append((kind, [x, y, x + w, y + h], vertical))
    return result


def wired_dot(image, box):
    """A filled junction dot has at least three rays of ink outside its body."""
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
    return np.count_nonzero(arms & ~np.roll(arms, 1)) >= 3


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
        strokes = sorted(
            (cy, cx, w)
            for (_, _, w, h, _), (cx, cy) in zip(stats[1:], centers[1:])
            if w >= max(6, 3 * h) and abs(cx - (rows.shape[1] - 1) / 2) <= 0.26 * span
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
        if marker in {"A", "V"}:
            letters.append((marker, box))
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
        if len(markers) != 1:
            continue
        marker = markers.pop()
        instrument = {"A": "ammeter", "V": "voltmeter"}[marker]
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
