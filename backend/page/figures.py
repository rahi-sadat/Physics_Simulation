# SPDX-License-Identifier: AGPL-3.0-only
"""Find every diagram on a page and route each one to its physics domain.

1. Layout: an offline document-layout model proposes figures and paragraph
   regions. Drawing structure and component evidence refine the crop; nearby
   labels join it whole. Geometric proposals remain an explicit fallback.
2. Routing: each figure crop is shown to all three domain detectors (circuit,
   mechanics, optics). The domain whose detector finds its own core objects
   with the most confidence wins. Scores are returned so the student can
   switch the domain by hand.
"""

import logging
import math
import os
import threading
from functools import lru_cache
from pathlib import Path

import cv2
import numpy as np

from .circuit_region import circuit_region, printed_circuit_sample


ROOT = Path(__file__).resolve().parents[2]
_lock = threading.RLock()
_models: dict = {}
_model_signatures: dict = {}
log = logging.getLogger(__name__)

# Class weights: core objects decide the domain; generic marks barely count.
WEIGHTS = {
    "circuit": {"resistor": 1.0, "voltage_source": 1.2, "capacitor": 1.0, "switch": 0.8,
                "ammeter": 1.0, "galvanometer": 1.0, "voltmeter": 1.0},
    "optics": {
        "convex_lens": 1.4,
        "concave_lens": 1.4,
        "concave_mirror": 1.4,
        "convex_mirror": 1.4,
        "plane_mirror": 1.1,
        "prism_body": 1.4,
        "object_arrow": 0.45,
        "image_arrow": 0.45,
        "light_source": 0.5,
        "interface": 1.4,
    },
    "mechanics": {
        "block": 1.0,
        "ball": 1.0,
        "bob": 1.1,
        "cart": 1.0,
        "incline": 1.2,
        "pulley": 1.2,
        "spring": 0.9,
        "pivot": 0.7,
        "ceiling": 0.5,
        "rope": 0.45,
        "rod": 0.4,
        "floor": 0.35,
        "wall": 0.35,
        "ground_hatch": 0.35,
        "trajectory_arc": 0.8,
        "arrow_force": 0.15,
        "arrow_velocity": 0.2,
        "angle_mark": 0.15,
        "axis": 0.1,
        "dimension_line": 0.05,
        "text_label": 0.0,
    },
}
LABELS = {
    "circuit": "Electric circuit",
    "optics": "Ray optics",
    "mechanics": "Mechanics",
    "unknown": "Diagram",
}


# The router keeps its own three small detector instances behind its own lock. It does
# not take the shared domain lease, so it neither evicts a domain's model nor gets
# evicted (a cold first predict costs ~10 s).


def _weights(domain):
    from ..core.config import load_config

    cfg = load_config()
    if domain == "circuit":
        return ROOT / os.getenv("CIRCUIT_MODEL", cfg["detector"]["weights"]), cfg["detector"].get(
            "input_size", 640
        )
    if domain == "mechanics":
        mech = cfg.get("mechanics", {})
        return ROOT / mech.get("weights", "models/mechanics.pt"), mech.get("input_size", 960)
    return Path(os.environ.get("OPTICS_MODEL", ROOT / "models/optics.pt")), 960


def _model(domain):
    with _lock:
        path, size = _weights(domain)
        signature = (str(path.resolve()), size, path.stat().st_mtime_ns, path.stat().st_size) if path.is_file() else (str(path.resolve()), size, None, None)
        if domain not in _models or _model_signatures.get(domain) != signature:
            if not path.is_file():
                _models[domain] = None
            else:
                os.environ.setdefault("YOLO_OFFLINE", "true")
                os.environ.setdefault("YOLO_CONFIG_DIR", str(ROOT / ".cache/ultralytics"))
                from ..core.inference import configure_threads

                configure_threads()
                from ultralytics import YOLO

                _models[domain] = (YOLO(str(path)), size)
            _model_signatures[domain] = signature
        return _models[domain]


# ------------------------------------------------------------------ layout


def _ink(gray):
    blur = cv2.GaussianBlur(gray, (3, 3), 0)
    threshold, _ = cv2.threshold(blur, 0, 255, cv2.THRESH_BINARY + cv2.THRESH_OTSU)
    threshold = min(float(threshold), 200.0)
    ink = (blur < threshold).astype(np.uint8)
    # Photos: also catch faint pencil strokes against uneven paper.
    adaptive = cv2.adaptiveThreshold(
        blur, 1, cv2.ADAPTIVE_THRESH_MEAN_C, cv2.THRESH_BINARY_INV, 31, 15
    )
    return cv2.bitwise_or(ink, adaptive)


@lru_cache(maxsize=2)
def _page_text_engine(detector, modified, threads):
    from rapidocr import RapidOCR, EngineType

    # A dedicated detection-only instance avoids shared OCR flags and does not
    # require a recognizer/classifier (or download their default models).
    return RapidOCR(params={
        "Det.model_path": detector,
        "Det.engine_type": EngineType.ONNXRUNTIME,
        "Global.use_cls": False,
        "Global.use_rec": False,
        "Global.log_level": "warning",
        "EngineConfig.onnxruntime.intra_op_num_threads": threads,
        "EngineConfig.onnxruntime.inter_op_num_threads": 1,
        "EngineConfig.onnxruntime.use_cuda": False,
        "EngineConfig.onnxruntime.use_dml": False,
    })


def text_boxes(image):
    """Printed text regions [x0, y0, x1, y1] from the local text detector ([] if unavailable).

    Detection only, no recognition: it tells words (in any script) apart from strokes.
    """
    try:
        from ..core.config import load_config, resolve_path
        from ..core.inference import thread_count

        settings = load_config().get("ocr", {}).get("rapidocr", {})
        detector = resolve_path(settings.get("detector", "models/ocr/rapidocr/PP-OCRv6_det_small.onnx"))
        if not detector.is_file():
            log.warning("Page text detection unavailable: %s", detector)
            return []
        engine = _page_text_engine(str(detector), detector.stat().st_mtime_ns, thread_count())
        factor = min(2.0, 1450 / max(image.shape[:2]))
        resized = cv2.resize(image, None, fx=factor, fy=factor, interpolation=cv2.INTER_LINEAR)
        found = engine(resized, use_det=True, use_cls=False, use_rec=False)
        polygons = getattr(found, "boxes", None)
        boxes = []
        for polygon in polygons if polygons is not None else []:
            points = np.asarray(polygon, dtype=float).reshape(-1, 2) / factor
            x0, y0 = points.min(axis=0)
            x1, y1 = points.max(axis=0)
            if x1 - x0 >= 3 and y1 - y0 >= 3:
                boxes.append([float(x0), float(y0), float(x1), float(y1)])
        return boxes
    except Exception:
        log.exception("Page text detection failed; crop refinement has reduced text evidence")
        return []


def _covered(box, regions, pad=4):
    """Fraction of box's area inside the union of regions (each padded slightly)."""
    x0, y0, x1, y1 = [int(v) for v in box]
    if x1 <= x0 or y1 <= y0 or not regions:
        return 0.0
    canvas = np.zeros((y1 - y0 + 1, x1 - x0 + 1), np.uint8)
    for a, b, c, d in regions:
        a, b = int(a - pad - x0), int(b - pad - y0)
        c, d = int(c + pad - x0), int(d + pad - y0)
        if c < 0 or d < 0 or a > x1 - x0 or b > y1 - y0:
            continue
        canvas[max(0, b) : max(0, d) + 1, max(0, a) : max(0, c) + 1] = 1
    return float(canvas.mean())


def layout(image, texts=None):
    """Return candidate figure boxes [x0, y0, x1, y1] in page pixels.

    ``texts`` are detected text regions. Printed words never seed a figure (a Bangla
    word is one connected stroke along its headline and would otherwise look like a
    long wire), and a label beside a figure is taken into the figure whole.
    """
    h, w = image.shape[:2]
    side = min(w, h)
    texts = list(texts or [])
    gray = cv2.cvtColor(image, cv2.COLOR_BGR2GRAY)
    ink = _ink(gray)
    count, labels, stats, centers = cv2.connectedComponentsWithStats(ink, connectivity=8)
    if count <= 1:
        return [[0, 0, w, h]]
    bw, bh = stats[1:, cv2.CC_STAT_WIDTH], stats[1:, cv2.CC_STAT_HEIGHT]
    area = stats[1:, cv2.CC_STAT_AREA]
    longest = np.maximum(bw, bh)
    # Page borders/scanner edges: components that hug the frame are not figures.
    touches = (
        (stats[1:, 0] <= 1)
        | (stats[1:, 1] <= 1)
        | (stats[1:, 0] + bw >= w - 1)
        | (stats[1:, 1] + bh >= h - 1)
    ) & (longest > 0.6 * side)
    seed = (longest >= 0.075 * side) & (area >= 0.02 * side) & ~touches
    if texts:
        for index in np.flatnonzero(seed):
            x, y, ww, hh = stats[index + 1, :4]
            if _covered((x, y, x + ww, y + hh), texts) >= 0.8:
                seed[index] = False
    seeds = np.flatnonzero(seed) + 1
    if not len(seeds):
        return [[0, 0, w, h]]
    mask = np.isin(labels, seeds).astype(np.uint8) * 255
    reach = max(9, int(0.035 * side))
    grown = cv2.dilate(mask, cv2.getStructuringElement(cv2.MORPH_RECT, (reach, reach)))
    n, _, cstats, _ = cv2.connectedComponentsWithStats(grown, connectivity=8)
    boxes = []
    for i in range(1, n):
        x, y, bw_, bh_ = cstats[i, :4]
        boxes.append([x + reach // 2, y + reach // 2, x + bw_ - reach // 2, y + bh_ - reach // 2])
    # Attach labels: small components whose centre lies within a margin of a figure.
    margin = int(0.045 * side)
    small = np.flatnonzero(~seed & ~touches & (area >= 4)) + 1
    for box in boxes:
        x0, y0, x1, y1 = box
        ex = (x0 - margin, y0 - margin, x1 + margin, y1 + margin)
        cx, cy = centers[small, 0], centers[small, 1]
        inside = (cx >= ex[0]) & (cx <= ex[2]) & (cy >= ex[1]) & (cy <= ex[3])
        if inside.any():
            s = stats[small[inside]]
            box[0] = max(ex[0], min(x0, int(s[:, 0].min())))
            box[1] = max(ex[1], min(y0, int(s[:, 1].min())))
            box[2] = min(ex[2], max(x1, int((s[:, 0] + s[:, 2]).max())))
            box[3] = min(ex[3], max(y1, int((s[:, 1] + s[:, 3]).max())))
        # A short label can be immediately above or below a part. Measure the
        # distance to its nearest edge, not its center (which is a font height away).
        top, bottom = box[1], box[3]
        for a, b, c, d in texts:
            if not box[0] <= (a+c)/2 <= box[2] or c-a > 0.34*(box[2]-box[0]):
                continue
            if max(top-d, b-bottom, 0) <= margin and d-b <= 0.18*(bottom-top):
                box[1], box[3] = min(box[1], int(b)), max(box[3], int(np.ceil(d)))
        # A value label printed beside the drawing ("24 V", "C = 2 µF") belongs to it
        # whole: cutting it mid-word turns "24 V" into "4 V" or "V". Only words level
        # with the figure qualify, so a title above or a caption below stays outside.
        reach_side = max(margin * 2, int(0.03 * w))
        for _ in range(3):
            grown = False
            x0, y0, x1, y1 = box
            width = max(1, x1 - x0)
            for a, b, c, d in texts:
                cy = (b + d) / 2
                if not y0 <= cy <= y1:
                    continue
                gap = max(a - x1, x0 - c, 0)
                if gap > reach_side or c - a > 0.6 * width:
                    continue
                if a < box[0] and box[0] - a <= 0.45 * width:
                    box[0], grown = int(a), True
                if c > box[2] and c - box[2] <= 0.45 * width:
                    box[2], grown = int(np.ceil(c)), True
                box[1] = min(box[1], int(b)) if box[1] - b <= margin else box[1]
                box[3] = max(box[3], int(np.ceil(d))) if d - box[3] <= margin else box[3]
            if not grown:
                break
    boxes = _merge(boxes, gap=int(0.015 * side))
    pad = int(0.02 * side)
    out = []
    for x0, y0, x1, y1 in boxes:
        x0, y0 = max(0, x0 - pad), max(0, y0 - pad)
        x1, y1 = min(w, x1 + pad), min(h, y1 + pad)
        if min(x1 - x0, y1 - y0) < max(60, 0.12 * side):
            continue
        out.append([int(x0), int(y0), int(x1), int(y1)])
    if not out:
        return [[0, 0, w, h]]
    # One figure filling the image: the student uploaded a single diagram.
    if len(out) == 1 and (out[0][2] - out[0][0]) * (out[0][3] - out[0][1]) > 0.55 * w * h:
        return [[0, 0, w, h]]
    out.sort(key=lambda b: (round(b[1] / (0.2 * h)), b[0]))
    return out


def _merge(boxes, gap):
    boxes = [list(b) for b in boxes]
    changed = True
    while changed:
        changed = False
        for i in range(len(boxes)):
            for j in range(i + 1, len(boxes)):
                a, b = boxes[i], boxes[j]
                if (
                    a[0] - gap <= b[2]
                    and b[0] - gap <= a[2]
                    and a[1] - gap <= b[3]
                    and b[1] - gap <= a[3]
                ):
                    boxes[i] = [min(a[0], b[0]), min(a[1], b[1]), max(a[2], b[2]), max(a[3], b[3])]
                    del boxes[j]
                    changed = True
                    break
            if changed:
                break
    return boxes


# ------------------------------------------------------------------ routing


def _detect(domain, crop):
    entry = _model(domain)
    if entry is None:
        return []
    model, size = entry
    result = model.predict(crop, imgsz=size, conf=0.25, device="cpu", verbose=False, save=False)[0]
    rows = []
    for box, cls, conf in zip(
        result.boxes.xyxy.tolist(), result.boxes.cls.tolist(), result.boxes.conf.tolist()
    ):
        rows.append({"kind": result.names[int(cls)], "confidence": float(conf), "bbox": box})
    return rows


# Circuit detections that sit on another domain's printed structure are explained
# away: hatched lens shading and ceiling/ground hatching look like resistor zig-zags,
# and long rays crossing a dashed normal look like open switches.
_EXPLAINS = {
    "optics": {"convex_lens", "concave_lens", "concave_mirror", "convex_mirror",
               "plane_mirror", "prism_body"},
    # Compact structures only: wires are often seen as ropes, inclines or floors.
    "mechanics": {"ceiling", "ground_hatch", "pulley", "bob", "block", "pivot", "trajectory_arc"},
}

# Printed words are the strongest cue a textbook gives. Weights per match; patterns
# are matched against the lower-cased OCR text of the figure.
_KEYWORDS = {
    "optics": [
        (r"\blens", 1.2), (r"\bmirror", 1.2), (r"\bprism", 1.2), (r"refract", 1.2),
        (r"reflect", 1.0), (r"incident", 1.0), (r"emergent", 1.0), (r"\bray", 0.8),
        (r"\bnormal\b", 0.5), (r"focus|focal", 1.0), (r"\bimage\b", 0.7),
        (r"\bobject\b", 0.5), (r"\b2\s*f\b", 0.8), (r"\bf\s*=", 0.6), (r"\bf['′’]", 0.6),
        (r"\bn\s*[12₁₂]\b", 0.6), (r"\bglass\b", 0.6), (r"\bair\b", 0.4),
        (r"critical angle|total internal", 1.2), (r"virtual|real image", 0.8),
        (r"লেন্স|দর্পণ|প্রিজম|রশ্মি|প্রতিসরণ|প্রতিফলন|আপতিত|অভিলম্ব|ফোকাস|বিম্ব", 1.2),
    ],
    "mechanics": [
        (r"pendulum", 1.4), (r"\bbob\b", 1.0), (r"pulley", 1.4), (r"inclin", 1.2),
        (r"friction", 1.0), (r"\bblock\b", 0.8), (r"\bmass\b", 0.6),
        # "5kg" and "m=5 kg": a number glued to its unit has no word break before it.
        (r"(?:\b|\d)kg\b", 0.8), (r"\bm\s*=\s*\d", 0.6),
        (r"\bmg\b", 1.0), (r"tension", 1.0), (r"projectile|trajectory|launch", 1.2),
        (r"velocity|m/s", 0.8), (r"\bspring\b", 0.6), (r"\bwedge\b", 1.0),
        (r"\brough\b|\bsmooth\b", 0.6), (r"\bstring\b|\brope\b", 0.6), (r"\bcliff\b", 0.8),
        (r"ঘর্ষণ|দোলক|কপিকল|ঢাল|ভর|বেগ|নততল|আনত", 1.2),
    ],
    "circuit": [
        (r"\bohm|Ω|ω", 1.2), (r"resistor|resistance", 1.2), (r"battery|\bcell\b", 1.0),
        (r"\bswitch\b", 0.6), (r"\bvolt|\bampere|\bamp\b", 0.8), (r"circuit", 1.2),
        (r"\bemf\b|e\.m\.f", 1.0), (r"\br\s*[1-9₁-₉]\b", 0.6), (r"\b\d+(?:\.\d+)?\s*v\b", 0.6),
        (r"\b\d+(?:\.\d+)?\s*(?:m)?a\b", 0.4), (r"রোধ|তড়িৎ|বর্তনী|কোষ", 1.2),
    ],
}


def _inside(a, b):
    """Fraction of box a's area that lies inside box b."""
    ix = max(0.0, min(a[2], b[2]) - max(a[0], b[0]))
    iy = max(0.0, min(a[3], b[3]) - max(a[1], b[1]))
    area = max(1e-6, (a[2] - a[0]) * (a[3] - a[1]))
    return ix * iy / area


def _explain_away(found):
    anchors = [
        d["bbox"]
        for domain, kinds in _EXPLAINS.items()
        for d in found.get(domain, [])
        # A loose arc can span a whole circuit loop; only a confident one explains.
        if d["kind"] in kinds and d["confidence"] >= (0.7 if d["kind"] == "trajectory_arc" else 0.5)
    ]
    if anchors:
        found["circuit"] = [
            d for d in found.get("circuit", [])
            if not any(_inside(d["bbox"], a) >= 0.5 for a in anchors)
        ]
    return found


def _text_cues(crop):
    """Keyword score per domain from the figure's printed words ({} if OCR is unavailable)."""
    import re

    try:
        from ..domains.optics.analysis import read_text

        rows = read_text(crop)
    except Exception:
        log.exception("Figure routing OCR failed; using detector and geometry evidence")
        return {}, ""
    text = " ".join(r["text"] for r in rows if r.get("confidence", 1) >= 0.5).lower()
    cues = {}
    for domain, patterns in _KEYWORDS.items():
        cues[domain] = round(min(3.0, sum(w for pat, w in patterns if re.search(pat, text))), 2)
    return cues, text


def _score(domain, dets):
    weights = WEIGHTS[domain]
    total, core = 0.0, 0
    by_kind = {}
    for d in dets:
        by_kind.setdefault(d["kind"], []).append(d["confidence"])
    for kind, confidences in by_kind.items():
        weight = weights.get(kind, 0.2)
        confidences.sort(reverse=True)
        # This is domain evidence, not a census. Repeated false positives at
        # focal dots or graph-paper intersections cannot vote a real lens out.
        total += weight * sum(c*k for c, k in zip(confidences, (1., .25, .1)))
        core += weight >= 0.9 and confidences[0] >= 0.4
    if domain == "circuit" and len([d for d in dets if d["confidence"] >= 0.4]) < 2:
        total *= 0.45  # a lone zig-zag is usually a spring, not a circuit
    if core == 0:
        total *= 0.5
    return total


def route(crop, use_text=True, *, context=""):
    """Score a figure crop against every domain detector (and its printed words)."""
    from ..domains.circuit.printed_symbols import outlined_symbols, wired_dot
    from ..domains.circuit.detect import resolve_boxes
    from ..domains.optics.recognition import interface_detection, recover_optics

    raw = {domain: _detect(domain, crop) for domain in WEIGHTS}
    raw["optics"] = recover_optics(crop, raw["optics"])
    found = _explain_away(raw)
    # An empty rectangle with two opposed, continuous leads is an IEC resistor.
    # Preserve this evidence even when the mechanics detector also calls it a block.
    outlines = outlined_symbols(crop)
    boxes, _, _ = resolve_boxes(
        crop, [(d["kind"], d["confidence"], d["bbox"]) for d in found["circuit"]], outlines
    )
    found["circuit"] = [
        {"kind": name, "confidence": conf, "bbox": box} for name, conf, box in boxes
    ]
    rectangles = any(kind == "resistor" for kind, _, _ in outlines)
    if rectangles or any(
        name in {"voltage_source", "capacitor", "ammeter"} for name, _, _ in boxes
    ):
        found["mechanics"] = [
            d for d in found["mechanics"] if d["kind"] != "ball" or not wired_dot(crop, d["bbox"])
        ]
    scores = {domain: _score(domain, found[domain]) for domain in WEIGHTS}
    # Object confidences from separately trained models are not calibrated domain
    # probabilities. Even a high false score must be checked against the print.
    cues, text = {}, ""
    if use_text:
        cues, text = _text_cues(crop)
        if context:
            import re

            text = context + " " + text
            cues = {domain: round(min(3., sum(weight for pattern, weight in patterns
                                             if re.search(pattern, text))), 2)
                    for domain, patterns in _KEYWORDS.items()}
        for domain, cue in cues.items():
            scores[domain] += 0.8 * cue
    optical_bodies = [d for d in found["optics"] if d["kind"] in _EXPLAINS["optics"]]
    if not optical_bodies and max(cues.get("circuit", 0), cues.get("mechanics", 0)) < 1.0:
        interface = interface_detection(crop, text)
        if interface:
            found["optics"].append(interface)
            scores["optics"] += WEIGHTS["optics"]["interface"] * interface["confidence"]
            optical_bodies.append(interface)
    # Focal dots and light-ray arrowheads can be reported as balls, switches or
    # resistors. Corroborated optical structure explains those rival detections;
    # repeated guesses must not outweigh an actual lens and optical labels.
    corroborated_optics = optical_bodies and (
        cues.get("optics", 0) >= 1.2 or any(d.get("source") for d in optical_bodies)
    )
    if corroborated_optics or cues.get("optics", 0) >= 2.0:
        for rival in ("circuit", "mechanics"):
            if cues.get(rival, 0) < .6:
                scores[rival] *= .3
    scores = {k: round(v, 3) for k, v in scores.items()}
    best = max(scores, key=scores.get)
    ranked = sorted(scores.values(), reverse=True)
    margin = ranked[0] - (ranked[1] if len(ranked) > 1 else 0)
    domain = best if scores[best] >= 0.45 else "unknown"
    confidence = 0.0 if domain == "unknown" else min(1.0, 0.35 + 0.5 * margin / max(scores[best], 1e-6))
    kinds = {}
    for d in found.get(domain, []):
        if WEIGHTS.get(domain, {}).get(d["kind"], 0) >= 0.4:
            kinds[d["kind"]] = kinds.get(d["kind"], 0) + 1
    return {
        "domain": domain,
        "label": LABELS[domain],
        "confidence": round(confidence, 3),
        "scores": scores,
        "text_cues": cues,
        "text_evidence": text,
        "objects": kinds,
        "detections": found.get(domain, []),
    }


def _drawing_ink(image, box, texts):
    """Require geometric ink independent of OCR words and page margins."""
    x, y, r, b = box
    gray = cv2.cvtColor(image[y:b, x:r], cv2.COLOR_BGR2GRAY)
    ink = _ink(gray)
    for left, top, right, bottom in texts:
        cv2.rectangle(ink, (int(left - x), int(top - y)), (int(right - x), int(bottom - y)), 0, -1)
    _, labels, stats, _ = cv2.connectedComponentsWithStats(ink)
    length = max(13, min(65, min(gray.shape) * 0.16))
    # A wire corner, arc, lens or closed body spans two axes. Isolated scan
    # edges and repeated word-sized marks do not establish a diagram.
    for index, (left, top, w, h, area) in enumerate(stats[1:], 1):
        if max(w, h) < length or min(w, h) < max(5, 0.22 * length):
            continue
        if (
            left <= 1 or top <= 1 or left + w >= ink.shape[1] - 1 or top + h >= ink.shape[0] - 1
        ) and max(w, h) > 0.8 * max(ink.shape):
            pad = max(2, int(min(w, h) * 0.07))
            interior = labels[top + pad : top + h - pad, left + pad : left + w - pad]
            if np.count_nonzero(interior == index) < 0.12 * area:
                continue
        if w > 4 * h and area > 0.55 * w * h:
            continue
        if min(w, h) >= 0.60 * length or max(w, h) >= 2.2 * length:
            return True
    return False


def _include_adjacent_values(box, texts, shape):
    x, y, r, b = box
    width, height = r - x, b - y
    out = list(box)
    for left, top, right, bottom in texts:
        tw, th = right - left, bottom - top
        if tw > 0.40 * width or th > 0.16 * height or tw > 10 * max(1, th):
            continue
        dx, dy = max(0, x - right, left - r), max(0, y - bottom, top - b)
        if dx > max(th, 0.065 * width) or dy > max(th, 0.075 * height) or (dx and dy):
            continue
        if max(x - left, right - r) > 0.16 * width or max(y - top, bottom - b) > 0.12 * height:
            continue
        out = [
            min(out[0], int(left) - 2),
            min(out[1], int(top) - 2),
            max(out[2], math.ceil(right) + 2),
            max(out[3], math.ceil(bottom) + 2),
        ]
    return max(0, out[0]), max(0, out[1]), min(shape[1], out[2]), min(shape[0], out[3])


def _find_legacy_figures(page, check=lambda: None):
    """Figures in full-page coordinates. Layout and routing run on a <=1800 px copy."""
    H, W = page.shape[:2]
    k = min(1.0, 1800 / max(H, W))
    image = cv2.resize(page, None, fx=k, fy=k, interpolation=cv2.INTER_AREA) if k < 1 else page
    h, w = image.shape[:2]
    figures = []
    with _lock:
        texts = text_boxes(image)
        page_arcs = None
        for i, (x0, y0, x1, y1) in enumerate(layout(image, texts)):
            check()
            if not _drawing_ink(image, (x0, y0, x1, y1), texts):
                continue
            routed = route(image[y0:y1, x0:x1])
            if routed["domain"] == "circuit":
                refined = circuit_region(image, (x0, y0, x1, y1))
                if refined is not None:
                    refined = _include_adjacent_values(refined, texts, image.shape)
                    a, t, c, d = refined
                    # Route at the same print scale used by the circuit reader.
                    original = page[int(t / k) : round(d / k), int(a / k) : round(c / k)]
                    sample = printed_circuit_sample(original, H)
                    confirmed = route(sample)
                    if confirmed["domain"] == "circuit" and len(confirmed["detections"]) >= 2:
                        sx, sy = (c - a) / sample.shape[1], (d - t) / sample.shape[0]
                        for detection in confirmed["detections"]:
                            detection["bbox"] = [
                                v * s for v, s in zip(detection["bbox"], (sx, sy, sx, sy))
                            ]
                        confirmed["printed_circuit_crop"] = True
                        routed = confirmed
                        x0, y0, x1, y1 = refined
            if (
                routed["domain"] == "mechanics"
                and not ({"pivot", "rope", "rod", "bob"} & routed["objects"].keys())
                and (x0, y0, x1, y1) != (0, 0, w, h)
            ):
                for arc in (
                    d["bbox"] for d in routed["detections"] if d["kind"] == "trajectory_arc"
                ):
                    a, b, c, d = arc
                    if min(a, b, x1 - x0 - c, y1 - y0 - d) > 0.035 * min(x1 - x0, y1 - y0):
                        continue
                    if page_arcs is None:
                        page_arcs = [
                            row["bbox"]
                            for row in _detect("mechanics", image)
                            if row["kind"] == "trajectory_arc"
                        ]
                    observed = [a + x0, b + y0, c + x0, d + y0]
                    match = max(page_arcs, key=lambda box: _inside(observed, box), default=None)
                    if (
                        match
                        and _inside(observed, match) > 0.65
                        and _inside(match, [x0, y0, x1, y1]) < 0.98
                    ):
                        pad = int(0.035 * min(w, h))
                        x0, y0 = (
                            max(0, min(x0, int(match[0]) - pad)),
                            max(0, min(y0, int(match[1]) - pad)),
                        )
                        x1, y1 = (
                            min(w, max(x1, int(match[2]) + pad)),
                            min(h, max(y1, int(match[3]) + pad)),
                        )
                        routed = route(image[y0:y1, x0:x1])
                        break
            if routed["domain"] == "circuit" and not routed.get("printed_circuit_crop"):
                a, t, c, d = _include_adjacent_values((x0, y0, x1, y1), texts, image.shape)
                for detection in routed["detections"]:
                    detection["bbox"] = [
                        v + s for v, s in zip(detection["bbox"], (x0 - a, y0 - t, x0 - a, y0 - t))
                    ]
                x0,y0,x1,y1 = a,t,c,d
            figures.append({"id": f"f{i + 1}", "bbox": [x0, y0, x1, y1], **routed})
    if any(f["domain"] != "unknown" for f in figures):
        figures = [
            f
            for f in figures
            if f["domain"] != "unknown" or not _page_furniture(image, f["bbox"], texts)
        ]
    # A page whose split produced only unrecognised parts: try the whole page once.
    if len(figures) > 1 and all(f["domain"] == "unknown" for f in figures):
        with _lock:
            routed = route(image)
        if routed["domain"] != "unknown":
            figures = [{"id": "f1", "bbox": [0, 0, w, h], **routed}]
    for f in figures:
        x0, y0, x1, y1 = f["bbox"]
        f["bbox"] = [
            int(x0 / k),
            int(y0 / k),
            min(W, int(round(x1 / k))),
            min(H, int(round(y1 / k))),
        ]
        for d in f["detections"]:
            d["bbox"] = [v / k for v in d["bbox"]]
    return figures


def _page_furniture(image, box, texts):
    """Suppress a text run or an isolated page edge beside a recognized diagram."""
    x, y, r, b = box
    gray = cv2.cvtColor(image[y:b, x:r], cv2.COLOR_BGR2GRAY)
    ink = cv2.Canny(gray, 65, 150)
    before = cv2.countNonZero(ink)
    for a, t, c, d in texts:
        cv2.rectangle(
            ink, (int(a - x) - 4, int(t - y) - 4), (int(c - x) + 4, int(d - y) + 4), 0, -1
        )
    remaining = cv2.countNonZero(ink)
    if before and remaining < 0.28 * before:
        return True
    # Chapter dividers are often printed as a dark bar with a stippled end.
    # Ignore this furniture only when it accounts for the remaining long ink.
    dark = cv2.threshold(gray, 0, 255, cv2.THRESH_BINARY_INV | cv2.THRESH_OTSU)[1]
    _, _, st, _ = cv2.connectedComponentsWithStats(
        cv2.morphologyEx(dark, cv2.MORPH_CLOSE, np.ones((3, 3), np.uint8))
    )
    bars = [
        (a, t, ww, hh)
        for a, t, ww, hh, area in st[1:]
        if ww >= 0.50 * gray.shape[1] and ww > 4 * hh and area >= 0.58 * ww * hh
    ]
    if bars:
        residual = ink.copy()
        for a, t, ww, hh in bars:
            cv2.rectangle(
                residual, (max(0, a - ww // 5), max(0, t - 4)), (a + ww + 5, t + hh + 4), 0, -1
            )
        _, _, rest, _ = cv2.connectedComponentsWithStats(residual)
        if not any(
            ww > 0.26 * gray.shape[1] and hh > 0.10 * gray.shape[0] for _, _, ww, hh, _ in rest[1:]
        ):
            return True
    h, w = image.shape[:2]
    # Some scripts join letters along a headline. Repeated word-sized components
    # in shallow rows still identify prose when OCR misses the tilted line.
    _, _, stats, _ = cv2.connectedComponentsWithStats(cv2.dilate(ink, np.ones((3, 3), np.uint8)))
    parts = [s for s in stats[1:] if s[4] > 18]
    if (
        r - x > 2.5 * (b - y)
        and len(parts) >= 7
        and max(s[2] for s in parts) < 0.29 * (r - x)
        and max(s[3] for s in parts) < 0.38 * (b - y)
    ):
        return True
    if sum((x == 0, y == 0, r == w, b == h)) >= 2 and remaining < 0.012 * ink.size:
        return True
    if min(x, y, w - r, h - b) > 1 or (r - x) < 2 * (b - y):
        return False
    segments = cv2.HoughLinesP(
        ink, 1, np.pi / 180, 24, minLineLength=max(24, 0.25 * (b - y)), maxLineGap=5
    )
    if segments is None:
        return True
    angles = [math.atan2(v - u, c - a) for a, u, c, v in segments[:, 0]]
    return abs(np.mean(np.exp(2j*np.array(angles)))) > .84


def _locate_figures(page, check=lambda: None, *, layout_backend=None):
    """Locate complete figures first; classify physics domains only after that.

    An empty layout pass does not force a whole-page box. A verified optical
    body and its printed object can establish a single uploaded diagram even
    when the document model mistakes all of its artwork for background.
    ``layout_backend='legacy'`` retains a reproducible before/after comparison.
    """
    from ..core.config import load_config
    from .crop_refinement import CropRefiner, area, clip, distance, intersection, suppress_duplicates, union
    from .layout_detector import detect_page_layout
    from ..domains.optics.recognition import complete_optics_box

    settings = load_config().get("page_layout", {})
    backend = layout_backend or settings.get("backend", "auto")
    if backend not in {"auto", "model", "legacy"}:
        raise ValueError("page_layout.backend must be auto, model or legacy")
    if backend == "legacy":
        return _find_legacy_figures(page, check)
    height, width = page.shape[:2]
    scale = min(1., 1800 / max(height, width))
    image = cv2.resize(page, None, fx=scale, fy=scale, interpolation=cv2.INTER_AREA) if scale < 1 else page
    check()
    analysis = detect_page_layout(image, settings, check)
    if not analysis.available:
        if backend == "model":
            raise RuntimeError(analysis.warning)
        log.warning("%s; falling back to geometric page detection", analysis.warning)
        result = _find_legacy_figures(page, check)
        for row in result:
            row.update(layout_source="geometric_fallback", figure_confidence=None,
                       layout_warning=analysis.warning)
        return result
    candidates = suppress_duplicates(analysis.figures(float(settings.get("confidence", .40))))
    optical_layout_recovery = False
    if not candidates:
        from ..domains.optics.recognition import recover_optics
        from .layout_detector import Region

        observed = recover_optics(image, [])
        if not (any(d["kind"] in {"convex_lens", "concave_lens"} for d in observed)
                and any(d["kind"] == "object_arrow" for d in observed)):
            return []
        candidates = [Region("figure", .82, (0, 0, image.shape[1], image.shape[0]))]
        optical_layout_recovery = True
    with _lock:
        check()
        texts = text_boxes(image)
        refiner = CropRefiner(image, texts, analysis.regions)
        bases = [clip(r.bbox, image.shape) for r in candidates]
        figures = []
        for index, candidate in enumerate(candidates):
            check()
            others = bases[:index] + bases[index + 1:]
            context = clip(candidate.bbox, image.shape, pad=max(3, .20 * refiner.font))
            cx, cy, cr, cb = context
            routed = route(image[cy:cb, cx:cr])
            anchors = [[v + offset for v, offset in zip(d["bbox"], (cx, cy, cx, cy))]
                       for d in routed["detections"]
                       if d["confidence"] >= .45 and (
                           WEIGHTS.get(routed["domain"], {}).get(d["kind"], 0) >= .9
                           or routed["domain"] == "optics" and d["kind"] in {"object_arrow", "image_arrow"}
                       )]
            anchors = [a for a in anchors if not refiner.is_paragraph(a, candidate.bbox, layout_only=True)]
            base = refiner.initial_box(candidate, anchors=anchors)
            if routed["domain"] == "optics":
                base = complete_optics_box(image, base, anchors=anchors, competitors=others)
            if routed["domain"] == "circuit":
                # Shaded exercise frames can be proposed as one image. The
                # existing wire-network isolator supplies a tighter boundary;
                # nearby observed parts and whole value labels protect it.
                network = circuit_region(image, tuple(base))
                supported = network is not None and sum(
                    intersection(a, network) / max(1, area(a)) >= .5 for a in anchors
                ) >= min(2, max(1, len(anchors)))
                if supported:
                    nearby = [a for a in anchors if distance(a, network) <= 2 * refiner.font]
                    base = clip(union([network] + nearby), image.shape)
            box = refiner.include_labels(base, competitors=others, anchors=anchors)
            x, y, r, b = box
            if min(r - x, b - y) < 12:
                continue
            # Presence is independent of the domain router and its OCR keywords.
            if not _drawing_ink(image, box, texts) and not anchors:
                continue
            geometric_support = refiner.has_structure(base)
            if _page_furniture(image, box, texts) and not geometric_support and not anchors:
                continue
            if not geometric_support and any(intersection(box, bar) > .2 * area(box) for bar in refiner.bars):
                continue
            if routed["domain"] == "unknown" and candidate.confidence < .65:
                continue
            if intersection(box, context) < .90 * area(context):
                evidence = routed.get("text_evidence", "")
                routed = route(image[y:b, x:r], context=evidence) if evidence else route(image[y:b, x:r])
            else:
                for det in routed["detections"]:
                    det["bbox"] = [v + off for v, off in zip(det["bbox"], (cx-x, cy-y, cx-x, cy-y))]
            if routed["domain"] == "circuit" and height >= 900 and height > 1.12 * width:
                original = page[math.floor(y / scale):math.ceil(b / scale),
                                math.floor(x / scale):math.ceil(r / scale)]
                sample = printed_circuit_sample(original, height)
                confirmed = route(sample)
                if confirmed["domain"] == "circuit" and len(confirmed["detections"]) >= 2:
                    sx, sy = (r - x) / sample.shape[1], (b - y) / sample.shape[0]
                    for det in confirmed["detections"]:
                        det["bbox"] = [v * s for v, s in zip(det["bbox"], (sx, sy, sx, sy))]
                    routed = confirmed
                    routed["printed_circuit_crop"] = True
            # Overlapping image/chart or whole-exercise predictions must not
            # produce a second box for a figure already found more confidently.
            if any(intersection((x, y, r, b), f["bbox"]) / min(area((x, y, r, b)), area(f["bbox"])) > .85
                   for f in figures):
                continue
            figures.append({"bbox": [x, y, r, b], **routed,
                            "figure_confidence": round(candidate.confidence, 3),
                            "layout_source": "optical_geometry" if optical_layout_recovery else analysis.source})
    figures.sort(key=lambda f: (round(f["bbox"][1] / max(1, .05 * image.shape[0])), f["bbox"][0]))
    for index, figure in enumerate(figures, 1):
        figure["id"] = f"f{index}"
        x, y, r, b = figure["bbox"]
        figure["bbox"] = [math.floor(x / scale), math.floor(y / scale),
                          min(width, math.ceil(r / scale)), min(height, math.ceil(b / scale))]
        for det in figure["detections"]:
            det["bbox"] = [v / scale for v in det["bbox"]]
    return figures

def find_figures(page, check=lambda: None, *, layout_backend=None):
    from collections import Counter
    from .suitability import pictorial_region, split_networks

    accepted = []
    for figure in _locate_figures(page, check, layout_backend=layout_backend):
        x, y, r, b = figure["bbox"]
        crop = page[y:b, x:r]
        domain = figure.get("domain", "unknown")
        objects = figure.get("objects", {})
        detections = figure.get("detections", [])
        if pictorial_region(crop):
            # Preserve shaded schematics with evidence of a physical arrangement.
            circuit = domain == "circuit" and "voltage_source" in objects and len(objects) > 1
            optic = domain == "optics" and any(
                k in objects for k in ("object_arrow", "image_arrow", "light_source")
            )
            if not (circuit or optic or domain == "mechanics"):
                continue
        pieces = split_networks(crop, detections, domain) if domain != "unknown" else []
        if pieces:
            for (a, t, c, d), group in pieces:
                parts = []
                for i in group:
                    part = detections[i]
                    box = [v - off for v, off in zip(part["bbox"], (a, t, a, t))]
                    parts.append({**part, "bbox": box})
                accepted.append(
                    {
                        **figure,
                        "bbox": [x + a, y + t, x + c, y + d],
                        "detections": parts,
                        "objects": dict(Counter(p["kind"] for p in parts)),
                    }
                )
            continue
        if domain != "unknown" and not detections:
            figure.update(
                domain="unknown",
                label=LABELS["unknown"],
                review_reason="Choose a domain to check this drawing.",
            )
        accepted.append(figure)
    for index, figure in enumerate(accepted, 1):
        figure["id"] = f"f{index}"
    return accepted
