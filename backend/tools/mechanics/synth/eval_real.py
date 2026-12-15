# SPDX-License-Identifier: AGPL-3.0-only
"""Evaluate a mechanics checkpoint on real annotated diagrams (e.g. the 60 CVAT images).

    python -m backend.tools.mechanics.synth.eval_real --weights <best.pt> \
        --data data/real_pool/mechanics_cvat60 --out .cache/mech-eval-real

The data folder holds images/<split> + labels/<split> (YOLO, 21-class schema). Writes
metrics.json, REPORT.md, per-image prediction-vs-truth overlays and a contact sheet.
Real boxes were AI-assisted in CVAT and not independently reviewed: treat the
numbers as indicative.
"""

import argparse
import json
import os
from pathlib import Path

import numpy as np
import yaml
from PIL import Image, ImageDraw

from ..common import NAMES, read_labels, write_json
from .preview import colour, sheet

IOU = 0.5
CONF = 0.25


def iou(a, b):
    ix = max(0, min(a[2], b[2]) - max(a[0], b[0]))
    iy = max(0, min(a[3], b[3]) - max(a[1], b[1]))
    inter = ix * iy
    u = (a[2] - a[0]) * (a[3] - a[1]) + (b[2] - b[0]) * (b[3] - b[1]) - inter
    return inter / u if u else 0.0


def draw(image, truth, preds):
    """Left: ground truth. Right: predictions (conf >= CONF)."""
    w, h = image.size
    out = Image.new("RGB", (w * 2 + 10, h), "white")
    for k, (rows, title) in enumerate(((truth, "TRUTH"), (preds, "PREDICTED"))):
        im = image.convert("RGB").copy()
        d = ImageDraw.Draw(im)
        for cid, box, *conf in rows:
            d.rectangle(box, outline=colour(cid), width=3)
            tag = NAMES[cid] + (f" {conf[0]:.2f}" if conf else "")
            d.text((box[0] + 2, max(0, box[1] - 12)), tag, fill=colour(cid))
        d.text((8, 8), title, fill=(255, 0, 0))
        out.paste(im, (k * (w + 10), 0))
    return out


def evaluate(weights, data, out, imgsz=640, splits=("val",)):
    splits = list(splits)
    os.environ.setdefault("YOLO_OFFLINE", "true")
    from ultralytics import YOLO

    data, out = Path(data).resolve(), Path(out).resolve()
    out.mkdir(parents=True, exist_ok=True)
    cfg = out / "data.yaml"
    cfg.write_text(
        yaml.safe_dump(
            {
                "path": str(data),
                "train": [f"images/{x}" for x in splits],
                "val": [f"images/{x}" for x in splits],
                "names": dict(enumerate(NAMES)),
            }
        ),
        encoding="utf-8",
    )
    model = YOLO(str(weights))
    if tuple(model.names[i] for i in range(len(model.names))) != NAMES:
        raise ValueError("Checkpoint classes differ from the 21-class mechanics schema")
    val = model.val(
        data=str(cfg),
        imgsz=imgsz,
        device="cpu",
        batch=4,
        plots=False,
        workers=0,
        verbose=False,
        project=str(out),
        name="val",
        exist_ok=True,
    )
    ap50 = {NAMES[c]: float(val.box.ap50[i]) for i, c in enumerate(val.box.ap_class_index)}
    # Simple counting view at a usable threshold: which objects are found / missed.
    tp, fp, fn = (np.zeros(len(NAMES), int) for _ in range(3))
    overlays, captions, per_image = [], [], []
    ov_dir = out / "overlays"
    ov_dir.mkdir(exist_ok=True)
    for img_path in sorted(q for x in splits for q in (data / "images" / x).iterdir()):
        image = Image.open(img_path)
        W, H = image.size
        truth = read_labels(data / "labels" / img_path.parent.name / (img_path.stem + ".txt"), W, H)
        r = model.predict(str(img_path), imgsz=imgsz, conf=CONF, device="cpu", verbose=False)[0]
        preds = [
            (int(c), b.tolist(), float(s))
            for c, b, s in zip(r.boxes.cls.tolist(), r.boxes.xyxy, r.boxes.conf.tolist())
        ]
        used = set()
        hit = 0
        for cid, box in truth:
            best, j_best = 0.0, None
            for j, (pc, pb, _) in enumerate(preds):
                if j not in used and pc == cid and iou(box, pb) > best:
                    best, j_best = iou(box, pb), j
            if best >= IOU:
                used.add(j_best)
                tp[cid] += 1
                hit += 1
            else:
                fn[cid] += 1
        for j, (pc, _, _) in enumerate(preds):
            if j not in used:
                fp[pc] += 1
        per_image.append(
            dict(
                image=img_path.name,
                truth=len(truth),
                predicted=len(preds),
                recall=round(hit / len(truth), 3) if truth else None,
            )
        )
        vis = draw(image, truth, preds)
        vis.thumbnail((1800, 1800))
        vis.save(ov_dir / f"{img_path.stem}.jpg", quality=85)
        overlays.append(vis)
        captions.append(f"{img_path.stem[:40]}  recall {hit}/{len(truth)}")
    for i in range(0, len(overlays), 12):
        sheet(overlays[i : i + 12], columns=3, cell=700, captions=captions[i : i + 12]).save(
            out / f"sheet_{i // 12 + 1}.jpg", quality=80
        )
    per_class = {}
    for c, n in enumerate(NAMES):
        if tp[c] + fn[c] + fp[c] == 0:
            continue
        per_class[n] = dict(
            truth=int(tp[c] + fn[c]),
            found=int(tp[c]),
            missed=int(fn[c]),
            false_alarms=int(fp[c]),
            recall=round(tp[c] / (tp[c] + fn[c]), 3) if tp[c] + fn[c] else None,
            precision=round(tp[c] / (tp[c] + fp[c]), 3) if tp[c] + fp[c] else None,
            ap50=round(ap50.get(n, 0.0), 3),
        )
    metrics = dict(
        weights=str(weights),
        data=str(data),
        images=len(per_image),
        mAP50=round(float(val.box.map50), 4),
        mAP50_95=round(float(val.box.map), 4),
        precision=round(float(val.box.mp), 4),
        recall=round(float(val.box.mr), 4),
        counting_threshold=dict(conf=CONF, iou=IOU),
        overall_recall=round(int(tp.sum()) / max(1, int(tp.sum() + fn.sum())), 3),
        per_class=per_class,
        per_image=per_image,
    )
    write_json(out / "metrics.json", metrics)
    lines = [
        f"# Real-image evaluation — {Path(weights).name}",
        "",
        f"{len(per_image)} images · mAP50 **{metrics['mAP50']}** · mAP50-95 {metrics['mAP50_95']} · "
        f"objects found at conf ≥ {CONF}, IoU ≥ {IOU}: **{metrics['overall_recall']:.0%}**",
        "",
        "| class | truth | found | missed | false alarms | recall | precision | AP50 |",
        "|---|---:|---:|---:|---:|---:|---:|---:|",
    ]
    for n, v in per_class.items():
        lines.append(
            f"| {n} | {v['truth']} | {v['found']} | {v['missed']} | {v['false_alarms']} | "
            f"{v['recall'] if v['recall'] is not None else '–'} | "
            f"{v['precision'] if v['precision'] is not None else '–'} | {v['ap50']} |"
        )
    lines += [
        "",
        "Overlays (truth left, prediction right): `overlays/`, `sheet_*.jpg`.",
        "Real boxes are AI-assisted CVAT annotations, not independently reviewed.",
    ]
    (out / "REPORT.md").write_text("\n".join(lines) + "\n", encoding="utf-8")
    return metrics


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--weights", required=True, type=Path)
    p.add_argument("--data", default="data/real_pool/mechanics_cvat60", type=Path)
    p.add_argument("--out", required=True, type=Path)
    p.add_argument("--imgsz", type=int, default=640)
    p.add_argument("--splits", nargs="+", default=["val"], help="e.g. test, or train val test for all")
    a = p.parse_args()
    m = evaluate(a.weights, a.data, a.out, a.imgsz, a.splits)
    print(
        json.dumps(
            {k: m[k] for k in ("mAP50", "mAP50_95", "precision", "recall", "overall_recall")}
        )
    )


if __name__ == "__main__":
    main()
