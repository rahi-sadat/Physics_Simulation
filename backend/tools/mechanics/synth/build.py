# SPDX-License-Identifier: AGPL-3.0-only
"""Generate a synthetic mechanics detection dataset with exact boxes.

    python -m backend.tools.mechanics.synth --out D:\\Physics_Mecha\\data\\generated_mechanics\\v2 --count 400

Writes YOLO images/labels (train/val), data.yaml, manifest.json (the contract
checked by backend.tools.mechanics.train), per-image canonical JSON, CVAT 1.1 XML
for human review, overlay previews and a verification report.
"""

import argparse
from collections import Counter
from concurrent.futures import ProcessPoolExecutor
import json
from pathlib import Path
import random
import time

import yaml

from ..common import NAMES, fresh, load_dataset, sha256, write_json, yolo_line
from . import text as T
from .scenes import ARCHETYPE_OF, PLAN
from .verify import verify

GENERATOR = "backend.tools.mechanics.synth v2 (exact-ink boxes)"


def plan(count, seed):
    total = sum(PLAN.values())
    keys = []
    for key, n in PLAN.items():
        keys += [key] * round(n * count / total)
    rng = random.Random(seed)
    while len(keys) < count:
        keys.append(rng.choice(list(PLAN)))
    keys = keys[:count]
    rng.shuffle(keys)
    # Stratified split: 20 % of every scene type goes to validation.
    split = {}
    for key in PLAN:
        idx = [i for i, k in enumerate(keys) if k == key]
        rng.shuffle(idx)
        nval = max(1, round(len(idx) * 0.2)) if idx else 0
        for j, i in enumerate(idx):
            split[i] = "val" if j < nval else "train"
    return [(i, k, split[i]) for i, k in enumerate(keys)]


def _one(args):
    index, key, split, seed, out, salt = args
    from .page import render_page

    image, boxes, info = render_page(index, key, seed, salt)
    look = info["style"]["look"]
    ext = "png" if look in ("clean", "textbook") and "jpeg_quality" not in info["post"] else "jpg"
    stem = f"{index:04d}_{key}"
    out = Path(out)
    img_path = out / "images" / split / f"{stem}.{ext}"
    lab_path = out / "labels" / split / f"{stem}.txt"
    if ext == "png":
        image.save(img_path, optimize=True)
    else:
        image.save(img_path, quality=95, subsampling=0)
    W, H = image.size
    lines = [yolo_line(b["cls"], b["bbox_xyxy"], W, H) for b in boxes]
    lab_path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    canonical = dict(
        image=f"images/{split}/{stem}.{ext}",
        width=W,
        height=H,
        split=split,
        seed=seed,
        index=index,
        salt=salt,
        generator=GENERATOR,
        objects=boxes,
        scene=info,
    )
    write_json(out / "annotations" / f"{stem}.json", canonical)
    return dict(
        image=f"images/{split}/{stem}.{ext}",
        label=f"labels/{split}/{stem}.txt",
        sha256=sha256(img_path),
        label_sha256=sha256(lab_path),
        split=split,
        source_group=f"synth-{seed}-{index:04d}",
        archetype=ARCHETYPE_OF[key],
        scene=key,
        synthetic=True,
        style="printed",
        look=look,
        mirrored=info["style"]["mirror"],
        bangla=info["style"]["bangla"],
        width=W,
        height=H,
        boxes=len(boxes),
    )


def cvat_xml(out, records):
    from xml.sax.saxutils import quoteattr

    rows = [
        '<?xml version="1.0" encoding="utf-8"?>',
        "<annotations>",
        "  <version>1.1</version>",
        "  <meta><task>",
        f"    <name>{out.name}</name><size>{len(records)}</size><mode>annotation</mode>",
        "    <labels>",
    ]
    rows += [
        f"      <label><name>{n}</name><type>rectangle</type><attributes></attributes></label>"
        for n in NAMES
    ]
    rows += ["    </labels>", "  </task></meta>"]
    for i, r in enumerate(records):
        ann = json.loads(
            (out / "annotations" / (Path(r["image"]).stem + ".json")).read_text(encoding="utf-8")
        )
        rows.append(
            f'  <image id="{i}" name={quoteattr(r["image"])} width="{r["width"]}" height="{r["height"]}">'
        )
        for b in ann["objects"]:
            x0, y0, x1, y1 = b["bbox_xyxy"]
            rows.append(
                f'    <box label="{b["cls"]}" source="auto" occluded="0" xtl="{x0:.2f}" ytl="{y0:.2f}" '
                f'xbr="{x1:.2f}" ybr="{y1:.2f}" z_order="0"></box>'
            )
        rows.append("  </image>")
    rows.append("</annotations>")
    (out / "annotations.xml").write_text("\n".join(rows) + "\n", encoding="utf-8")


def write_meta(out, records, seed):
    (out / "data.yaml").write_text(
        yaml.safe_dump(
            {
                "path": str(out),
                "train": "images/train",
                "val": "images/val",
                "names": {i: n for i, n in enumerate(NAMES)},
            },
            sort_keys=False,
            allow_unicode=True,
        ),
        encoding="utf-8",
    )
    manifest = dict(
        domain="mechanics",
        origin="synthetic",
        generator=GENERATOR,
        seed=seed,
        scope=["projectile", "pendulum", "incline_block"],
        class_names=list(NAMES),
        conventions="Boxes = exact rendered ink of each element + 2 px; see backend/tools/mechanics/synth/kit.py",
        counts=dict(
            images=len(records),
            splits=dict(Counter(r["split"] for r in records)),
            archetypes=dict(Counter(r["archetype"] for r in records)),
        ),
        records=records,
    )
    write_json(out / "manifest.json", manifest)
    cvat_xml(out, records)


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument(
        "--out", required=True, type=Path, help="absolute, new or empty directory in this checkout"
    )
    p.add_argument("--count", type=int, default=400)
    p.add_argument("--seed", type=int, default=20261120)
    p.add_argument("--workers", type=int, default=4)
    args = p.parse_args()
    T.check_assets()
    out = fresh(args.out)
    for split in ("train", "val"):
        (out / "images" / split).mkdir(parents=True)
        (out / "labels" / split).mkdir(parents=True)
    (out / "annotations").mkdir()
    jobs = [(i, k, s, args.seed, str(out), 0) for i, k, s in plan(args.count, args.seed)]
    started = time.time()
    records = []
    with ProcessPoolExecutor(max_workers=args.workers) as pool:
        for n, rec in enumerate(pool.map(_one, jobs, chunksize=4), 1):
            records.append(rec)
            if n % 25 == 0 or n == len(jobs):
                print(f"{n}/{len(jobs)} images ({time.time() - started:.0f}s)", flush=True)
    write_meta(out, records, args.seed)
    # The training tool rejects near-duplicate pairs across train/val; re-draw such
    # validation pages with a new salt (their labels are regenerated with them).
    from ..leakage import audit

    for salt in range(1, 6):
        pairs = [
            c
            for c in audit(load_dataset(out), out)["collisions"]
            if c["kind"] == "near_duplicate_split"
        ]
        hits = {c["image"] for c in pairs} | {c["other"] for c in pairs}
        redo = [i for i, r in enumerate(records) if r["image"] in hits and r["split"] == "val"]
        if not redo:
            break
        print(f"re-rendering {len(redo)} validation page(s) flagged as near-duplicates", flush=True)
        for i in redo:
            r = records[i]
            (out / r["image"]).unlink()
            (out / r["label"]).unlink()
            (out / "annotations" / (Path(r["image"]).stem + ".json")).unlink()
            index = int(Path(r["image"]).stem.split("_")[0])
            records[i] = _one((index, r["scene"], "val", args.seed, str(out), salt))
        write_meta(out, records, args.seed)
    report = verify(out)
    print(json.dumps({k: report[k] for k in ("passed", "images", "boxes", "failures")}, indent=2))
    if not report["passed"]:
        raise SystemExit(1)


if __name__ == "__main__":  # python -m backend.tools.mechanics.synth.build
    main()
