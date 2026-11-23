"""Find every diagram on a page and route each one to its physics domain.

1. Layout: ink connected components. Long strokes (axes, wires, inclines,
   lens outlines) seed figures; nearby small marks (labels, arrow heads) join
   the figure they sit next to. Paragraph text never seeds a figure.
2. Routing: each figure crop is shown to all three domain detectors (circuit,
   mechanics, optics). The domain whose detector finds its own core objects
   with the most confidence wins. Scores are returned so the student can
   switch the domain by hand.
"""

import os
import threading
from pathlib import Path

import cv2
import numpy as np


ROOT = Path(__file__).resolve().parents[2]
_lock = threading.RLock()
_models: dict = {}

# Class weights: core objects decide the domain; generic marks barely count.
WEIGHTS = {
    "circuit": {"resistor": 1.0, "voltage_source": 1.2, "capacitor": 1.0, "switch": 0.8},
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
        if domain not in _models:
            path, size = _weights(domain)
            if not path.is_file():
                _models[domain] = None
            else:
                os.environ.setdefault("YOLO_OFFLINE", "true")
                os.environ.setdefault("YOLO_CONFIG_DIR", str(ROOT / ".cache/ultralytics"))
                from ..core.inference import configure_threads

                configure_threads()
                from ultralytics import YOLO

                _models[domain] = (YOLO(str(path)), size)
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


def layout(image):
    """Return candidate figure boxes [x0, y0, x1, y1] in page pixels."""
    h, w = image.shape[:2]
    side = min(w, h)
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
    small = np.flatnonzero(~seed & (longest < 0.075 * side) & (area >= 4)) + 1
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


def route(crop):
    """Score a figure crop against every domain detector."""
    scores, found = {}, {}
    for domain, weights in WEIGHTS.items():
        dets = _detect(domain, crop)
        found[domain] = dets
        total, core = 0.0, 0
        for d in dets:
            weight = weights.get(d["kind"], 0.2)
            total += weight * d["confidence"]
            core += weight >= 0.9 and d["confidence"] >= 0.4
        if domain == "circuit" and len([d for d in dets if d["confidence"] >= 0.4]) < 2:
            total *= 0.45  # a lone zig-zag is usually a spring, not a circuit
        if core == 0:
            total *= 0.5
        scores[domain] = round(total, 3)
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
        "objects": kinds,
        "detections": found.get(domain, []),
    }


def find_figures(page, check=lambda: None):
    """Figures in full-page coordinates. Layout and routing run on a <=1800 px copy."""
    H, W = page.shape[:2]
    k = min(1.0, 1800 / max(H, W))
    image = cv2.resize(page, None, fx=k, fy=k, interpolation=cv2.INTER_AREA) if k < 1 else page
    h, w = image.shape[:2]
    figures = []
    with _lock:
        for i, (x0, y0, x1, y1) in enumerate(layout(image)):
            check()
            routed = route(image[y0:y1, x0:x1])
            figures.append({"id": f"f{i + 1}", "bbox": [x0, y0, x1, y1], **routed})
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
