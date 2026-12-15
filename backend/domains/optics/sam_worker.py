# SPDX-License-Identifier: AGPL-3.0-only
"""SAM 2 mask worker.

Runs in an environment that has SAM 2 + PyTorch (by default the repository's
.venv-sam, created by tools/setup_sam.ps1). The optics backend starts it once and talks JSON lines over
stdin/stdout:

  request : {"image": "<png path>", "prompts": [{"id": "object", "box": [x0,y0,x1,y1],
             "points": [[x, y], ...], "labels": [1, ...]}]}
  response: {"ok": true, "masks": {"object": {"bbox": [x0,y0,x1,y1], "png": "<base64>", "score": 0.93}}}

Each mask is returned cropped to its bounding box as a 1-bit PNG.
"""
import base64
import json
import os
import sys
import traceback

import cv2
import numpy as np

# The client passes both; defaults are the repository's bundled checkpoint and a
# pip-installed sam2 package (no source checkout needed).
SAM2_ROOT = os.environ.get("SAM2_ROOT", "")
CHECKPOINT = os.environ.get(
    "SAM2_CHECKPOINT",
    os.path.join(os.path.dirname(__file__), "..", "..", "..", "models", "sam2", "sam2.1_hiera_tiny.pt"),
)
CONFIG = os.environ.get("SAM2_CONFIG", "configs/sam2.1/sam2.1_hiera_t.yaml")


def load():
    if SAM2_ROOT and os.path.isdir(os.path.join(SAM2_ROOT, "sam2")):
        sys.path.insert(0, SAM2_ROOT)  # source checkout; otherwise the installed package
    import torch
    from sam2.build_sam import build_sam2
    from sam2.sam2_image_predictor import SAM2ImagePredictor

    device = "cuda" if torch.cuda.is_available() else "cpu"
    return SAM2ImagePredictor(build_sam2(CONFIG, CHECKPOINT, device=device)), device


def choose(masks, scores, ink, box):
    """Pick the candidate that best covers the drawn ink inside the prompt box.

    SAM's highest score is often a sub-part or the whole box on line art, so we
    score candidates by F1 against the non-paper pixels of the box instead.
    """
    x0, y0, x1, y1 = box
    region = np.zeros_like(ink)
    region[y0:y1 + 1, x0:x1 + 1] = 1
    target = ink & region
    best, best_f1 = None, -1.0
    for m, s in zip(masks, scores):
        m = m.astype(bool)
        tp = np.count_nonzero(m & target)
        if not tp:
            continue
        precision = tp / max(1, np.count_nonzero(m & ink))
        recall = tp / max(1, np.count_nonzero(target))
        spill = np.count_nonzero(m & ~region) / max(1, np.count_nonzero(m))
        f1 = 2 * precision * recall / (precision + recall) - spill
        if f1 > best_f1:
            best, best_f1 = (m, float(s)), f1
    return best


def encode(mask, score):
    """A mask cropped to its bounding box as a 1-bit PNG."""
    ys, xs = np.nonzero(mask)
    bx0, by0, bx1, by1 = int(xs.min()), int(ys.min()), int(xs.max()), int(ys.max())
    crop = mask[by0:by1 + 1, bx0:bx1 + 1].astype(np.uint8) * 255
    ok, png = cv2.imencode(".png", crop)
    return {"bbox": [bx0, by0, bx1, by1], "score": score,
            "png": base64.b64encode(png.tobytes()).decode()}


def watch_parent():
    """Exit when the server that started us is gone (a killed server must not leave a GPU process)."""
    import threading
    import time

    pid = int(os.environ.get("PHYS_PARENT_PID", "0") or 0)
    if not pid:
        return

    def alive():
        if os.name == "nt":
            import ctypes

            handle = ctypes.windll.kernel32.OpenProcess(0x00100000, False, pid)  # SYNCHRONIZE
            if not handle:
                return False
            try:
                return ctypes.windll.kernel32.WaitForSingleObject(handle, 0) == 0x102  # WAIT_TIMEOUT
            finally:
                ctypes.windll.kernel32.CloseHandle(handle)
        try:
            os.kill(pid, 0)
            return True
        except OSError:
            return False

    def loop():
        while alive():
            time.sleep(2)
        os._exit(0)

    threading.Thread(target=loop, daemon=True).start()


def main():
    watch_parent()
    try:
        predictor, device = load()
    except Exception as exc:  # report and exit; the backend falls back to classical CV
        print(json.dumps({"ok": False, "error": f"SAM 2 unavailable: {exc}"}), flush=True)
        return
    print(json.dumps({"ok": True, "ready": True, "device": device}), flush=True)
    for line in sys.stdin:
        try:
            request = json.loads(line)
            bgr = cv2.imread(request["image"], cv2.IMREAD_COLOR)
            rgb = np.ascontiguousarray(bgr[:, :, ::-1])
            predictor.set_image(rgb)
            gray = cv2.cvtColor(bgr, cv2.COLOR_BGR2GRAY)
            paper = np.median(np.concatenate([gray[0], gray[-1], gray[:, 0], gray[:, -1]]))
            ink = (np.abs(gray.astype(np.int16) - paper) > 14)
            out = {}
            h, w = gray.shape
            for prompt in request["prompts"]:
                box = [int(round(v)) for v in prompt["box"]]
                box = [max(0, box[0]), max(0, box[1]), min(w - 1, box[2]), min(h - 1, box[3])]
                kwargs = {"box": np.array(box, dtype=np.float32), "multimask_output": True}
                if prompt.get("points"):
                    kwargs["point_coords"] = np.array(prompt["points"], dtype=np.float32)
                    kwargs["point_labels"] = np.array(prompt.get("labels") or [1] * len(prompt["points"]), dtype=np.int32)
                masks, scores, _ = predictor.predict(**kwargs)
                if prompt.get("all"):
                    # The caller chooses (mechanics wants the compact body, not the
                    # candidate that best covers all ink in the box).
                    out[prompt["id"]] = {"candidates": [encode(m.astype(bool), float(s))
                                                        for m, s in zip(masks, scores) if m.any()]}
                    continue
                picked = choose(masks, scores, ink, box)
                if not picked:
                    continue
                out[prompt["id"]] = encode(*picked)
            print(json.dumps({"ok": True, "masks": out}), flush=True)
        except Exception as exc:
            print(json.dumps({"ok": False, "error": str(exc), "trace": traceback.format_exc(limit=3)}), flush=True)


if __name__ == "__main__":
    main()
