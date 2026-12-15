# SPDX-License-Identifier: AGPL-3.0-only
"""Independent checks of a generated dataset + overlay previews + report.

python -m backend.tools.mechanics.synth.verify <dataset_dir>
"""

import argparse
from collections import Counter, defaultdict
import json
from pathlib import Path

import numpy as np
from PIL import Image

from ..common import NAMES, load_dataset, read_labels, write_json
from .preview import overlay, sheet
from .scenes import ABSENT_CLASSES

MIN_INK_CONTRAST = 35  # some pixel inside each box must differ this much from the box's paper


def iou(a, b):
    ix = max(0, min(a[2], b[2]) - max(a[0], b[0]))
    iy = max(0, min(a[3], b[3]) - max(a[1], b[1]))
    inter = ix * iy
    union = (a[2] - a[0]) * (a[3] - a[1]) + (b[2] - b[0]) * (b[3] - b[1]) - inter
    return inter / union if union else 0


def verify(root, previews=True):
    root = Path(root)
    failures = []
    manifest = load_dataset(root)  # the training tool's own contract (hashes, labels, paths)
    from ..leakage import audit  # the same audit train.py runs

    leakage = audit(manifest, root)
    if not leakage["passed"]:
        failures.append({"check": "leakage", "detail": leakage["collisions"][:5]})
    per_class = Counter()
    per_split_class = defaultdict(Counter)
    boxes_per_image = []
    by_scene = defaultdict(list)
    ov_dir = root / "previews" / "overlays"
    if previews:
        ov_dir.mkdir(parents=True, exist_ok=True)
    for rec in manifest["records"]:
        stem = Path(rec["image"]).stem
        ann = json.loads((root / "annotations" / f"{stem}.json").read_text(encoding="utf-8"))
        image = Image.open(root / rec["image"]).convert("RGB")
        W, H = image.size
        rows = read_labels(root / rec["label"], W, H)
        objs = ann["objects"]
        if len(rows) != len(objs) or not rows:
            failures.append({"image": stem, "check": "label_count"})
            continue
        gray = np.asarray(image.convert("L"), np.int16)
        for (cid, box), obj in zip(rows, objs):
            if (
                NAMES[cid] != obj["cls"]
                or max(abs(a - b) for a, b in zip(box, obj["bbox_xyxy"])) > 0.6
            ):
                failures.append({"image": stem, "check": "yolo_roundtrip", "cls": obj["cls"]})
            x0, y0, x1, y1 = [int(round(v)) for v in box]
            if x1 - x0 < 4 or y1 - y0 < 4:
                failures.append({"image": stem, "check": "degenerate_box", "cls": obj["cls"]})
                continue
            if obj.get("visible_fraction", 1) < 0.35:
                failures.append({"image": stem, "check": "occluded", "cls": obj["cls"]})
            patch = gray[y0:y1, x0:x1]
            paper = np.median(np.concatenate([patch[0], patch[-1], patch[:, 0], patch[:, -1]]))
            if np.abs(patch - paper).max() < MIN_INK_CONTRAST:
                failures.append(
                    {"image": stem, "check": "no_visible_ink", "cls": obj["cls"], "box": box}
                )
            per_class[obj["cls"]] += 1
            per_split_class[rec["split"]][obj["cls"]] += 1
        for i in range(len(objs)):
            for j in range(i):
                if (
                    objs[i]["cls"] == objs[j]["cls"]
                    and iou(objs[i]["bbox_xyxy"], objs[j]["bbox_xyxy"]) > 0.9
                ):
                    failures.append(
                        {"image": stem, "check": "duplicate_box", "cls": objs[i]["cls"]}
                    )
        boxes_per_image.append(len(objs))
        if previews:
            ov = overlay(image, objs)
            ov.thumbnail((1400, 1400))
            ov.save(ov_dir / f"{stem}.jpg", quality=85)
            by_scene[rec["scene"]].append(ov)
    for split in ("train", "val"):
        missing = [n for n in NAMES if n not in ABSENT_CLASSES and per_split_class[split][n] == 0]
        if missing:
            failures.append({"check": f"classes_missing_in_{split}", "classes": missing})
    if previews:
        sd = root / "previews" / "sheets"
        sd.mkdir(parents=True, exist_ok=True)
        for scene, ims in by_scene.items():
            sheet(ims[:12], columns=4, cell=520).save(sd / f"{scene}.jpg", quality=85)
    report = dict(
        passed=not failures,
        images=len(manifest["records"]),
        boxes=int(sum(per_class.values())),
        boxes_per_image=dict(
            min=min(boxes_per_image),
            mean=round(float(np.mean(boxes_per_image)), 1),
            max=max(boxes_per_image),
        ),
        per_class={n: per_class[n] for n in NAMES},
        per_split_class={s: {n: c[n] for n in NAMES} for s, c in per_split_class.items()},
        splits=dict(Counter(r["split"] for r in manifest["records"])),
        archetypes=dict(Counter(r["archetype"] for r in manifest["records"])),
        scenes=dict(Counter(r["scene"] for r in manifest["records"])),
        looks=dict(Counter(r["look"] for r in manifest["records"])),
        mirrored=sum(r["mirrored"] for r in manifest["records"]),
        bangla=sum(r["bangla"] for r in manifest["records"]),
        leakage=dict(passed=leakage["passed"], method=leakage["method"]),
        failures=failures,
    )
    write_json(root / "verification.json", report)
    _markdown(root, report)
    return report


def _markdown(root, r):
    lines = [
        f"# Synthetic mechanics dataset — {root.name}",
        "",
        f"**Verification: {'PASSED' if r['passed'] else 'FAILED'}** — {r['images']} images, {r['boxes']} boxes "
        f"({r['boxes_per_image']['mean']} per image, {r['boxes_per_image']['min']}–{r['boxes_per_image']['max']}).",
        "",
        "Boxes are the exact rendered ink of each element (+2 px), taken from per-element masks while drawing;",
        "photographed pages map each element's ink hull through the same homography as the pixels.",
        "Checks: training-tool manifest contract, YOLO/JSON round trip, visible ink inside every box,",
        "occlusion ≤ 65 %, no duplicate boxes, every in-scope class in train and val, split leakage audit.",
        f"Scope: projectile, pendulum, inclined plane. Class order is the app's 21-class schema; "
        f"{', '.join(ABSENT_CLASSES)} have no boxes by design.",
        "",
        f"Splits: {r['splits']}  ·  mirrored: {r['mirrored']}  ·  with Bangla labels: {r['bangla']}",
        "",
        "| class | train | val | total |",
        "|---|---:|---:|---:|",
    ]
    for n in NAMES:
        lines.append(
            f"| {n} | {r['per_split_class'].get('train', {}).get(n, 0)} | {r['per_split_class'].get('val', {}).get(n, 0)} | {r['per_class'][n]} |"
        )
    lines += ["", "| scene | images |", "|---|---:|"] + [
        f"| {k} | {v} |" for k, v in sorted(r["scenes"].items())
    ]
    lines += ["", "| look | images |", "|---|---:|"] + [
        f"| {k} | {v} |" for k, v in sorted(r["looks"].items())
    ]
    lines += [
        "",
        "Previews: `previews/sheets/<scene>.jpg`, every image in `previews/overlays/`.",
        "Review/correct in CVAT: import `annotations.xml` (CVAT for images 1.1) with the images.",
        "",
    ]
    if r["failures"]:
        lines += [
            "## Failures",
            "",
            "```",
            json.dumps(r["failures"][:50], indent=1, ensure_ascii=False),
            "```",
        ]
    (root / "REPORT.md").write_text("\n".join(lines), encoding="utf-8")


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("dataset", type=Path)
    p.add_argument("--no-previews", action="store_true")
    a = p.parse_args()
    r = verify(a.dataset, previews=not a.no_previews)
    print(
        json.dumps(
            {k: r[k] for k in ("passed", "images", "boxes", "per_class", "failures")}, indent=1
        )
    )
    raise SystemExit(0 if r["passed"] else 1)


if __name__ == "__main__":
    main()
