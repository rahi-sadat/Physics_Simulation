# SPDX-License-Identifier: AGPL-3.0-only
"""Resume an interrupted mechanics training run (Ultralytics last.pt), optionally on the GPU.

Keeps Windows awake while it runs: a sleeping laptop silently freezes training.

    <python with CUDA torch> tools/resume_mechanics_training.py --run .cache/mech-train-v2 --device 0
"""

import argparse
import ctypes
import os
from pathlib import Path
import sys


def keep_awake(on=True):
    if sys.platform == "win32":
        ES_CONTINUOUS, ES_SYSTEM_REQUIRED = 0x80000000, 0x00000001
        ctypes.windll.kernel32.SetThreadExecutionState(ES_CONTINUOUS | (ES_SYSTEM_REQUIRED if on else 0))


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--run", default=".cache/mech-train-v2", type=Path)
    p.add_argument("--device", default="0")
    p.add_argument("--batch", type=int, default=16)
    a = p.parse_args()
    os.environ.setdefault("YOLO_OFFLINE", "true")
    import torch
    from ultralytics import YOLO

    last = (a.run / "run/fine_tune/weights/last.pt").resolve(strict=True)
    print(f"torch {torch.__version__}  cuda={torch.cuda.is_available()}  "
          f"{torch.cuda.get_device_name(0) if torch.cuda.is_available() else 'CPU'}", flush=True)
    if a.device != "cpu" and not torch.cuda.is_available():
        raise SystemExit("CUDA is not available in this Python; use a CUDA build of torch or --device cpu")
    keep_awake(True)
    try:
        YOLO(str(last)).train(resume=True, device=a.device, batch=a.batch, workers=2)
    finally:
        keep_awake(False)


if __name__ == "__main__":
    main()
