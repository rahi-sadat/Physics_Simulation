# SPDX-License-Identifier: AGPL-3.0-only
"""Fine-tune from a production checkpoint using reviewed crops, old labels and screened photo symbols."""

import argparse
import hashlib
import json
import os
import shutil
import zipfile
from pathlib import Path

import cv2
import numpy as np
import yaml

ROOT = Path(__file__).resolve().parents[1]
REVIEW = ROOT / "data/textbook-circuits"


def prepare(archive_path, output, replay, review_update=False):
    reviewed = json.loads((REVIEW / "reviewed.json").read_text())
    photos = json.loads((REVIEW / "photo-labels.json").read_text())
    for split in ("train", "val", "test"):
        for kind in ("images", "labels"):
            (output / kind / split).mkdir(parents=True, exist_ok=True)
    for kind in ("images", "labels"):
        for old in (replay / kind / "train").iterdir():
            if old.suffix.lower() in {".png", ".jpg", ".jpeg", ".webp", ".txt"}:
                shutil.copyfile(old, output / kind / "train" / old.name)
    photo_count = 0
    with zipfile.ZipFile(archive_path) as archive:
        for row in reviewed["records"]:
            if row["duplicate"]:
                continue
            data = archive.read(row["file"])
            assert hashlib.sha256(data).hexdigest() == row["sha256"]
            split = row["split"]
            (output / "images" / split / Path(row["file"]).name).write_bytes(data)
            shutil.copyfile(
                REVIEW / "labels" / row["label"], output / "labels" / split / row["label"]
            )
            if review_update and split == "train":
                negatives = json.loads((REVIEW / "hard-negatives.json").read_text())
                image = cv2.imdecode(np.frombuffer(data, np.uint8), cv2.IMREAD_COLOR)
                for i, negative in enumerate(negatives):
                    if negative["sha256"] != row["sha256"]:
                        continue
                    a, t, r, b = negative["bbox"]
                    name = f"background_{row['sha256'][:12]}_{i}"
                    cv2.imwrite(str(output / "images/train" / (name + ".png")), image[t:b, a:r])
                    (output/"labels/train"/(name+".txt")).write_text("")
        seen = set()
        for row in ([] if review_update else photos["records"]):
            data = archive.read(row["file"])
            assert hashlib.sha256(data).hexdigest() == row["sha256"]
            if row["sha256"] in seen:
                continue
            seen.add(row["sha256"])
            img = cv2.imdecode(np.frombuffer(data, np.uint8), cv2.IMREAD_COLOR)
            h, w = img.shape[:2]
            boxes = np.loadtxt(REVIEW / "photo-labels" / row["label"], ndmin=2)
            if not boxes.size:
                continue
            # Train on local crops of screened symbols. Textbook photos
            # often contain several more circuits beyond the labeled region.
            # Prefer scarce meters and switches among the isolated candidates.
            boxes = sorted(boxes, key=lambda b: (b[0] != 6, b[0] != 3, -b[3] * b[4]))
            for cls, x, y, bw, bh in boxes:
                if min(w * bw, h * bh) < 7:
                    continue
                span = max(bw * w, bh * h) * 2.1
                left, top = max(0, round(x * w - span / 2)), max(0, round(y * h - span / 2))
                right, bottom = min(w, round(x * w + span / 2)), min(h, round(y * h + span / 2))
                targets = []
                for cat, cx, cy, ww, hh in boxes:
                    a, b = (cx - ww / 2) * w, (cy - hh / 2) * h
                    r, t = (cx + ww / 2) * w, (cy + hh / 2) * h
                    if min(r, right) <= max(a, left) or min(t, bottom) <= max(b, top):
                        continue
                    if a < left or b < top or r > right or t > bottom:
                        break
                    targets.append(
                        (
                            int(cat),
                            (cx * w - left) / (right - left),
                            (cy * h - top) / (bottom - top),
                            ww * w / (right - left),
                            hh * h / (bottom - top),
                        )
                    )
                else:
                    stem = "photo_" + row["sha256"][:16]
                    cv2.imwrite(
                        str(output / "images/train" / (stem + ".png")), img[top:bottom, left:right]
                    )
                    (output / "labels/train" / (stem + ".txt")).write_text(
                        "".join("%d %.7f %.7f %.7f %.7f\n" % t for t in targets)
                    )
                    photo_count += 1
                    break
    spec = dict(
        path=output.resolve().as_posix(),
        train="images/train",
        val="images/val",
        test="images/test",
        names=reviewed["classes"],
    )
    (output / "data.yaml").write_text(yaml.safe_dump(spec))
    print(f"Prepared {photo_count} distinct photo crops with visually screened labels", flush=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("archive", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument(
        "--replay", type=Path, default=ROOT / "data/real_pool/circuit_cvat_2740033_20261124_fixed"
    )
    parser.add_argument(
        "--weights", type=Path, default=ROOT / "models/circuit-cvat-2740033-20261124.pt"
    )
    parser.add_argument("--epochs", type=int, default=12)
    parser.add_argument("--batch", type=int, default=2)
    parser.add_argument("--resume", action="store_true")
    parser.add_argument(
        "--review-update",
        action="store_true",
        help="Use reviewed diagram crops, verified hard negatives and historical replay. Omit related page photos.",
    )
    args = parser.parse_args()
    os.environ.setdefault("YOLO_OFFLINE", "true")
    cv2.setNumThreads(1)
    data = args.output / "dataset"
    if not args.resume:
        prepare(args.archive, data, args.replay, args.review_update)
    import torch
    from ultralytics import YOLO

    torch.set_num_threads(4)
    if args.resume:
        checkpoint = args.output / "detector/weights/last.pt"
        YOLO(str(checkpoint)).train(resume=True, batch=args.batch, workers=0, device="cpu")
        return
    model = YOLO(str(args.weights))
    # Seed all existing classification channels, including the one-to-one
    # detection head. A class-count change otherwise discards these tensors.
    previous = {
        k: v.detach().cpu().clone()
        for k, v in model.model.state_dict().items()
        if v.ndim and v.shape[0] == len(model.names)
    }

    def seed_head(trainer):
        with torch.no_grad():
            for name, v in trainer.model.state_dict().items():
                old = previous.get(name)
                if (
                    old is not None
                    and v.shape[0] == len(model.names) + 1
                    and v.shape[1:] == old.shape[1:]
                ):
                    v[:-1].copy_(old)
                    v[-1].copy_(old[4])  # both instruments have circular faces
                    if v.ndim == 1:
                        v[-1].sub_(2)

    model.add_callback("on_pretrain_routine_end", seed_head)
    model.train(
        data=str(data / "data.yaml"),
        project=str(args.output.resolve()),
        name="detector",
        epochs=args.epochs,
        imgsz=640,
        device="cpu",
        batch=args.batch,
        workers=0,
        freeze=16,
        optimizer="AdamW",
        lr0=0.00025,
        warmup_epochs=1,
        warmup_bias_lr=0.001,
        seed=197,
        mosaic=0.10,
        close_mosaic=2,
        degrees=12,
        fliplr=0.4,
        hsv_s=0,
        amp=False,
        plots=False,
        verbose=False,
    )


if __name__ == "__main__":
    main()
