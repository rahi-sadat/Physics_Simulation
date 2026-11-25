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


def recover(image, components, texts, deadline, check=lambda: None, reader=None):
    """Append focused readings for value-less components; return how many were added."""
    targets = missing_values(components)
    if not targets or time.monotonic() >= deadline:
        return 0
    if reader is None:
        from ...core.config import load_config
        from ...core.ocr_hybrid.router import Run, fuse
        from ...core.ocr_hybrid.worker import WorkerAdapter
        from ...core.text import LOCK

        # Printed values are Latin digits and unit symbols: the primary engine
        # alone reads them, without paying for the slower Bangla pass again.
        engine = WorkerAdapter("rapidocr", load_config().get("ocr", {}))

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
    for component in targets:
        check()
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
