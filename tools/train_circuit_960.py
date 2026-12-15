# SPDX-License-Identifier: AGPL-3.0-only
"""Fine-tune a circuit checkpoint at 960 px on the dataset from prepare_circuit_960.py.

A six-class checkpoint gets a seven-class head (galvanometer added); matching weights
are transferred. Run with a Python that has CUDA PyTorch, e.g. .venv-sam.
"""

import argparse
import os
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
os.environ.setdefault("YOLO_CONFIG_DIR", str(ROOT / ".cache/ultralytics"))
os.environ.setdefault("YOLO_OFFLINE", "true")
os.environ.setdefault("WANDB_MODE", "disabled")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--weights", type=Path, required=True)
    parser.add_argument("--name", required=True)
    parser.add_argument("--data", type=Path, default=ROOT / ".cache/circuit-960/dataset/data.yaml")
    parser.add_argument("--project", type=Path, default=ROOT / ".cache/circuit-960/runs")
    parser.add_argument("--epochs", type=int, default=60)
    parser.add_argument("--patience", type=int, default=15)
    parser.add_argument("--batch", type=int, default=4)
    parser.add_argument("--device", default="0")
    args = parser.parse_args()

    from ultralytics import YOLO

    model = YOLO(str(args.weights))
    model.train(
        data=str(args.data),
        epochs=args.epochs,
        patience=args.patience,
        imgsz=960,
        batch=args.batch,
        device=args.device,
        workers=0,
        project=str(args.project.resolve()),
        name=args.name,
        exist_ok=True,
        seed=42,
        deterministic=True,
        optimizer="AdamW",
        lr0=0.0005,
        lrf=0.05,
        cos_lr=True,
        warmup_epochs=3,
        amp=True,
        plots=True,
        hsv_h=0,
        hsv_s=0.2,
        hsv_v=0.25,
        degrees=3,
        translate=0.05,
        scale=0.3,
        fliplr=0,
        flipud=0,
        mosaic=0.5,
        close_mosaic=10,
        mixup=0,
    )


if __name__ == "__main__":
    main()
