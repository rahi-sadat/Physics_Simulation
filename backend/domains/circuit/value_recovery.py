# SPDX-License-Identifier: AGPL-3.0-only
"""Second, focused read for components whose printed value the page OCR missed.

Text detectors are tuned for glyphs of a typical height. Small labels squeezed
against other strokes (a "2 V" under a dashed box edge) can receive no text box at
all on the full page, so the solver would fall back to a prior value. Here only a
component that still has no value is re-read: a window around it is enlarged and
recognized again, and only a reading with an explicit unit that suits that
component is offered back to the normal association step. Nothing is invented: if
the second read finds nothing, the component keeps its missing-value warning.
"""

import logging
import math
import time

import cv2
import numpy as np

from ...core.matching import search_windows
from ...core.value_tokens import component_unit

log = logging.getLogger("circuit_sim.value_recovery")


def missing_values(components):
    return [
        c
        for c in components
        if component_unit(c.type) in {"ohm", "V", "F", "H", "A"}
        and c.value.status not in {"given", "user"}
        and not c.virtual
    ]


def _window(component, shape):
    boxes = search_windows(component, shape)
    if not boxes:
        return None
    x = min(b[0] for b in boxes)
    y = min(b[1] for b in boxes)
    right = max(b[2] for b in boxes)
    bottom = max(b[3] for b in boxes)
    return x, y, right, bottom


def _overlap(a, b):
    ix = max(0, min(a[2], b[2]) - max(a[0], b[0]))
    iy = max(0, min(a[3], b[3]) - max(a[1], b[1]))
    smaller = max(1, min((a[2] - a[0]) * (a[3] - a[1]), (b[2] - b[0]) * (b[3] - b[1])))
    return ix * iy / smaller


def label_windows(component, texts, shape):
    x, y, r, b = component.bbox
    h, w = shape[:2]
    candidates = []
    for item in texts:
        box = item["bbox"]
        a, t, c, d = box
        if c - a < 1.35 * (d - t) or d - t < 5 or not any(ch.isdigit() for ch in item["text"]):
            continue
        if item.get("outcome") == "assigned" and item.get("assigned_to") != component.id:
            continue
        cx, cy = (a + c) / 2, (t + d) / 2
        distance = math.hypot(max(x - cx, 0, cx - r), max(y - cy, 0, cy - b))
        if distance > max(55, r - x, b - y) or (x < cx < r and y < cy < b):
            continue
        a, t, c, d = max(0, int(a) - 2), max(0, int(t) - 2), min(w, int(c) + 2), min(h, int(d) + 2)
        # Clip the adjacent symbol out of the line, keeping the full printed
        # value even when it extends to the edge of the source image.
        orientation = component.orientation_deg % 90
        if min(orientation, 90 - orientation) < 15 and not item.get("ocr_conflict"):
            if cx > r and y < cy < b:
                a = max(a, int(r) + 1)
            elif cx < x and y < cy < b:
                c = min(c, int(x))
            elif cy < y and x < cx < r:
                d = min(d, int(y))
            elif cy > b and x < cx < r:
                t = max(t, int(b) + 1)
        if c > a + 4 and d > t + 4:
            priority = 0 if item.get("ocr_conflict") else 1
            candidates.append(((priority, distance + 0.05 * (c - a)), (a, t, c, d)))
    return [box for _, box in sorted(candidates)[:3]]


def printed_word_windows(image, component, texts, missing=False):
    """Split a merged horizontal OCR line into words aligned with its resistor."""
    if component.type != "resistor" or abs((component.orientation_deg + 90) % 180 - 90) > 18:
        return []
    x, y, r, b = component.bbox
    mid = (x + r) / 2
    size = r - x
    H, W = image.shape[:2]
    words = set()
    for item in texts:
        if item.get("assigned_to") not in (None, component.id):
            continue
        a, t, c, d = item["bbox"]
        if not (a < mid < c and c - a > 1.5 * (d - t) and any(ch.isdigit() for ch in item["text"])):
            continue
        distance = max(y - (t + d) / 2, (t + d) / 2 - b, 0)
        # In R = value, the value is often right of the zigzag midpoint.
        expression = missing and "=" in item["text"] and distance < 0.55 * size
        if 0 < y - (t + d) / 2 < 1.25 * size and t < y:
            d = min(d, y)
        elif 0 < (t + d) / 2 - b < 1.25 * size and d > b:
            t = max(t, b)
        else:
            continue
        a, t, c, d = max(0, int(a)), max(0, int(t)), min(W, math.ceil(c)), min(H, math.ceil(d))
        if d - t < 5 or d - t > 2.0 * size or c - a < 8:
            continue
        gray = cv2.cvtColor(image[t:d, a:c], cv2.COLOR_BGR2GRAY)
        _, mask = cv2.threshold(gray, 0, 255, cv2.THRESH_BINARY_INV + cv2.THRESH_OTSU)
        _, _, stats, _ = cv2.connectedComponentsWithStats(mask)
        glyphs = sorted(
            (int(xx), int(yy), int(w), int(h))
            for xx, yy, w, h, _ in stats[1:]
            if h >= max(5, 0.32 * (d - t)) and w <= 2 * h and h <= 1.5 * size
        )
        groups = []
        for xx, yy, w, h in glyphs:
            if groups:
                left, top, right, bottom = groups[-1]
                if xx - right <= 0.35 * h and abs((bottom + top) / 2 - yy - h / 2) < 0.22 * h:
                    groups[-1] = [left, min(yy, top), max(right, xx + w), max(bottom, yy + h)]
                    continue
            groups.append([xx, yy, xx + w, yy + h])
        if len(groups) < 2:
            continue
        for left, top, right, bottom in groups:
            if (
                abs(a + (left + right) / 2 - mid) <= max(6, size * (0.88 if expression else 0.42))
                and right - left >= bottom - top
            ):
                words.add(
                    (
                        max(0, a + left - 1),
                        max(0, t + top - 2),
                        min(W, a + right + 2),
                        min(H, t + bottom + 2),
                    )
                )

    def distance_to_symbol(box):
        horizontal = abs((box[0] + box[2]) / 2 - mid)
        return horizontal + (max(y - box[3], box[1] - b, 0) if missing else 0)

    return sorted(words, key=distance_to_symbol)


def side_label_windows(image, component):
    """Find printed lines beside vertical parts even when page OCR supplied no box."""
    x, y, r, b = component.bbox
    size = b - y
    if size < 1.25 * (r - x) or size < 8:
        return []
    H, W = image.shape[:2]
    found = []
    for left, right in (
        (max(0, int(x - 2.6 * size)), int(x)),
        (math.ceil(r), min(W, math.ceil(r + 2.6 * size))),
    ):
        top, bottom = max(0, int(y)), min(H, math.ceil(b))
        if right <= left or bottom <= top:
            continue
        gray = cv2.cvtColor(image[top:bottom, left:right], cv2.COLOR_BGR2GRAY)
        ink = cv2.threshold(gray, 0, 255, cv2.THRESH_BINARY_INV | cv2.THRESH_OTSU)[1]
        grouped = cv2.dilate(ink, np.ones((3, max(3, round(size * 0.20))), np.uint8))
        _, _, stats, _ = cv2.connectedComponentsWithStats(grouped)
        for xx, yy, w, h, _ in stats[1:]:
            if w < 1.45 * h or not 5 <= h <= 0.78 * size:
                continue
            box = (
                max(left, left + int(xx) - 2),
                max(top, top + int(yy) - 2),
                min(right, left + int(xx + w) + 2),
                min(bottom, top + int(yy + h) + 2),
            )
            if max(box[0] - r, x - box[2], 0) < size * 0.6:
                found.append(box)
    return sorted(found, key=lambda z: max(z[0] - r, x - z[2], 0))


def diagonal_label_windows(component, shape):
    """Read the short horizontal captions printed directly beside an oblique body."""
    angle = component.orientation_deg % 90
    if component.type != "resistor" or not 16 < angle < 74:
        return []
    x, y, r, b = component.bbox
    h, w = shape[:2]
    size = max(r - x, b - y)
    mid = (x + r) / 2
    left, right = max(0, int(mid - 0.68 * size)), min(w, math.ceil(mid + 0.8 * size))
    return [
        (left, int(b), right, min(h, math.ceil(b + size * 0.74))),
        (left, max(0, int(y - size * 0.74)), right, math.ceil(y)),
    ]


def recover(image, components, texts, deadline, check=lambda: None, reader=None):
    """Append focused readings for value-less components; return how many were added."""
    targets = missing_values(components)
    # A current label beside a resistance can be fused into its digits.
    # Verify assigned, unlabelled readings only when the ink separates them.
    if reader is None:
        for c in components:
            assigned = [
                t
                for t in texts
                if t.get("assigned_to") == c.id
                and t.get("role") == "value"
                and not (t.get("parsed") or {}).get("label")
            ]
            if (
                c.type == "resistor"
                and c.value.status == "given"
                and printed_word_windows(image, c, assigned)
            ):
                targets.append(c)
    if not targets or time.monotonic() >= deadline:
        return 0
    line_reader = None
    if reader is None:
        from ...core.config import load_config
        from ...core.ocr_hybrid.router import Run, fuse
        from ...core.ocr_hybrid.worker import WorkerAdapter
        from ...core.text import LOCK

        # Printed values are Latin digits and unit symbols: the primary engine
        # alone reads them, without paying for the slower Bangla pass again.
        engine = WorkerAdapter("rapidocr", load_config().get("ocr", {}))

        def line_reader(crop, until):
            # Do not kill/reload a warmed worker by starting a native chunk with
            # only a few milliseconds left in a focused retry's allowance.
            if until - time.monotonic() < 0.2:
                return []
            return engine.recognize_line(crop, Run(until, check, {}))

        def reader(crop, until):
            if not LOCK.acquire(timeout=max(0.0, until - time.monotonic())):
                return []
            try:
                return fuse(engine.extract(crop, Run(until, check, {}), None))
            finally:
                LOCK.release()

    from ...core.ocr_hybrid.normalize import parse

    def parse_value(text, context):
        # A focused crop also catches stroke fragments beside the label (dashes of
        # an annotation box read as "-" or "|"): strip them at the edges only.
        value = parse(text, context)
        if value is None:
            trimmed = text.strip().strip("-−–—_|.,:;'\"`~ ")
            if trimmed and trimmed != text.strip():
                value = parse(trimmed, context)
        return value

    added = 0
    h, w = image.shape[:2]
    # Read aligned words first for all targets. A whole-region detector pass
    # on one difficult label can otherwise consume the recovery time budget.
    completed = set()
    if line_reader:
        for component in targets:
            missing = component.value.status != "given"
            windows = printed_word_windows(image, component, texts, missing=missing)
            if missing:
                windows = side_label_windows(image, component) + windows
                windows += diagonal_label_windows(component, image.shape)
            for box in windows:
                if time.monotonic() >= deadline:
                    break
                a, t, c, d = box
                if (
                    c <= a
                    or d <= t
                    or any(
                        old.get("assigned_to") not in (None, component.id)
                        and old.get("role") == "value"
                        and _overlap(box, old["bbox"]) > 0.55
                        for old in texts
                    )
                ):
                    continue
                try:
                    rows = line_reader(image[t:d, a:c], deadline)
                except Exception as exc:
                    log.debug("Word OCR failed: %s", exc)
                    break
                for row in rows:
                    val = parse(row["text"], component.type)
                    if (
                        row["confidence"] < 0.78
                        or not val
                        or val["number"] is None
                        or val["unit"] != component_unit(component.type)
                        or val.get("unit_inferred")
                    ):
                        continue
                    row.update(
                        bbox=list(box),
                        polygon=[[a, t], [c, t], [c, d], [a, d]],
                        source="ocr",
                        ocr_backend="hybrid",
                        component_id=component.id,
                        recovered_for=component.id,
                        provenance=["rapidocr-word"],
                    )
                    row["refines_assigned_value"] = any(
                        old.get("assigned_to") == component.id
                        and old.get("role") == "value"
                        and _overlap(box, old["bbox"]) > 0.8
                        and old["bbox"][2] - old["bbox"][0] > 1.35 * (c - a)
                        for old in texts
                    )
                    texts.append(row)
                    completed.add(component.id)
                    added += 1
                    break
                if component.id in completed:
                    break
    for component in targets:
        if component.id in completed or component.value.status == "given":
            continue
        check()
        remaining = deadline - time.monotonic()
        if remaining <= (0.2 if line_reader is not None else 0.5):
            break
        if line_reader is not None:
            recovered_line = False
            for a, t, c, d in label_windows(component, texts, image.shape):
                if time.monotonic() >= deadline:
                    break
                try:
                    rows = line_reader(image[t:d, a:c], deadline)
                except Exception as exc:
                    log.debug("Focused line OCR failed: %s", exc)
                    break
                for row in rows:
                    val = parse(row["text"], component.type)
                    if (
                        val
                        and val["number"] is not None
                        and val["unit"] == component_unit(component.type)
                        and row["confidence"] >= 0.78
                        and not val.get("internal")
                    ):
                        row.update(
                            bbox=[a, t, c, d],
                            polygon=[[a, t], [c, t], [c, d], [a, d]],
                            ocr_backend="hybrid",
                            source="ocr",
                            recovered_for=component.id,
                            provenance=["rapidocr-line"],
                        )
                        texts.append(row)
                        added += 1
                        recovered_line = True
                        break
                if recovered_line:
                    break
            if recovered_line:
                continue
        remaining = deadline - time.monotonic()
        if remaining <= 0.5:
            break
        window = _window(component, image.shape)
        if window is None:
            continue
        x, y, right, bottom = window
        crop = image[y:bottom, x:right]
        if min(crop.shape[:2]) < 8:
            continue
        # Enlarge so small print reaches the detector's preferred glyph height.
        factor = max(1.5, min(3.0, 360 / max(crop.shape[:2])))
        enlarged = cv2.resize(crop, None, fx=factor, fy=factor, interpolation=cv2.INTER_CUBIC)
        try:
            readings = reader(enlarged, time.monotonic() + min(remaining, 6.0))
        except Exception as exc:  # A failed second read never fails the analysis.
            log.warning("Value recovery read failed: %s", type(exc).__name__)
            continue
        unit = component_unit(component.type)
        for item in readings:
            value = parse_value(item["text"], component.type)
            if (
                not value
                or value.get("number") is None
                or value.get("unit") != unit
                or value.get("unit_inferred")
                or item.get("confidence", 0) < 0.6
            ):
                continue
            box = [
                max(0.0, min(w, x + item["bbox"][0] / factor)),
                max(0.0, min(h, y + item["bbox"][1] / factor)),
                max(0.0, min(w, x + item["bbox"][2] / factor)),
                max(0.0, min(h, y + item["bbox"][3] / factor)),
            ]
            if box[2] - box[0] < 3 or box[3] - box[1] < 3:
                continue
            # Already on the page: the first read found this label, association
            # simply did not give it to this component.
            if any(_overlap(box, t["bbox"]) > 0.5 and t.get("parsed") for t in texts):
                continue
            recovered = {
                key: item[key] for key in ("raw_text", "confidence", "engine") if key in item
            }
            recovered.update(
                text=value["normalized"],
                normalized_text=value["normalized"],
                bbox=box,
                polygon=[[box[0], box[1]], [box[2], box[1]], [box[2], box[3]], [box[0], box[3]]],
                source="ocr",
                rotation=item.get("rotation", 0),
                ocr_backend="hybrid",
                provenance=[f"{item.get('engine', 'ocr')}-focused"],
                ocr_conflict=False,
                wire_overlap=False,
                alternatives=[],
                recovered_for=component.id,
                recovery_scale=round(factor, 2),
            )
            texts.append(recovered)
            added += 1
            if math.isfinite(value["number"]):
                break
    return added
