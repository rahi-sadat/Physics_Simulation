# SPDX-License-Identifier: AGPL-3.0-only
"""Build a 7-class circuit dataset for a 960 px fine-tune with a held-out test split.

Sources:
- the historical CVAT 2740033 set (79 train / 20 val, six classes with the same IDs);
- the 119-image textbook archive with full CVAT annotations (19 diagram crops, 100 photos);
- the verified hard negatives, cut from training images and kept as empty backgrounds.

Diagram crops keep their reviewed split. Photos are grouped by near-duplicate signature
and split 70/15/15 by group, so no near-copy of a test photo is trained on.
"""

import argparse
from collections import Counter, defaultdict
import hashlib
import io
import json
from pathlib import Path
import random
import shutil
import xml.etree.ElementTree as ET
from zipfile import ZipFile

from PIL import Image, ImageOps
import yaml

from backend.core.leakage import duplicate_groups
from tools.prepare_circuit_cvat import axis_aligned_box

ROOT = Path(__file__).resolve().parents[1]
NAMES = ["resistor", "voltage_source", "capacitor", "switch", "ammeter", "voltmeter", "galvanometer"]
REVIEW = ROOT / "data/textbook-circuits"
HISTORICAL = ROOT / "data/datasets/circuit_cvat_2740033_yolo_20261124.zip"


def sha(data):
    return hashlib.sha256(data).hexdigest()


def split_photos(photos, seed):
    """Split near-duplicate groups 70/15/15, keeping every class present in train."""
    groups = defaultdict(list)
    for row in photos:
        groups[row["group"]].append(row)
    keys = sorted(groups)
    random.Random(seed).shuffle(keys)
    total = len(photos)
    split, counts = {}, Counter()
    for key in keys:
        name = "test" if counts["test"] < 0.15 * total else "val" if counts["val"] < 0.15 * total else "train"
        split[key] = name
        counts[name] += len(groups[key])
    # A class seen only outside train cannot be learned: move its group to train.
    trained = {c for k, s in split.items() if s == "train" for r in groups[k] for c, _ in r["boxes"]}
    for key, name in split.items():
        missing = {c for r in groups[key] for c, _ in r["boxes"]} - trained
        if name != "train" and missing:
            split[key] = "train"
            trained |= missing
    for row in photos:
        row["split"] = split[row["group"]]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--annotations", type=Path, required=True, help="CVAT annotations.xml or its zip")
    parser.add_argument("--images", type=Path, required=True, help="zip with the 119 textbook images")
    parser.add_argument("--out", type=Path, default=ROOT / ".cache/circuit-960/dataset")
    parser.add_argument("--seed", type=int, default=42)
    args = parser.parse_args()

    if args.annotations.suffix == ".zip":
        with ZipFile(args.annotations) as z:
            xml = z.read("annotations.xml")
    else:
        xml = args.annotations.read_bytes()
    root = ET.fromstring(xml)
    if args.out.exists():
        shutil.rmtree(args.out)
    for kind in ("images", "labels"):
        for split in ("train", "val", "test"):
            (args.out / kind / split).mkdir(parents=True)
    work = args.out.parent / "photos-unsplit"
    work.mkdir(parents=True, exist_ok=True)

    reviewed = json.loads((REVIEW / "reviewed.json").read_text(encoding="utf-8"))
    crop_split = {r["sha256"]: ("skip" if r["duplicate"] else r["split"]) for r in reviewed["records"]}

    archive = ZipFile(args.images)
    by_name = {n.rsplit("/", 1)[-1]: n for n in archive.namelist() if not n.endswith("/")}
    records = []
    for image in root.iter("image"):
        name = image.get("name").rsplit("/", 1)[-1]
        data = archive.read(by_name[name])
        width, height = int(image.get("width")), int(image.get("height"))
        with Image.open(io.BytesIO(data)) as im:
            if ImageOps.exif_transpose(im).size != (width, height):
                raise SystemExit(f"{name}: image size does not match the annotation")
        boxes = []
        for shape in image:
            if shape.tag != "box":
                raise SystemExit(f"{name}: unsupported shape {shape.tag}")
            boxes.append((NAMES.index(shape.get("label")), axis_aligned_box(shape.attrib, width, height)))
        digest = sha(data)
        row = dict(name=name, sha256=digest, data=data, boxes=boxes)
        if digest in crop_split:
            row.update(kind="crop", split=crop_split[digest], group=f"crop:{digest}")
        else:
            row.update(kind="photo")
            (work / name).write_bytes(data)
        records.append(row)

    photos = [r for r in records if r["kind"] == "photo"]
    groups = duplicate_groups([work / r["name"] for r in photos])
    for row in photos:
        row["group"] = f"photo:{groups[str(work / row['name'])]}"
    split_photos(photos, args.seed)
    shutil.rmtree(work)

    manifest = []
    for row in records:
        if row["split"] == "skip":
            continue
        stem = f"tb_{row['sha256'][:12]}"
        suffix = Path(row["name"]).suffix.lower()
        with Image.open(io.BytesIO(row["data"])) as im:
            upright = ImageOps.exif_transpose(im).convert("RGB")
            upright.save(args.out / "images" / row["split"] / (stem + suffix))
        lines = [f"{c} " + " ".join(f"{v:.6f}" for v in box) for c, box in row["boxes"]]
        (args.out / "labels" / row["split"] / (stem + ".txt")).write_text("\n".join(lines) + "\n")
        manifest.append(dict(file=stem + suffix, source=row["name"], kind=row["kind"],
                             split=row["split"], group=row["group"], sha256=row["sha256"],
                             boxes=Counter(NAMES[c] for c, _ in row["boxes"])))

    # Verified false detections become empty backgrounds, only from training images.
    train_images = {r["sha256"]: r for r in records if r["split"] == "train"}
    negatives = json.loads((REVIEW / "hard-negatives.json").read_text(encoding="utf-8"))
    for i, negative in enumerate(negatives):
        row = train_images.get(negative["sha256"])
        if not row:
            continue
        a, t, r, b = negative["bbox"]
        with Image.open(io.BytesIO(row["data"])) as im:
            crop = ImageOps.exif_transpose(im).convert("RGB").crop((a, t, r, b))
        stem = f"neg_{negative['sha256'][:12]}_{i}"
        crop.save(args.out / "images/train" / (stem + ".png"))
        (args.out / "labels/train" / (stem + ".txt")).write_text("")
        manifest.append(dict(file=stem + ".png", kind="hard_negative", split="train", boxes={}))

    # Historical set: same class IDs (0-5), its own train/val split.
    with ZipFile(HISTORICAL) as z:
        for member in z.namelist():
            parts = member.split("/")
            if len(parts) != 3 or parts[0] not in ("images", "labels") or not parts[2]:
                continue
            target = args.out / parts[0] / parts[1] / ("hist_" + parts[2])
            target.write_bytes(z.read(member))
            if parts[0] == "images":
                manifest.append(dict(file=target.name, kind="historical", split=parts[1]))

    (args.out / "data.yaml").write_text(yaml.safe_dump(dict(
        path=args.out.resolve().as_posix(), train="images/train", val="images/val",
        test="images/test", names=NAMES), sort_keys=False))
    summary = defaultdict(Counter)
    for row in manifest:
        summary[row["split"]][row["kind"]] += 1
        for cls, n in row.get("boxes", {}).items():
            summary[row["split"]][cls] += n
    (args.out / "manifest.json").write_text(json.dumps(
        dict(names=NAMES, seed=args.seed, summary=summary, records=manifest), indent=1, default=dict))
    for split in ("train", "val", "test"):
        print(split, dict(summary[split]))


if __name__ == "__main__":
    main()
