# SPDX-License-Identifier: AGPL-3.0-only
"""Evaluate detectors on their labelled held-out images and save Ultralytics plots."""
import json
import sys
from pathlib import Path

import yaml
from ultralytics import YOLO

REPO = Path(sys.argv[1])
OUT = Path(sys.argv[2])
SCRATCH = Path(__file__).parent

RUNS = [
    # name, weights, dataset root, split, imgsz
    ("circuit_active_cvat2740033", REPO / "models/circuit-cvat-2740033-20261124.pt",
     SCRATCH / "circuit_ds", "val", 960),
    ("circuit_new_textbook_reviewed", SCRATCH / "models/circuit-textbook-reviewed.pt",
     SCRATCH / "circuit_ds", "val", 960),
    ("mechanics_active", REPO / "models/mechanics.pt",
     REPO / "data/real_pool/mechanics_cvat60", "test", 960),
]

summary = {}
for name, weights, root, split, imgsz in RUNS:
    model = YOLO(str(weights))
    names = model.names  # use the model's own class list so IDs line up
    data_yaml = SCRATCH / f"{name}.yaml"
    data_yaml.write_text(yaml.safe_dump({
        "path": str(root), "train": f"images/{split}", "val": f"images/{split}",
        "names": {int(k): v for k, v in names.items()},
    }))
    result = {}
    # conf=0.001: standard mAP + PR/F1 curves. conf=0.25: what the app actually uses.
    for tag, conf in (("all", 0.001), ("conf025", 0.25)):
        m = model.val(data=str(data_yaml), split="val", imgsz=imgsz, conf=conf, iou=0.7,
                      batch=1, device="cpu", plots=True, project=str(OUT), name=f"{name}_{tag}",
                      exist_ok=True, verbose=False, workers=0)
        per_class = {}
        for i, c in enumerate(m.box.ap_class_index):
            per_class[names[int(c)]] = {
                "precision": round(float(m.box.p[i]), 3), "recall": round(float(m.box.r[i]), 3),
                "mAP50": round(float(m.box.ap50[i]), 3), "mAP50-95": round(float(m.box.ap[i]), 3),
            }
        result[tag] = {
            "precision": round(float(m.box.mp), 3), "recall": round(float(m.box.mr), 3),
            "mAP50": round(float(m.box.map50), 3), "mAP50-95": round(float(m.box.map), 3),
            "per_class": per_class,
        }
    summary[name] = result
    print(name, json.dumps({k: {kk: v[kk] for kk in ("precision", "recall", "mAP50", "mAP50-95")}
                            for k, v in result.items()}))

(OUT / "summary.json").write_text(json.dumps(summary, indent=2))
