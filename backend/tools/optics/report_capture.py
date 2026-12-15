# SPDX-License-Identifier: AGPL-3.0-only
"""Capture every pipeline stage for one figure, for the teacher report.

Usage: python tools/report_capture.py <image> <out_dir>
Writes stage data (stages.json) and raw stage images into out_dir.
"""
import base64
import hashlib
import json
import sys
import time
from pathlib import Path

import cv2
import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from backend import analysis  # noqa: E402
from backend.rays import vectorize  # noqa: E402
from backend.segmentation import SAM  # noqa: E402

src, out = Path(sys.argv[1]), Path(sys.argv[2])
out.mkdir(parents=True, exist_ok=True)
image = cv2.imread(str(src))
h, w = image.shape[:2]
data = {"file": src.name, "width": w, "height": h, "bytes": src.stat().st_size,
        "sha256": hashlib.sha256(src.read_bytes()).hexdigest()}
cv2.imwrite(str(out / "s01_input.png"), image)

# detector input exactly as Ultralytics prepares it for imgsz=960
from ultralytics.data.augment import LetterBox  # noqa: E402
boxed = LetterBox((960, 960), auto=True, stride=32)(image=image)
cv2.imwrite(str(out / "s02_detector_input.png"), boxed)
data["detector_input"] = list(boxed.shape[:2][::-1])

timings = {}
t = time.perf_counter(); detections = analysis.detect(image); timings["detect"] = time.perf_counter() - t
t = time.perf_counter(); readings = analysis.read_text(image); timings["ocr"] = time.perf_counter() - t
geo = analysis.geometry(image, detections)
analysis.associate(geo["elements"], readings, w)
t = time.perf_counter(); segments = vectorize(image, [r["bbox"] for r in readings]); timings["vectorize"] = time.perf_counter() - t
prompts = analysis.sam_prompts(geo["elements"], detections)
t = time.perf_counter(); masks = SAM.masks(image, prompts) or {}; timings["sam"] = time.perf_counter() - t
scene = analysis.compile_scene(geo["elements"], w, h)
data.update(detections=detections, readings=readings, axis=geo["axis"], scene=scene,
            segments=segments, masks={k: {"bbox": v["bbox"], "score": v["score"]} for k, v in masks.items()},
            sam_device=SAM.device, timings=timings)
for k, v in masks.items():
    m = cv2.imdecode(np.frombuffer(base64.b64decode(v["png"]), np.uint8), cv2.IMREAD_GRAYSCALE)
    cv2.imwrite(str(out / f"mask_{k.replace(':', '_')}.png"), m)

# full pipeline once more through the public entry point, to confirm it matches
report = analysis.analyze(image, lambda *a: None)
data["analyze_scene"] = report["scene"]
data["analyze_outcomes"] = report["outcomes"]
(out / "stages.json").write_text(json.dumps(data, indent=1, default=float), encoding="utf-8")
print(json.dumps({k: data[k] for k in ("width", "height", "detector_input", "timings", "sam_device")}, default=float))
print("detections", [(d["kind"], round(d["confidence"], 3)) for d in detections])
print("readings", [(r["text"], r.get("role"), r.get("outcome")) for r in readings])
e = scene["elements"][0]
print("element", {k: e.get(k) for k in ("kind", "x", "y", "focal", "object_arrow", "image_arrow", "physical_focal", "provenance")})
print("segments", len(segments), "dashed", sum(s["dashed"] for s in segments), "masks", list(masks))
