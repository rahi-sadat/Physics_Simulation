# SPDX-License-Identifier: AGPL-3.0-only
"""Run Living Physics on the benchmark figures the same way the page API does.

find figures -> route -> (print sample for photo circuits) -> run_analysis -> reconstruction check.
Writes one JSON per image to system_runs/<run>/ and a summary.json.

Usage: .venv\\Scripts\\python.exe docs\\ai-sim-benchmark\\run_system.py <images folder> <run name>
"""

import json
import sys
import time
from pathlib import Path

import cv2

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

from backend.app.analysis import run_analysis  # noqa: E402
from backend.core.preprocess import decode  # noqa: E402
from backend.domains import get  # noqa: E402
from backend.page.circuit_region import printed_circuit_sample  # noqa: E402
from backend.page.figures import find_figures  # noqa: E402
from backend.page.suitability import reconstruction_issue  # noqa: E402

IMAGES = [
    "1 (14).png", "1 (22).png", "1 (40).png", "1 (41).png",
    "photo_3_2026-11-25_00-07-38.jpg", "photo_9_2026-11-25_00-07-39.jpg",
    "Screenshot 2026-11-27 013023.png", "Screenshot 2026-11-27 014239.png",
    # images with no AI simulation, run for completeness
    "Screenshot 2026-11-27 000241.png", "1 (30).png", "1 (44) - Copy.png", "1 (55).png",
    "photo_12_2026-11-25_00-07-39.jpg",
]


def main():
    src, run = Path(sys.argv[1]), sys.argv[2]
    out = Path(__file__).with_name("system_runs") / run
    out.mkdir(parents=True, exist_ok=True)
    summary = []
    for name in IMAGES:
        data = (src / name).read_bytes()
        page = decode(data, 0)
        if isinstance(page, tuple):
            page = page[0]
        t0 = time.perf_counter()
        figures = find_figures(page)
        t_find = time.perf_counter() - t0
        record = {"image": name, "find_seconds": t_find, "figures": []}
        for f in figures:
            entry = {k: f.get(k) for k in ("id", "bbox", "domain", "printed_circuit_crop")}
            if f.get("domain") in {"circuit", "mechanics", "optics"}:
                x, y, r, b = f["bbox"]
                crop = page[y:b, x:r]
                if f["domain"] == "circuit" and f.get("printed_circuit_crop"):
                    crop = printed_circuit_sample(crop, page.shape[0])
                if f["domain"] != "optics" and max(crop.shape[:2]) > 1800:
                    s = 1800 / max(crop.shape[:2])
                    crop = cv2.resize(crop, None, fx=s, fy=s, interpolation=cv2.INTER_AREA)
                t1 = time.perf_counter()
                result = run_analysis(crop, None, "en", "auto", domain=get(f["domain"]))
                entry["analysis_seconds"] = time.perf_counter() - t1
                entry["reconstruction_issue"] = reconstruction_issue(f["domain"], result)
                entry["result"] = result
            record["figures"].append(entry)
        record["total_seconds"] = time.perf_counter() - t0
        (out / (Path(name).stem + ".json")).write_text(
            json.dumps(record, indent=1, default=str, allow_nan=True), encoding="utf-8"
        )
        summary.append({
            "image": name,
            "seconds": round(record["total_seconds"], 2),
            "figures": [
                {"domain": e["domain"], "issue": e.get("reconstruction_issue")}
                for e in record["figures"]
            ],
        })
        print(json.dumps(summary[-1], ensure_ascii=False), flush=True)
    (out / "summary.json").write_text(json.dumps(summary, indent=1), encoding="utf-8")


if __name__ == "__main__":
    main()
