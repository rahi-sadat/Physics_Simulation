"""Lazy CPU YOLO wrapper; original class ids remain unchanged."""

from functools import lru_cache
import os
from pathlib import Path
import threading
import numpy as np
import yaml
from ...core.config import load_config
from .netlist import Component, Terminal, Value, Polarity
from .printed_symbols import (
    _ink,
    _lead_pair,
    direction_arrow,
    isolated_mark,
    meter_mark,
    open_contacts,
    outlined_symbols,
    plate_evidence,
    plug_key,
    printed_keys,
    wired_dot,
    repeated_resistors,
    resistor_annotation,
    separated_cells,
    standalone_letter,
)
from .zigzags import printed_zigzags

ROOT = Path(__file__).resolve().parents[3]
os.environ.setdefault("YOLO_CONFIG_DIR", str(ROOT / ".cache/ultralytics"))
LOCK = threading.Lock()


def plates(image, bbox, across_vertical):
    """Lengths of the parallel plates inside a two-plate symbol, ordered along its leads.

    ``across_vertical`` means the leads run vertically, so plates are horizontal lines.
    Canny reports both edges of a printed plate: nearby lines merge into one plate.
    Returns [(length, position)], position measured along the lead axis in the crop.
    """
    import cv2

    h, w = image.shape[:2]
    x1, y1, x2, y2 = bbox
    crop = image[max(0, int(y1)) : min(h, int(y2) + 1), max(0, int(x1)) : min(w, int(x2) + 1)]
    if not crop.size:
        return []
    gray = cv2.cvtColor(crop, cv2.COLOR_BGR2GRAY) if crop.ndim == 3 else crop
    edges = cv2.Canny(gray, 60, 140)
    lines = cv2.HoughLinesP(
        edges,
        1,
        np.pi / 180,
        threshold=8,
        minLineLength=max(5, int(min(crop.shape[:2]) * 0.3)),
        maxLineGap=2,
    )
    found = []
    for a, b, c, d in np.asarray(lines).reshape(-1, 4) if lines is not None else []:
        dx, dy = abs(c - a), abs(d - b)
        if across_vertical and dx > 3 * max(1, dy):
            found.append((dx, (b + d) / 2))
        elif not across_vertical and dy > 3 * max(1, dx):
            found.append((dy, (a + c) / 2))
    merged = []
    for length, position in sorted(found, key=lambda p: p[1]):
        if merged and position - merged[-1][1] <= max(3, 0.08 * max(crop.shape[:2])):
            merged[-1] = (max(merged[-1][0], length), (merged[-1][1] + position) / 2)
        else:
            merged.append((length, position))
    return merged


def plate_symbol(image, bbox):
    """'battery' (unequal outer plates), 'capacitor' (equal plates) or None if unclear."""
    x1, y1, x2, y2 = bbox
    best = None
    for across_vertical in (True, False):
        found = plates(image, bbox, across_vertical)
        # Plates are long relative to the symbol's extent across the leads.
        span = (x2 - x1) if across_vertical else (y2 - y1)
        found = [p for p in found if p[0] >= 0.35 * span]
        if len(found) >= 2 and (best is None or len(found) > len(best)):
            best = found
    if not best:
        return None
    first, last = best[0][0], best[-1][0]
    ratio = max(first, last) / max(1, min(first, last))
    if ratio >= 1.35:
        return "battery"
    if ratio <= 1.12 and len(best) == 2:
        return "capacitor"
    return None


def resolve_boxes(image, boxes, outlines=None):
    """Reconcile YOLO and printed symbol evidence for both routing and analysis."""
    boxes = [
        entry
        for entry in boxes
        if not (
            entry[0] == "resistor"
            and (
                standalone_letter(image, entry[2])
                or resistor_annotation(image, entry[2], entry[1])
                or wired_dot(image, entry[2], include_inline=True)
            )
        )
        and not (
            entry[0] in {"capacitor", "voltage_source", "resistor", "switch"}
            and entry[1] < 0.55
            and min(
                entry[2][0], entry[2][1], image.shape[1] - entry[2][2], image.shape[0] - entry[2][3]
            )
            < 1
            and max(entry[2][2] - entry[2][0], entry[2][3] - entry[2][1])
            < 0.04 * min(image.shape[:2])
            and not plate_evidence(image, entry[2])
        )
    ]

    boxes = [
        ("arrow", conf, box)
        if kind in {"switch", "resistor", "voltage_source", "capacitor"}
        and direction_arrow(image, box)
        else (kind, conf, box)
        for kind, conf, box in boxes
    ]

    ink = _ink(image)
    connected = []
    for kind, conf, box in boxes:
        if (
            kind in {"switch", "dc_source", "voltage_source", "capacitor", "resistor"}
            and plug_key(image, box) is not None
        ):
            x, y, r, b = map(round, box)
            if not any(_lead_pair(ink, (x, y, r - x, b - y), axis) for axis in (False, True)):
                continue
            kind = "switch"
        connected.append((kind, conf, box))
    boxes = connected

    boxes = [
        (kind, conf, box)
        for kind, conf, box in boxes
        if not (
            kind in {"resistor", "voltage_source", "dc_source", "capacitor"}
            and max(box[2] - box[0], box[3] - box[1]) < min(image.shape[:2]) * 0.12
            and isolated_mark(image, box)
            and not plate_evidence(image, box)
        )
    ]

    def iou(a, b):
        x = max(0, min(a[2], b[2]) - max(a[0], b[0]))
        y = max(0, min(a[3], b[3]) - max(a[1], b[1]))
        inter = x * y
        return inter / max(
            1e-9, (a[2] - a[0]) * (a[3] - a[1]) + (b[2] - b[0]) * (b[3] - b[1]) - inter
        )

    def nested(a, b):
        """Most of the smaller box lies inside the larger one."""
        x = max(0, min(a[2], b[2]) - max(a[0], b[0]))
        y = max(0, min(a[3], b[3]) - max(a[1], b[1]))
        smaller = min((a[2] - a[0]) * (a[3] - a[1]), (b[2] - b[0]) * (b[3] - b[1]))
        return x * y / max(1e-9, smaller) > 0.8

    for body in repeated_resistors(
        image, [(conf, box) for kind, conf, box in boxes if kind == "resistor"]
    ):
        if not any(iou(body, other) > 0.22 or nested(body, other) for _, _, other in boxes):
            boxes.append(("resistor", 0.84, body))
    cardinal = set()
    for kind, _, bbox in boxes:
        if kind != "resistor":
            continue
        x, y, r, b = [round(v) for v in bbox]
        if any(_lead_pair(ink, (x, y, r - x, b - y), vertical) for vertical in (False, True)):
            cardinal.add(tuple(bbox))
    fits = {}
    initial = list(boxes)
    for body, ends in printed_zigzags(image):
        cx, cy = ends.mean(axis=0)
        matches = [e for e in initial if iou(body, e[2]) > 0.28 or nested(body, e[2])]
        if any(
            e[0] == "resistor"
            and (
                tuple(e[2]) in cardinal
                or min(e[2][2] - e[2][0], e[2][3] - e[2][1])
                < 0.62 * max(e[2][2] - e[2][0], e[2][3] - e[2][1])
            )
            for e in matches
        ):
            continue
        rivals = [
            e
            for e in initial
            if e[0] in {"switch", "dc_source", "capacitor", "voltage_source", "resistor"}
            and (
                e in matches
                or (e[0] == "switch" and e[2][0] < cx < e[2][2] and e[2][1] < cy < e[2][3])
            )
        ]
        boxes = [e for e in boxes if e not in rivals]
        confidence = max([0.78] + [e[1] for e in matches if e[0] == "resistor"])
        fits[tuple(body)] = ends.tolist()
        boxes.append(("resistor", confidence, body))

    for body, ends in open_contacts(image):
        boxes = [
            entry
            for entry in boxes
            if not (entry[0] == "switch" and (iou(body, entry[2]) > 0.20 or nested(body, entry[2])))
        ]
        boxes.append(("switch", 0.85, body))
        fits[tuple(body)] = ends
    # One symbol can be boxed twice (a battery's plates, and plates plus its +/- marks);
    # the second box is a phantom part with a dangling terminal, so it is dropped too.
    # Independent plate measurements apply even when the network emitted one class.
    measured = {}
    for index, (name, confidence, box) in enumerate(boxes):
        if name in {"capacitor", "battery", "voltage_source", "dc_source"}:
            evidence = plate_evidence(image, box)
            if evidence:
                measured[tuple(box)] = evidence
                boxes[index] = (evidence[0], confidence, box)
    lead_axes = dict(fits)
    for box, vertical in printed_keys(image):
        boxes = [e for e in boxes if not (iou(box, e[2]) > 0.22 or nested(box, e[2]))]
        boxes.append(("switch", 0.79, box))
        lead_axes[tuple(box)] = vertical
    for kind, box, vertical in outlined_symbols(image) if outlines is None else outlines:
        if kind == "meter_face":
            kind = meter_mark(image, box)
            matches = [entry for entry in boxes if iou(box, entry[2]) > 0.45]
            if kind is None:
                meters = {
                    name
                    for name, conf, _ in matches
                    if name in {"ammeter", "voltmeter", "galvanometer"} and conf >= 0.5
                }
                kind = meters.pop() if len(meters) == 1 else None
            if kind:
                boxes = [entry for entry in boxes if entry not in matches or entry[0] == kind]
                for name, _, bounds in matches:
                    if name == kind:
                        lead_axes[tuple(bounds)] = vertical
        if kind and not any(iou(box, other) > 0.35 for _, _, other in boxes):
            boxes.append((kind, 0.75, box))
            lead_axes[tuple(box)] = vertical
    for body, vertical, first in separated_cells(image):
        if any(iou(body, other) > 0.18 or nested(body, other) for _, _, other in boxes):
            continue
        boxes.append(("voltage_source", 0.78, body))
        measured[tuple(body)] = ("voltage_source", vertical, bool(first))
        lead_axes[tuple(body)] = vertical
    kept = []
    for b in sorted(boxes, key=lambda b: -b[1]):
        if not any(b[0] == k[0] and (iou(b[2], k[2]) > 0.45 or nested(b[2], k[2])) for k in kept):
            kept.append(b)
    # A capacitor and a cell are both two parallel plates, and the detector can box
    # one symbol as both. Exactly one part is there: the plates decide which.
    plate_kinds = {"capacitor", "voltage_source", "dc_source", "battery"}
    resolved = []
    for b in kept:
        twin = next(
            (
                k
                for k in resolved
                if b[0] != k[0]
                and {b[0], k[0]} <= plate_kinds
                and "capacitor" in {b[0], k[0]}
                and (iou(b[2], k[2]) > 0.45 or nested(b[2], k[2]))
            ),
            None,
        )
        if twin is None:
            resolved.append(b)
            continue
        union = [
            min(b[2][0], twin[2][0]),
            min(b[2][1], twin[2][1]),
            max(b[2][2], twin[2][2]),
            max(b[2][3], twin[2][3]),
        ]
        shape = plate_symbol(image, union)
        if shape == "capacitor" and b[0] == "capacitor":
            resolved[resolved.index(twin)] = b
        elif shape == "battery" and b[0] != "capacitor":
            resolved[resolved.index(twin)] = b
        # Otherwise the more confident box (already kept) stands.
    return resolved, measured, lead_axes


@lru_cache(maxsize=1)
def detector():
    cfg = load_config()["detector"]
    path = Path(os.getenv("CIRCUIT_MODEL", str(ROOT / cfg["weights"])))
    if not path.is_file():
        raise FileNotFoundError("Detector weights unavailable")
    from ...core.inference import configure_threads

    configure_threads()
    from ultralytics import YOLO

    return YOLO(str(path)), cfg


def detect(image, threshold=None, tiled=False, check=lambda: None):
    model, cfg = detector()
    h, w = image.shape[:2]
    boxes = []
    windows = [(0, 0, w, h)]
    if tiled or cfg.get("tiled"):
        side = 800
        stride = 600
        windows += [
            (x, y, min(w, x + side), min(h, y + side))
            for y in range(0, h, stride)
            for x in range(0, w, stride)
        ]
    with LOCK:
        for x, y, x2, y2 in windows:
            check()
            r = model.predict(
                image[y:y2, x:x2],
                imgsz=cfg["input_size"],
                conf=threshold or cfg["confidence"],
                device=cfg["device"],
                verbose=False,
                save=False,
            )[0]
            for box in r.boxes:
                a, b, c, d = box.xyxy[0].tolist()
                boxes.append(
                    (
                        model.names[int(box.cls[0])],
                        float(box.conf[0]),
                        [a + x, b + y, c + x, d + y],
                    )
                )

    kept, measured, lead_axes = resolve_boxes(image, boxes)
    # detector.disabled_classes (config.local.yaml) switches part types off, e.g.
    # [resistor]. Filtered after resolve_boxes, which also adds printed zig-zags.
    off = set(cfg.get("disabled_classes") or [])
    kept = [k for k in kept if k[0] not in off]
    cs = []
    annotations = []
    counts = {}
    for name, confidence, bbox in sorted(kept, key=lambda b: (b[2][1], b[2][0])):
        if name in {
            "junction",
            "text_label",
            "terminal_marker",
            "plus_minus_mark",
            "arrow",
        }:
            annotations.append({"type": name, "bbox": bbox, "confidence": confidence})
            continue
        kind = {"voltage_source": "dc_source"}.get(name, name)
        prefix = {
            "resistor": "R",
            "dc_source": "V",
            "capacitor": "C",
            "switch": "S",
            "inductor": "L",
            "galvanometer": "G",
        }.get(kind, "X")
        counts[prefix] = counts.get(prefix, 0) + 1
        id_ = prefix + str(counts[prefix])
        x1, y1, x2, y2 = bbox
        vertical = (y2 - y1) > (x2 - x1)
        mx = (x1 + x2) / 2
        my = (y1 + y2) / 2
        if kind in {"dc_source", "battery", "capacitor", "ammeter", "voltmeter", "galvanometer"}:
            # Battery plates run perpendicular to the electrical leads.
            vertical = not vertical
            if 0.7 < (x2 - x1) / max(1, y2 - y1) < 1.4:
                # Circular source: compare external wire support in four directions.
                import cv2

                gray = cv2.cvtColor(image, cv2.COLOR_BGR2GRAY)

                def ink(a, b, c, d):
                    crop = gray[max(0, int(b)) : min(h, int(d)), max(0, int(a)) : min(w, int(c))]
                    return float(np.mean(crop < 140)) if crop.size else 0

                horizontal = ink(x1 - 12, my - 2, x1, my + 3) + ink(x2, my - 2, x2 + 12, my + 3)
                upright = ink(mx - 2, y1 - 12, mx + 3, y1) + ink(mx - 2, y2, mx + 3, y2 + 12)
                vertical = upright > horizontal
        evidence = measured.get(tuple(bbox))
        if evidence:
            vertical = evidence[1]
        fitted = lead_axes.get(tuple(bbox), vertical)
        if isinstance(fitted, list):
            xy = fitted if kind == "switch" else sorted(fitted)
            deg = float(np.degrees(np.arctan2(xy[1][1] - xy[0][1], xy[1][0] - xy[0][0]))) % 180
        else:
            vertical = fitted
            xy = [(mx, y1), (mx, y2)] if vertical else [(x1, my), (x2, my)]
            deg = 90 if vertical else 0
        terminals = [
            Terminal(id=id_ + suffix, xy=point, node="pending")
            for suffix, point in zip([".a", ".b"], xy)
        ]
        component = Component(
            id=id_,
            type=kind,
            bbox=bbox,
            orientation_deg=deg,
            terminals=terminals,
            value=Value(
                unit={"dc_source": "V", "capacitor": "F", "inductor": "H"}.get(kind, "ohm")
            ),
            polarity=Polarity(positive_terminal=id_ + ".a")
            if kind in {"dc_source", "battery", "ac_source"}
            else None,
            confidence=confidence,
        )
        component._measured_contacts = (kind == "switch" and isinstance(fitted, list)) or (
            kind in {"dc_source", "battery"} and evidence is not None and evidence[2] is not None
        )
        if kind in {"dc_source", "battery"}:
            # The long plate marks the positive end. With several cells
            # (long-short-long-short) only the two outermost plates decide.
            merged = plates(image, bbox, vertical)
            if len(merged) >= 2:
                first, last = merged[0][0], merged[-1][0]
                # Only trust a clear plate length difference, not circular arcs.
                if max(first, last) > 1.25 * min(first, last):
                    component.polarity.positive_terminal = terminals[0 if first > last else 1].id
        if kind in {"dc_source", "battery"}:
            from .orientation import classify

            result = None
            if cfg.get("orientation_model") and cfg.get("orientation_report"):
                crop = image[
                    max(0, int(y1)) : min(h, int(y2) + 1),
                    max(0, int(x1)) : min(w, int(x2) + 1),
                ]
                if crop.size:
                    result = classify(
                        crop,
                        ROOT / cfg["orientation_model"],
                        ROOT / cfg["orientation_report"],
                    )
            if evidence and evidence[2] is not None:
                component.polarity.positive_terminal = terminals[0 if evidence[2] else 1].id
            elif result:
                deg = result["orientation_deg"]
                component.orientation_deg = deg
                ends = [(mx, y1), (mx, y2)] if deg % 180 else [(x1, my), (x2, my)]
                if deg in {180, 270}:
                    ends.reverse()
                for terminal, point in zip(component.terminals, ends):
                    terminal.xy = point
                component.polarity.positive_terminal = component.terminals[
                    0 if result["positive_first"] else 1
                ].id
            else:
                component.confidence = min(component.confidence, 0.8)
        if kind == "switch":
            component.value = Value(unit="", status="given", source="symbol", confidence=confidence)
            # A closed contact has continuous ink along its lead axis. An open
            # lever leaves a clear central gap. Ambiguous cases keep the default.
            import cv2

            gray = cv2.cvtColor(image, cv2.COLOR_BGR2GRAY)
            a, b = terminals[0].xy, terminals[1].xy
            samples = [
                gray[
                    min(h - 1, max(0, int(a[1] + (b[1] - a[1]) * f))),
                    min(w - 1, max(0, int(a[0] + (b[0] - a[0]) * f))),
                ]
                < 150
                for f in np.linspace(0.25, 0.75, 20)
            ]
            key_state = plug_key(image, bbox)
            if key_state is not None:
                component.switch_closed = key_state
            elif isinstance(fitted, list) or np.mean(samples) < 0.3:
                component.switch_closed = False
        cs.append(component)
    return cs, annotations
