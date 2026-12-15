# SPDX-License-Identifier: AGPL-3.0-only
"""Run real diagrams through the full mechanics pipeline and the browser solver.

    python -m backend.tools.mechanics.diagnose_real --images data/real_pool/mechanics_cvat60/images \
        --out .cache/mech-real-diagnosis

Uses the configured detector (models/mechanics.pt) and the real hybrid OCR. For each
image it records the archetype read, whether the browser's BindingEngine simulates and
moves it, which values were printed (OCR) versus assumed, and every assumed part.
The expected system comes from the file name or, for unnamed images, from the
annotated objects; it is only used for scoring, never passed to the pipeline.
Scenes are saved so they can be opened in the browser.
"""

import argparse
import json
from collections import Counter
from pathlib import Path
import time

import cv2

from .common import NAMES, write_json
from .diagnose_synthetic import simulate

SUFFIXES = {".png", ".jpg", ".jpeg", ".webp"}


def expected_system(path, labels_root=None):
    n = path.name.lower()
    for key, name in (
        ("pulley", "pulley"),
        ("pendul", "pendulum"),
        ("incline", "incline_block"),
        ("wedge", "incline_block"),
        ("slope", "incline_block"),
        ("project", "projectile"),
        ("launch", "projectile"),
        ("cliff", "projectile"),
        ("shuttle", "projectile"),
    ):
        if key in n:
            return name
    label = labels_root / path.parent.name / (path.stem + ".txt") if labels_root else None
    if label and label.is_file():
        names = {NAMES[int(r.split()[0])] for r in label.read_text().splitlines() if r.strip()}
        if "pulley" in names:
            return "pulley"
        if "bob" in names:
            return "pendulum"
        if "incline" in names:
            return "incline_block"
        if "trajectory_arc" in names or "arrow_velocity" in names:
            return "projectile"
    return None


def matches(expected, archetype):
    if expected == "pulley":
        return archetype in {"atwood", "table_pulley", "incline_pulley"}
    return expected == archetype


def summarise_values(scene):
    printed, assumed = {}, {}
    for key, value in scene["params"].items():
        row = (value["number"], value["unit"])
        (printed if value["source"] in {"ocr", "user"} else assumed)[key] = row
    for body in scene["bodies"]:
        m = body["mass"]
        if m["number"] is not None:
            (printed if m["source"] == "ocr" else assumed)[f"{body['id']}.mass"] = (
                m["number"],
                m["unit"],
            )
    return printed, assumed


def diagnose(images, out, labels_root=None, limit=None):
    from ...domains.mechanics.engine import analyze_mechanics_page
    from ...domains.mechanics.detect import checkpoint_readiness

    paths = sorted(p for p in Path(images).rglob("*") if p.suffix.lower() in SUFFIXES)[:limit]
    out = Path(out)
    (out / "scenes").mkdir(parents=True, exist_ok=True)
    rows, scenes = [], []
    for path in paths:
        image = cv2.imread(str(path))
        if image is None:
            continue
        start = time.perf_counter()
        result = analyze_mechanics_page(image, {"style": "auto", "lang": "en"})
        seconds = time.perf_counter() - start
        scene = result["scene"]
        printed, assumed = summarise_values(scene)
        assumed_parts = sorted(
            o["id"]
            for group in ("bodies", "surfaces", "links", "pulleys")
            for o in scene[group]
            if o["id"].startswith("assumed_")
        )
        expected = expected_system(path, labels_root)
        rows.append(
            dict(
                image=str(path),
                split=path.parent.name,
                expected=expected,
                archetype=scene["archetype"],
                correct_system=matches(expected, scene["archetype"]) if expected else None,
                provenance=result["provenance"],
                readiness=result["readiness"]["status"],
                detections=Counter(d["type"] for d in result["diagnostics"].get("detections", [])),
                texts=[t.get("text") for t in result["diagnostics"].get("texts", [])],
                printed_values=printed,
                assumed_values=assumed,
                assumed_parts=assumed_parts,
                warnings=[w["code"] for w in result["warnings"]],
                reason=result["reason"],
                seconds=round(seconds, 1),
            )
        )
        scenes.append(scene)
        (out / "scenes" / f"{path.stem}.json").write_text(
            json.dumps(result, ensure_ascii=False), encoding="utf-8"
        )
        print(
            f"{path.name[:48]:48s} {expected or '?':14s} -> {scene['archetype']:14s} "
            f"{result['provenance']:11s} printed={list(printed)} {seconds:.1f}s",
            flush=True,
        )
    for row, outcome in zip(rows, simulate(scenes)):
        row["solver"] = outcome
        row["simulates"] = outcome["supported"]
        row["moves"] = outcome["supported"] and outcome["moved"]
    report = dict(
        label="real diagrams, full pipeline (configured detector + hybrid OCR)",
        checkpoint=checkpoint_readiness(load=True),
        images=len(rows),
        simulates=sum(r["simulates"] for r in rows),
        moves=sum(r["moves"] for r in rows),
        correct_system=sum(bool(r["correct_system"]) for r in rows),
        no_assumed_parts=sum(not r["assumed_parts"] for r in rows),
        records=rows,
    )
    write_json(out / "report.json", report)
    lines = [
        f"# Real-diagram pipeline run — {len(rows)} images",
        "",
        f"Correct system {report['correct_system']}/{len(rows)} · simulates {report['simulates']} · "
        f"moves {report['moves']} · no assumed parts {report['no_assumed_parts']}",
        "",
        "| image | split | expected | read as | provenance | moves | printed values | assumed parts |",
        "|---|---|---|---|---|---|---|---|",
    ]
    for r in rows:
        lines.append(
            f"| {Path(r['image']).stem[:40]} | {r['split']} | {r['expected']} | {r['archetype']} | "
            f"{r['provenance']} | {'yes' if r['moves'] else 'no'} | "
            f"{', '.join(f'{k}={v[0]:g}' for k, v in r['printed_values'].items() if v[0] is not None) or '–'} | "
            f"{', '.join(r['assumed_parts']) or '–'} |"
        )
    (out / "REPORT.md").write_text("\n".join(lines) + "\n", encoding="utf-8")
    return report


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--images", required=True, type=Path)
    p.add_argument("--labels", type=Path, help="YOLO labels root, to name unnamed images' systems")
    p.add_argument("--out", required=True, type=Path)
    p.add_argument("--limit", type=int)
    a = p.parse_args()
    r = diagnose(a.images, a.out, a.labels, a.limit)
    print(
        json.dumps(
            {
                k: r[k]
                for k in ("images", "correct_system", "simulates", "moves", "no_assumed_parts")
            }
        )
    )


if __name__ == "__main__":
    main()
