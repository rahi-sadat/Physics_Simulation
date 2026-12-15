# SPDX-License-Identifier: AGPL-3.0-only
"""Compare classical and SAM 2 body cut-outs against measured body masks.

Each image in backend/tests/mechanics/assets/body_masks.json is measured twice by
the real perception code (perception.measure) with the same detections: once with
MECHANICS_SAM=0 (classical cut-outs) and once with SAM 2. Each moving body's mask is
scored against its measured mask:

  iou          overlap with the true body
  moved_ink    printed pixels outside the body (arrows, strings, support lines,
               labels) that the cut-out would carry along, as % of the body's area
  left_behind  % of the body's area not in the cut-out: it stays printed on the page
               while the cut-out moves away

A 2 px band at the true outline is not scored (anti-aliasing). Box conditions:
`detector` uses the stored detector box; `jitter` also shifts and rescales it, as
real detections are imperfect. Run from the repository root:

  .venv\\Scripts\\python.exe -m backend.tools.mechanics.eval_masks [--jitter] [--json out.json]
"""

import argparse
import copy
import json
import os
from pathlib import Path

import cv2
import numpy as np

ROOT = Path(__file__).resolve().parents[3]
GOLD = ROOT / "backend/tests/mechanics/assets/body_masks.json"
BODY_TYPES = {"ball", "bob", "block", "cart"}
TOLERANCE = 2
# Deterministic box perturbations: (dx, dy) as fractions of size, then scale.
JITTER = [(0.12, 0, 1), (-0.12, 0, 1), (0, 0.12, 1), (0, -0.12, 1), (0, 0, 0.85), (0, 0, 1.2)]


def gold_mask(spec, shape):
    mask = np.zeros(shape, np.uint8)
    if spec["shape"] == "circle":
        t = np.linspace(0, 2 * np.pi, 360, endpoint=False)
        (cx, cy), r = spec["center"], spec["radius"]
        points = np.c_[cx + r * np.cos(t), cy + r * np.sin(t)]
    else:
        points = np.array(spec["points"], float)
    cv2.fillPoly(mask, [np.rint(points * 8).astype(np.int32)], 1, shift=3)
    return mask > 0


def polygon_mask(polygon, shape):
    mask = np.zeros(shape, np.uint8)
    if len(polygon) >= 3:
        cv2.fillPoly(mask, [np.rint(np.array(polygon, float) * 8).astype(np.int32)], 1, shift=3)
    return mask > 0


def ink(image):
    """Printed (non-paper) pixels: far in Lab from the page's most common colour."""
    lab = cv2.cvtColor(image, cv2.COLOR_BGR2LAB).astype(np.float32)
    quant = (lab // 8).reshape(-1, 3).astype(np.int32)
    codes = quant[:, 0] * 1024 + quant[:, 1] * 32 + quant[:, 2]
    mode = np.bincount(codes).argmax()
    paper = np.median(lab.reshape(-1, 3)[codes == mode], axis=0)
    return np.linalg.norm(lab - paper, axis=2) > 25


def score(mask, gold, printed):
    k = np.ones((3, 3), np.uint8)
    outer = cv2.dilate(gold.astype(np.uint8), k, iterations=TOLERANCE) > 0
    inner = cv2.erode(gold.astype(np.uint8), k, iterations=TOLERANCE) > 0
    area = max(1, int(gold.sum()))
    union = int((mask | gold).sum())
    return dict(
        iou=float((mask & gold).sum() / max(1, union)),
        moved_ink=100.0 * float((mask & ~outer & printed).sum()) / area,
        left_behind=100.0 * float((inner & ~mask).sum()) / area,
    )


def _box_iou(a, b):
    iw = max(0.0, min(a[2], b[2]) - max(a[0], b[0]))
    ih = max(0.0, min(a[3], b[3]) - max(a[1], b[1]))
    inter = iw * ih
    return inter / max(1e-9, (a[2] - a[0]) * (a[3] - a[1]) + (b[2] - b[0]) * (b[3] - b[1]) - inter)


def _bbox(mask):
    ys, xs = np.nonzero(mask)
    return [float(xs.min()), float(ys.min()), float(xs.max() + 1), float(ys.max() + 1)]


def prompt_boxes(item, golds, shape, jitter):
    """Per gold body: the detector box that matches it, else its own box grown by 8%."""
    boxes = []
    for gold in golds:
        g = _bbox(gold)
        found = [d["bbox"] for d in item["detections"] if d["type"] in BODY_TYPES]
        best = max(found, key=lambda b: _box_iou(b, g), default=None)
        if best is not None and _box_iou(best, g) >= 0.3:
            base, source = list(best), "detector"
        else:
            w, h = g[2] - g[0], g[3] - g[1]
            base, source = [g[0] - 0.04 * w, g[1] - 0.04 * h, g[2] + 0.04 * w, g[3] + 0.04 * h], "gold+8%"
        variants = [(0, 0, 1)] + (JITTER if jitter else [])
        out = []
        for dx, dy, s in variants:
            x0, y0, x1, y1 = base
            w, h = x1 - x0, y1 - y0
            cx, cy = (x0 + x1) / 2 + dx * w, (y0 + y1) / 2 + dy * h
            box = [cx - s * w / 2, cy - s * h / 2, cx + s * w / 2, cy + s * h / 2]
            H, W = shape
            out.append([max(0.0, box[0]), max(0.0, box[1]), min(W - 1.0, box[2]), min(H - 1.0, box[3])])
        boxes.append((source, out))
    return boxes


def cutouts(image, detections, sam):
    """Body polygons from the real perception code, with SAM 2 on or off."""
    from ...domains.mechanics.detect import Detection
    from ...domains.mechanics import perception, segment

    os.environ["MECHANICS_SAM"] = "1" if sam else "0"
    segment._cache.clear()
    dets = [Detection(f"D{i + 1}", d["type"], list(d["bbox"]), d.get("confidence", 0.9))
            for i, d in enumerate(detections)]
    scene, *_ = perception.measure(image, copy.deepcopy(dets), "en", "printed", lambda: None)
    return [b["mask"] for b in scene["bodies"]]


def synthetic_items():
    """The authored synthetic fixtures: exact body masks and their oracle boxes."""
    from ...tests.mechanics.perception_fixtures import case
    from .build_fixtures import fixtures

    items = []
    for name, scene in fixtures().items():
        image, _, detector, _ = case(name)
        items.append(dict(
            image=f"fixtures/mechanics/{name}.png",
            detections=[dict(type=d.type, bbox=d.bbox, confidence=d.confidence) for d in detector(image)],
            bodies=[dict(id=b.id, type=b.type, mask=dict(shape="polygon", points=b.mask))
                    for b in scene.bodies],
        ))
    return items


def evaluate(jitter=False, methods=("classical", "sam2"), synthetic=False):
    data = {"images": synthetic_items()} if synthetic else json.loads(GOLD.read_text(encoding="utf-8"))
    rows = []
    for item in data["images"]:
        image = cv2.imread(str(ROOT / item["image"]), cv2.IMREAD_COLOR)
        shape = image.shape[:2]
        printed = ink(image)
        golds = [gold_mask(b["mask"], shape) for b in item["bodies"]]
        boxes = prompt_boxes(item, golds, shape, jitter)
        variants = len(boxes[0][1])
        for v in range(variants):
            # The detector's own body boxes are replaced by this condition's boxes;
            # its other detections (supports, strings, labels, false bodies) stay.
            others = [d for d in item["detections"]
                      if d["type"] not in BODY_TYPES
                      or all(_box_iou(d["bbox"], _bbox(g)) < 0.3 for g in golds)]
            bodies = [dict(type=b["type"], bbox=boxes[i][1][v], confidence=0.9)
                      for i, b in enumerate(item["bodies"])]
            for method in methods:
                polygons = cutouts(image, others + bodies, method == "sam2")
                masks = [polygon_mask(p, shape) for p in polygons]
                for i, (body, gold) in enumerate(zip(item["bodies"], golds)):
                    # The cut-out that overlaps this body most (none: it stays printed).
                    best = max(masks, key=lambda m: (m & gold).sum(), default=np.zeros(shape, bool))
                    rows.append(dict(image=item["image"], body=body["id"], method=method,
                                     box=boxes[i][0], variant=v, **score(best, gold, printed)))
    return rows


def summary(rows):
    out = {}
    for method in sorted({r["method"] for r in rows}):
        sel = [r for r in rows if r["method"] == method]
        out[method] = dict(
            n=len(sel),
            mean_iou=float(np.mean([r["iou"] for r in sel])),
            min_iou=float(np.min([r["iou"] for r in sel])),
            mean_moved_ink=float(np.mean([r["moved_ink"] for r in sel])),
            max_moved_ink=float(np.max([r["moved_ink"] for r in sel])),
            mean_left_behind=float(np.mean([r["left_behind"] for r in sel])),
            max_left_behind=float(np.max([r["left_behind"] for r in sel])),
        )
    return out


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--jitter", action="store_true", help="also perturb each prompt box")
    parser.add_argument("--synthetic", action="store_true",
                        help="score the authored synthetic fixtures instead of the real figures")
    parser.add_argument("--json", help="write every row and the summary here")
    args = parser.parse_args()
    rows = evaluate(args.jitter, synthetic=args.synthetic)
    print(f"{'image':38} {'body':9} {'var':>3} {'method':9} {'IoU':>6} {'moved%':>7} {'left%':>6}")
    for r in rows:
        print(f"{Path(r['image']).name:38} {r['body']:9} {r['variant']:>3} {r['method']:9} "
              f"{r['iou']:6.3f} {r['moved_ink']:7.2f} {r['left_behind']:6.2f}")
    result = summary(rows)
    print(json.dumps(result, indent=1))
    if args.json:
        Path(args.json).write_text(json.dumps(dict(rows=rows, summary=result), indent=1), encoding="utf-8")


if __name__ == "__main__":
    main()
