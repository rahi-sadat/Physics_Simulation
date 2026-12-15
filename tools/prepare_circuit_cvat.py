# SPDX-License-Identifier: AGPL-3.0-only
"""Prepare an explicitly requested CVAT circuit experiment with audited train/val splits.

This does not use or modify the legacy frozen-test training/promotion workflow.
Images reused from frozen99 are recorded as training/validation, never a new test set.
"""

import argparse
from collections import Counter, defaultdict
from datetime import datetime, timezone
import hashlib
import json
import math
from pathlib import Path
import random
import shutil
import xml.etree.ElementTree as ET
from zipfile import ZipFile

from PIL import Image, ImageDraw, ImageOps
import yaml

from backend.core.leakage import duplicate_groups

ROOT = Path(__file__).resolve().parents[1]
NAMES = ["resistor", "voltage_source", "capacitor", "switch", "ammeter", "voltmeter"]


def digest(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def axis_aligned_box(box, width, height):
    """Enclose a CVAT rotated rectangle; YOLO detect labels are axis-aligned."""
    x1, y1, x2, y2 = [float(box[key]) for key in ("xtl", "ytl", "xbr", "ybr")]
    rotation = float(box.get("rotation", 0))
    if not all(math.isfinite(v) for v in (x1, y1, x2, y2, rotation)):
        raise ValueError("Non-finite box")
    if not (0 <= x1 < x2 <= width and 0 <= y1 < y2 <= height):
        raise ValueError("Invalid CVAT rectangle")
    cx, cy = (x1 + x2) / 2, (y1 + y2) / 2
    angle = math.radians(rotation)
    bw = abs((x2 - x1) * math.cos(angle)) + abs((y2 - y1) * math.sin(angle))
    bh = abs((x2 - x1) * math.sin(angle)) + abs((y2 - y1) * math.cos(angle))
    x1, x2 = max(0, cx - bw / 2), min(width, cx + bw / 2)
    y1, y2 = max(0, cy - bh / 2), min(height, cy + bh / 2)
    return [(x1 + x2) / 2 / width, (y1 + y2) / 2 / height, (x2 - x1) / width, (y2 - y1) / height]


def choose_validation(records, fraction=0.2, seed=42):
    """Keep duplicate/source groups together, with every represented class in training."""
    groups = defaultdict(list)
    for row in records:
        groups[row["group"]].append(row)
    keys = sorted(groups)
    if len(keys) < 2:
        raise ValueError("At least two independent groups are required")
    total = Counter(c for row in records for c, _ in row["boxes"])
    group_counts = Counter(
        c for rows in groups.values() for c in {c for row in rows for c, _ in row["boxes"]}
    )
    target = max(1, round(len(records) * fraction))
    rng = random.Random(seed)
    best = None
    for _ in range(3000):
        rng.shuffle(keys)
        selected, size = set(), 0
        for key in keys:
            if size >= target:
                break
            selected.add(key)
            size += len(groups[key])
        val = Counter(c for key in selected for row in groups[key] for c, _ in row["boxes"])
        train = total - val
        score = 1e9 * sum(train[c] == 0 for c in total)
        score += 1e6 * sum(val[c] == 0 for c in total if group_counts[c] > 1)
        score += 10 * abs(size - target)
        score += sum(abs(val[c] / total[c] - fraction) for c in total if group_counts[c] > 1)
        if best is None or score < best[0]:
            best = score, selected.copy()
    if best[0] >= 1e9:
        raise ValueError("Could not retain all annotated classes in training")
    return best[1]


def preview(records, output):
    colors = ["#e03d3d", "#2364cc", "#b72aa8", "#15944c", "#bb7b00", "#00a3a3"]
    chosen = []
    for cls in range(len(NAMES)):
        for row in records:
            if row not in chosen and any(c == cls for c, _ in row["boxes"]):
                chosen.append(row)
                break
    for row in sorted(records, key=lambda r: (r["split"], r["name"])):
        if row not in chosen:
            chosen.append(row)
        if len(chosen) >= 12:
            break
    sheet = Image.new("RGB", (1200, 4 * 270), "#eeeeee")
    for i, row in enumerate(chosen):
        with Image.open(row["source"]) as src:
            image = src.convert("RGB")
        draw = ImageDraw.Draw(image)
        for cls, (cx, cy, bw, bh) in row["boxes"]:
            draw.rectangle(
                (
                    (cx - bw / 2) * image.width,
                    (cy - bh / 2) * image.height,
                    (cx + bw / 2) * image.width,
                    (cy + bh / 2) * image.height,
                ),
                outline=colors[cls],
                width=max(2, image.width // 350),
            )
        tile = ImageOps.contain(image, (390, 235))
        x, y = i % 3 * 400, i // 3 * 270
        sheet.paste(tile, (x + (400 - tile.width) // 2, y + 24))
        ImageDraw.Draw(sheet).text(
            (x + 5, y + 5), row["split"] + ": " + row["name"][:47], fill="black"
        )
    sheet.save(output)


def prepare(annotations, images, output, *, reviewed=False, seed=42, task_id=None):
    annotations, images, output = map(lambda p: Path(p).resolve(), (annotations, images, output))
    if output.exists() and any(output.iterdir()):
        raise ValueError("Output must be new or empty")
    if annotations.suffix.lower() == ".zip":
        with ZipFile(annotations) as archive:
            xml = archive.read("annotations.xml")
    else:
        xml = annotations.read_bytes()
    root = ET.fromstring(xml)
    actual_task = root.findtext("meta/task/id")
    if task_id is not None and str(task_id) != actual_task:
        raise ValueError("Unexpected CVAT task")
    labels = [node.findtext("name") for node in root.findall("meta/task/labels/label")]
    if set(labels) != set(NAMES):
        raise ValueError(f"Expected the six supported circuit classes; got {labels}")
    frozen = json.loads((ROOT / "data/eval/frozen99.json").read_text(encoding="utf-8"))
    frozen_hashes = {r["sha256"] for r in frozen["images"]}
    records, rotations = [], 0
    for node in root.findall("image"):
        name = Path(node.attrib["name"].replace("\\", "/")).name
        frame = int(node.attrib["id"])
        output_name = f"{frame:03d}__{name}"
        source = (images / name).resolve()
        if not source.is_relative_to(images) or not source.is_file():
            raise ValueError(f"Missing image: {name}")
        width, height = int(node.attrib["width"]), int(node.attrib["height"])
        with Image.open(source) as image:
            if image.size != (width, height) or image.getexif().get(274, 1) != 1:
                raise ValueError(f"Image dimensions/orientation do not match annotations: {name}")
            image.load()
        boxes = []
        for shape in node:
            if shape.tag != "box":
                raise ValueError(f"Unsupported annotation shape: {shape.tag}")
            if shape.get("label") not in NAMES:
                raise ValueError("Unknown box class")
            boxes.append(
                (NAMES.index(shape.attrib["label"]), axis_aligned_box(shape.attrib, width, height))
            )
            rotations += bool(float(shape.get("rotation", 0)))
        sha = digest(source)
        records.append(
            dict(
                name=output_name,
                source_name=name,
                frame=frame,
                source=str(source),
                sha256=sha,
                boxes=boxes,
                legacy_frozen99_overlap=sha in frozen_hashes,
            )
        )
    expected = int(root.findtext("meta/task/size"))
    if (
        len(records) != expected
        or len({r["name"] for r in records}) != expected
        or len({r["frame"] for r in records}) != expected
    ):
        raise ValueError("Missing or repeated annotation images")
    groups = duplicate_groups([Path(r["source"]) for r in records])
    for row in records:
        row["group"] = str(groups[row["source"]])
    # DC_001..040 are related variants from one supplied collection. Keep them together.
    dc_groups = {r["group"] for r in records if r["source_name"].startswith("DC_")}
    for row in records:
        if row["group"] in dc_groups:
            row["group"] = "dc_collection"
    validation = choose_validation(records, seed=seed)
    counts = {split: Counter() for split in ("train", "val")}
    for row in records:
        row["split"] = split = "val" if row["group"] in validation else "train"
        for folder in ("images", "labels"):
            (output / folder / split).mkdir(parents=True, exist_ok=True)
        shutil.copy2(row["source"], output / "images" / split / row["name"])
        text = (
            "\n".join(
                str(cls) + " " + " ".join(f"{v:.9f}" for v in box) for cls, box in row["boxes"]
            )
            + "\n"
        )
        label = output / "labels" / split / (Path(row["name"]).stem + ".txt")
        label.write_text(text, encoding="utf-8")
        row["label_sha256"] = digest(label)
        counts[split].update(cls for cls, _ in row["boxes"])
    manifest = dict(
        task_url=f"https://app.cvat.ai/tasks/{actual_task}",
        task_name=root.findtext("meta/task/name"),
        prepared_utc=datetime.now(timezone.utc).isoformat(),
        annotation_sha256=digest(annotations),
        human_completeness_review=reviewed,
        review_evidence="User confirmed annotations are complete and ready for training."
        if reviewed
        else None,
        names=NAMES,
        seed=seed,
        images=len(records),
        boxes=sum(len(r["boxes"]) for r in records),
        rotated_rectangles_enclosed=rotations,
        split_counts=dict(Counter(r["split"] for r in records)),
        class_box_counts={s: {n: counts[s][i] for i, n in enumerate(NAMES)} for s in counts},
        legacy_frozen99_overlap=sum(r["legacy_frozen99_overlap"] for r in records),
        evaluation_note="Train/validation experiment requested on the CVAT data. The legacy frozen99 set overlaps and is not an independent test for this candidate. Capacitors occur in one image, retained in training; capacitor validation is unavailable. DC collection variants stay in one split. Prior checkpoint training-set independence is not established.",
        records=records,
    )
    (output / "manifest.json").write_text(json.dumps(manifest, indent=2), encoding="utf-8")
    (output / "annotations.xml").write_bytes(xml)
    (output / "data.yaml").write_text(
        yaml.safe_dump(
            dict(path=output.as_posix(), train="images/train", val="images/val", names=NAMES),
            sort_keys=False,
        ),
        encoding="utf-8",
    )
    (output / "SOURCE.md").write_text(
        f"Source: {manifest['task_url']}\n\nImages matched by name and dimensions to {images}.\n\nUser requested local training with these annotations; redistribution rights are not asserted.\n\n{manifest['evaluation_note']}\n",
        encoding="utf-8",
    )
    preview(records, output / "annotation_preview.jpg")
    print(json.dumps({k: v for k, v in manifest.items() if k != "records"}, indent=2))
    return manifest


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--annotations", type=Path, required=True)
    parser.add_argument("--images", type=Path, required=True)
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--task-id")
    parser.add_argument(
        "--reviewed",
        action="store_true",
        help="Record actual owner confirmation, never assumed review",
    )
    parser.add_argument("--seed", type=int, default=42)
    args = parser.parse_args()
    prepare(
        args.annotations,
        args.images,
        args.out,
        reviewed=args.reviewed,
        seed=args.seed,
        task_id=args.task_id,
    )


if __name__ == "__main__":
    main()
