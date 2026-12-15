# SPDX-License-Identifier: AGPL-3.0-only
"""Generate full-page YOLO proposals in original coordinates. Keep unreviewed boxes out of evaluation."""

import argparse
import hashlib
import json
import os
import zipfile
from pathlib import Path
import cv2
import numpy as np
import torch
from ultralytics import YOLO


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("archive", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("--weights", type=Path, required=True)
    args = parser.parse_args()
    torch.set_num_threads(2)
    cv2.setNumThreads(1)
    model = YOLO(str(args.weights))
    folder = args.output / "proposals"
    folder.mkdir(parents=True, exist_ok=True)
    manifest = []
    with zipfile.ZipFile(args.archive) as archive:
        for name in sorted(archive.namelist()):
            if not Path(name).name.startswith("photo_"):
                continue
            data = archive.read(name)
            img = cv2.imdecode(np.frombuffer(data, np.uint8), cv2.IMREAD_COLOR)
            h, w = img.shape[:2]
            ratio = min(1, 1600 / max(h, w))
            work = cv2.resize(
                img, (round(w * ratio), round(h * ratio)), interpolation=cv2.INTER_AREA
            )
            H, W = work.shape[:2]
            windows = [(0, 0, W, H)] + [
                (x, y, min(W, x + 720), min(H, y + 720))
                for x in sorted({min(i, max(0, W - 720)) for i in range(0, W, 600)})
                for y in sorted({min(i, max(0, H - 720)) for i in range(0, H, 600)})
            ]
            boxes, scores, labels = [], [], []
            for x, y, r, b in windows:
                pred = model.predict(
                    work[y:b, x:r], imgsz=640, conf=0.35, device="cpu", verbose=False
                )[0]
                for box in pred.boxes:
                    a, t, c, u = box.xyxy[0].tolist()
                    if (
                        x
                        and a < 2
                        or y
                        and t < 2
                        or r < W
                        and c > r - x - 2
                        or b < H
                        and u > b - y - 2
                    ):
                        continue
                    boxes.append([a + x, t + y, c - a, u - t])
                    labels.append(int(box.cls.item()))
                    scores.append(float(box.conf.item()))
            kept = cv2.dnn.NMSBoxes(boxes, scores, 0.35, 0.4)
            rows = []
            for j in np.asarray(kept).reshape(-1):
                x, y, ww, hh = boxes[j]
                rows.append(
                    f"{labels[j]} {(x + ww / 2) / W:.7f} {(y + hh / 2) / H:.7f} {ww / W:.7f} {hh / H:.7f}"
                )
            label = Path(name).stem + ".txt"
            (folder / label).write_text("\n".join(rows) + ("\n" if rows else ""))
            manifest.append(
                dict(
                    file=name, sha256=hashlib.sha256(data).hexdigest(), label=label, count=len(rows)
                )
            )
            print(len(manifest), name, len(rows), flush=True)
    (args.output / "proposals.json").write_text(
        json.dumps(
            {
                "review": "automatic proposals, unreviewed",
                "model_sha256": hashlib.sha256(args.weights.read_bytes()).hexdigest(),
                "names": model.names,
                "records": manifest,
            },
            indent=2,
        )
    )


if __name__ == "__main__":
    main()
