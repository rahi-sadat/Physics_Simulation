# SPDX-License-Identifier: AGPL-3.0-only
"""Train the mechanics detector on the GPU from the mixed lists built by build_mixed_training.py,
then score it on the held-out real test images.

    <python with CUDA PyTorch + Ultralytics> tools/train_mechanics_gpu.py

Augmentation is ON (unlike backend.tools.mechanics.train): scale/translate/colour/mosaic
help a synthetic-trained model cope with real photos and scans. Horizontal flips stay
off (they mirror text); the generator already draws mirrored scenes.
"""

import argparse
import ctypes
import json
import os
from pathlib import Path
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[1]


def keep_awake(on=True):
    if sys.platform == "win32":
        ctypes.windll.kernel32.SetThreadExecutionState(0x80000000 | (0x00000001 if on else 0))


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--data", default=".cache/mech-train-v3/data/data.yaml")
    p.add_argument("--model", default="models/yolo26s.pt")
    p.add_argument("--project", default=".cache/mech-train-v3")
    p.add_argument("--name", default="yolo26s-960")
    p.add_argument("--imgsz", type=int, default=960)
    p.add_argument("--epochs", type=int, default=100)
    p.add_argument("--patience", type=int, default=25)
    p.add_argument("--batch", type=int, default=6)
    p.add_argument("--device", default="0")
    p.add_argument("--workers", type=int, default=0, help="0 = load data in the main process (needs least RAM)")
    p.add_argument("--resume", action="store_true", help="continue <project>/<name>/weights/last.pt")
    a = p.parse_args()
    os.environ.setdefault("YOLO_OFFLINE", "true")
    import torch
    from ultralytics import YOLO

    print(f"torch {torch.__version__} cuda={torch.cuda.is_available()}", flush=True)
    keep_awake(True)
    try:
        if a.resume:  # continue an interrupted run; Ultralytics restores its settings and epoch
            model = YOLO(str(ROOT / a.project / a.name / "weights" / "last.pt"))
            model.train(resume=True, device=a.device, batch=a.batch, workers=a.workers)
        else:
            model = YOLO(str(ROOT / a.model))
            model.train(
                data=str(ROOT / a.data), imgsz=a.imgsz, epochs=a.epochs, patience=a.patience,
                batch=a.batch, device=a.device, workers=a.workers, project=str(ROOT / a.project), name=a.name,
                exist_ok=False, seed=42, deterministic=False, amp=True, plots=True, cache=False,
                optimizer="AdamW", lr0=0.001, cos_lr=True,
                # augmentation
                mosaic=0.5, close_mosaic=10, mixup=0.0, scale=0.35, translate=0.1, degrees=3.0,
                perspective=0.0003, shear=1.0, fliplr=0.0, flipud=0.0, hsv_h=0.015, hsv_s=0.5, hsv_v=0.35,
            )
        best = Path(model.trainer.save_dir) / "weights" / "best.pt"
    finally:
        keep_awake(False)
    out = ROOT / a.project / f"{a.name}-eval"
    for splits, tag in ((["test"], "real-test"), (["train", "val", "test"], "real-all60")):
        subprocess.run([sys.executable, "-m", "backend.tools.mechanics.synth.eval_real", "--weights", str(best),
                        "--data", str(ROOT / "data/real_pool/mechanics_cvat60"), "--out", str(out / tag),
                        "--imgsz", str(a.imgsz), "--splits", *splits], cwd=ROOT, check=False,
                       env={**os.environ, "PYTHONPATH": str(ROOT)})
    print(json.dumps({"best": str(best), "reports": [str(out / t / "REPORT.md") for t in ("real-test", "real-all60")]}))


if __name__ == "__main__":
    main()
