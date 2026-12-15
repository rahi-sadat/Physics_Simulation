# SPDX-License-Identifier: AGPL-3.0-only
"""Compare local figure boxes with a frozen manifest; write JSON, overlays and an HTML review."""

import argparse
import hashlib
import html
import json
from pathlib import Path
import time
from zipfile import ZipFile

import cv2
import numpy as np
from scipy.optimize import linear_sum_assignment

from ..page.crop_refinement import area, intersection
from ..page.figures import find_figures

ROOT = Path(__file__).resolve().parents[2]


def load_image(record):
    if record.get("generator") == "english_paragraphs":
        image = np.full((1400, 1000, 3), 255, np.uint8)
        for i in range(25):
            cv2.putText(
                image,
                "Circuit resistance, voltage and lens equations explain physics.",
                (45, 70 + 48 * i),
                cv2.FONT_HERSHEY_SIMPLEX,
                0.70,
                (0, 0, 0),
                1,
                cv2.LINE_AA,
            )
        return image
    if "archive" in record:
        with ZipFile(ROOT / record["archive"]) as source:
            data = source.read(record["member"])
    else:
        data = (ROOT / record["path"]).read_bytes()
    if record.get("sha256") and hashlib.sha256(data).hexdigest() != record["sha256"]:
        raise ValueError(f"Benchmark source changed: {record['id']}")
    image = cv2.imdecode(np.frombuffer(data, np.uint8), cv2.IMREAD_COLOR)
    if image is None:
        raise ValueError(f"Cannot decode {record['id']}")
    if "crop" in record:
        a, b, c, d = record["crop"]
        image = image[b:d, a:c].copy()
    return image


def iou(a, b):
    shared = intersection(a, b)
    return shared / max(1, area(a) + area(b) - shared)


def metrics(found, gold, labels, ignored=()):
    found = [
        b
        for b in found
        if not any(intersection(b, other) / max(1, area(b)) > 0.75 for other in ignored)
    ]
    overlaps = np.asarray([[iou(a, b) for b in gold] for a in found]).reshape(len(found), len(gold))
    pairs = list(zip(*linear_sum_assignment(-overlaps))) if found and gold else []
    matched = sum(overlaps[a, b] >= 0.50 for a, b in pairs)
    covered = sum(
        max((intersection(label, b) / max(1, area(label)) for b in found), default=0) >= 0.95
        for label in labels
    )
    return {
        "true_positive": int(matched),
        "false_positive": len(found) - int(matched),
        "missed": len(gold) - int(matched),
        "figures": len(gold),
        "labels_covered": int(covered),
        "labels": len(labels),
        "best_iou_sum": sum(max((iou(a, b) for b in found), default=0) for a in gold),
    }


def write_review(report, output):
    cards = []
    for record in report["cases"]:
        previews = []
        for mode, result in record["results"].items():
            filename = f"{record['id']}-{mode}.jpg"
            previews.append(
                f"<div><h3>{html.escape(mode)} · {result['seconds']:.1f}s</h3>"
                f'<img src="{filename}"></div>'
            )
        cards.append(
            f'<section><h2>{html.escape(record["id"])}</h2><div class="pair">{"".join(previews)}</div></section>'
        )
    (output / "index.html").write_text(
        '<!doctype html><meta charset="utf-8"><title>Figure detection comparison</title>'
        "<style>body{font:16px system-ui;background:#eef1f4;margin:30px;color:#17212d}"
        ".pair{display:flex;gap:20px}.pair>div{flex:1}img{max-width:100%;max-height:850px}"
        "section{background:white;padding:20px;margin:20px 0;border-radius:12px}pre{white-space:pre-wrap}</style>"
        "<h1>Figure detection comparison</h1><p>Green: agent-reviewed reference box. Red: detector result. "
        "Sources and coarse annotations are fixed in the manifest; this is a local diagnostic, not an independent accuracy claim.</p>"
        f"<pre>{html.escape(json.dumps(report['summary'], indent=2))}</pre>" + "".join(cards),
        encoding="utf-8",
    )


def evaluate(manifest, output, split=None, modes=("legacy", "model")):
    output.mkdir(parents=True, exist_ok=True)
    records = json.loads(manifest.read_text(encoding="utf-8"))["cases"]
    if split:
        records = [r for r in records if r["split"] == split]
    report = {
        "manifest": str(manifest),
        "split": split,
        "iou_threshold": 0.50,
        "cases": [],
        "summary": {},
    }
    for record in records:
        image = load_image(record)
        h, w = image.shape[:2]
        item = {"id": record["id"], "split": record["split"], "results": {}}
        for mode in modes:
            start = time.perf_counter()
            figures = find_figures(image, layout_backend=mode)
            seconds = time.perf_counter() - start
            measured = metrics(
                [f["bbox"] for f in figures],
                record["figures"],
                record.get("required_labels", []),
                record.get("ignore", []),
            )
            item["results"][mode] = {"seconds": seconds, "metrics": measured, "figures": figures}
            canvas = image.copy()
            thickness = max(2, round(max(h, w) / 650))
            for box in record["figures"]:
                cv2.rectangle(canvas, tuple(box[:2]), tuple(box[2:]), (30, 170, 30), thickness)
            for f in figures:
                box = f["bbox"]
                cv2.rectangle(canvas, tuple(box[:2]), tuple(box[2:]), (30, 30, 230), thickness)
                cv2.putText(
                    canvas,
                    f["domain"],
                    (box[0], max(25, box[1] - 8)),
                    cv2.FONT_HERSHEY_SIMPLEX,
                    max(0.5, max(h, w) / 2300),
                    (30, 30, 230),
                    thickness,
                )
            factor = min(1, 1000 / max(h, w))
            canvas = cv2.resize(canvas, None, fx=factor, fy=factor, interpolation=cv2.INTER_AREA)
            filename = f"{record['id']}-{mode}.jpg"
            cv2.imwrite(str(output / filename), canvas)
            print(record["id"], mode, round(seconds, 2), measured, flush=True)
        report["cases"].append(item)
        (output / "results.json").write_text(json.dumps(report, indent=2), encoding="utf-8")
    for mode in modes:
        totals = {
            key: sum(r["results"][mode]["metrics"][key] for r in report["cases"])
            for key in (
                "true_positive",
                "false_positive",
                "missed",
                "figures",
                "labels_covered",
                "labels",
                "best_iou_sum",
            )
        }
        totals["precision"] = totals["true_positive"] / max(
            1, totals["true_positive"] + totals["false_positive"]
        )
        totals["recall"] = totals["true_positive"] / max(1, totals["figures"])
        totals["mean_best_iou"] = totals.pop("best_iou_sum") / max(1, totals["figures"])
        totals["mean_seconds"] = (
            float(np.mean([r["results"][mode]["seconds"] for r in report["cases"]]))
            if report["cases"]
            else 0.0
        )
        report["summary"][mode] = totals
    (output / "results.json").write_text(json.dumps(report, indent=2), encoding="utf-8")
    write_review(report, output)
    return report


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--manifest", type=Path, default=ROOT / "data/eval/page_layout/benchmark.json"
    )
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--split", choices=["calibration", "holdout"])
    parser.add_argument(
        "--modes", nargs="+", choices=["legacy", "model"], default=["legacy", "model"]
    )
    args = parser.parse_args()
    result = evaluate(args.manifest, args.out, args.split, args.modes)
    print(json.dumps(result["summary"], indent=2))
