# SPDX-License-Identifier: AGPL-3.0-only
"""Compare the active circuit detector with the two textbook fine-tunes on three image sets."""
import json
import shutil
import sys
from pathlib import Path

import yaml
from ultralytics import YOLO

REPO = Path(sys.argv[1])
S = Path(__file__).parent
OUT = S / "compare_out"
NAMES = ["resistor", "voltage_source", "capacitor", "switch", "ammeter", "voltmeter", "galvanometer"]

MODELS = {
    "active_cvat2740033": REPO / "models/circuit-cvat-2740033-20261124.pt",
    "friend_reviewed": S / "friend/circuit-textbook-reviewed.pt",
    "friend_photos": S / "friend/circuit-textbook-photos.pt",
}


def build(name, sources, drop_galv):
    """Copy image/label pairs into one flat YOLO split; optionally drop galvanometer rows."""
    root = S / "sets" / name
    if root.exists():
        shutil.rmtree(root)
    (root / "images/val").mkdir(parents=True)
    (root / "labels/val").mkdir(parents=True)
    n_img = n_box = 0
    for img_dir, lbl_dir in sources:
        for img in sorted(img_dir.iterdir()):
            lbl = lbl_dir / (img.stem + ".txt")
            rows = lbl.read_text().splitlines() if lbl.exists() else []
            if drop_galv:
                rows = [r for r in rows if r.split() and r.split()[0] != "6"]
            shutil.copy2(img, root / "images/val" / img.name)
            (root / "labels/val" / (img.stem + ".txt")).write_text("\n".join(rows) + ("\n" if rows else ""))
            n_img += 1
            n_box += len(rows)
    y = root / "data.yaml"
    y.write_text(yaml.safe_dump({"path": str(root), "train": "images/val", "val": "images/val",
                                 "names": dict(enumerate(NAMES))}))
    return y, n_img, n_box


tb = S / "textbook"
hist = S / "circuit_ds"
book = [(tb / "images/test", tb / "labels/test"), (tb / "images/val", tb / "labels/val")]
photos = [(tb / "images/photos", tb / "labels/photos")]
SETS = {
    "historical20": build("historical20", [(hist / "images/val", hist / "labels/val")], True),
    "textbook6_noG": build("textbook6_noG", book, True),
    "photos100_noG": build("photos100_noG", photos, True),
    "textbook6_full": build("textbook6_full", book, False),
    "photos100_full": build("photos100_full", photos, False),
}

summary = {"sets": {k: {"images": v[1], "boxes": v[2]} for k, v in SETS.items()}, "results": {}}
for mname, w in MODELS.items():
    model = YOLO(str(w))
    for sname, (y, _, _) in SETS.items():
        if sname.endswith("_full") and mname.startswith("active"):
            continue  # active model has no galvanometer class
        row = {}
        for tag, conf in (("conf025", 0.25), ("all", 0.001)):
            m = model.val(data=str(y), imgsz=960, conf=conf, iou=0.7, batch=1, device="cpu",
                          plots=(tag == "conf025"), project=str(OUT), name=f"{mname}__{sname}",
                          exist_ok=True, verbose=False, workers=0)
            pc = {NAMES[int(c)]: {"P": round(float(m.box.p[i]), 3), "R": round(float(m.box.r[i]), 3),
                                  "mAP50": round(float(m.box.ap50[i]), 3)}
                  for i, c in enumerate(m.box.ap_class_index)}
            row[tag] = {"P": round(float(m.box.mp), 3), "R": round(float(m.box.mr), 3),
                        "mAP50": round(float(m.box.map50), 3), "mAP50-95": round(float(m.box.map), 3),
                        "per_class": pc}
        summary["results"].setdefault(mname, {})[sname] = row
        print("RESULT", mname, sname, {t: {k: row[t][k] for k in ("P", "R", "mAP50", "mAP50-95")} for t in row})
    (OUT / "summary.json").write_text(json.dumps(summary, indent=2))
