# SPDX-License-Identifier: AGPL-3.0-only
"""Route every image in labelled folders and report domain accuracy.

Usage: python tools/eval_routing.py D:/optics_images=optics D:/mecha_images=mechanics
"""
import json
import sys
from pathlib import Path

import cv2
import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from backend.page.figures import find_figures  # noqa: E402

EXTS = {".png", ".jpg", ".jpeg", ".webp", ".bmp"}


def main(args):
    rows, wrong = [], 0
    for arg in args:
        folder, expected = arg.rsplit("=", 1)
        for path in sorted(Path(folder).iterdir()):
            if path.suffix.lower() not in EXTS:
                continue
            img = cv2.imdecode(np.fromfile(str(path), np.uint8), cv2.IMREAD_COLOR)
            if img is None:
                continue
            figs = find_figures(img)
            domains = [f["domain"] for f in figs]
            main_dom = max(figs, key=lambda f: (f["bbox"][2]-f["bbox"][0])*(f["bbox"][3]-f["bbox"][1]))["domain"]
            ok = main_dom == expected
            wrong += not ok
            rows.append({"file": path.name, "expected": expected, "got": main_dom, "all": domains,
                         "scores": [f["scores"] for f in figs]})
            print(("OK  " if ok else "BAD ") + f"{expected:9s} {main_dom:9s} {domains} {path.name}  {[f['scores'] for f in figs]}", flush=True)
    print(f"\n{len(rows)-wrong}/{len(rows)} correct")
    return rows


if __name__ == "__main__":
    out = main(sys.argv[1:])
    Path("routing_eval.json").write_text(json.dumps(out, indent=1))
