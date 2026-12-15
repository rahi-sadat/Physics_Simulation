# SPDX-License-Identifier: AGPL-3.0-only
"""Per-archetype stage diagnosis on synthetic images. Synthetic, never real accuracy.

For each manifest record the full mechanics pipeline runs with either the configured
local checkpoint (``--boxes model``) or the dataset's own labels as a controlled
detector (``--boxes gold``). OCR is either disabled or the generator's printed label
strings (``--ocr oracle``, only where ``scenes/`` exist). The report counts how many
images reach each stage and the most common contradiction strings reported for the
expected archetype. Nothing here reads a filename or hash to decide a result.
"""

import argparse
from collections import Counter, defaultdict
import json
import os
from pathlib import Path
import subprocess
import time

import cv2

from .common import (
    ARCHETYPES,
    NAMES,
    contained,
    load_dataset,
    read_labels,
    relative_file,
    write_json,
    ROOT,
)

STAGES = ("detect", "geometry", "associate", "archetype", "validate", "simulate")


def simulate(scenes):
    """Run the product TypeScript BindingEngine on each scene (pinned local tsx)."""
    cli = ROOT / "frontend/node_modules/tsx/dist/cli.mjs"
    if not cli.is_file():
        raise ValueError("Install the pinned frontend dependencies to run the solver stage")
    run = subprocess.run(
        ["node", str(cli), str(ROOT / "frontend/scripts/mechanics-simulate.ts")],
        input=json.dumps(scenes),
        text=True,
        encoding="utf-8",
        capture_output=True,
        cwd=ROOT / "frontend",
        check=True,
        timeout=600,
    )
    return json.loads(run.stdout)


def gold_detector(rows):
    from ...domains.mechanics.detect import Detection

    boxes = [
        Detection(f"G{i + 1}", NAMES[cls], [float(v) for v in box])
        for i, (cls, box) in enumerate(rows)
    ]

    def detector(image, check=lambda: None):
        check()
        return [Detection(d.id, d.type, list(d.bbox), d.confidence) for d in boxes]

    return detector


def oracle_reader(scene_path):
    texts = []
    if scene_path and scene_path.is_file():
        scene = json.loads(scene_path.read_text(encoding="utf-8"))
        for a in scene["annotations"]:
            g = a["geometry"]
            if a["type"] == "label" and g.get("text") and g.get("bbox"):
                texts.append(dict(text=g["text"], bbox=list(g["bbox"]), confidence=1.0))

    def reader(image, **kwargs):
        kwargs["check"]()
        return [dict(t) for t in texts], []

    return reader


def silent_reader(image, **kwargs):
    kwargs["check"]()
    return [], []


def stages_reached(result, expected):
    scene = result["scene"]
    diagnostics = result["diagnostics"]
    assignments = diagnostics.get("assignments", [])
    return {
        "detect": bool(diagnostics.get("detections")),
        "geometry": bool(scene["bodies"]),
        "associate": any(r.get("accepted") for r in assignments),
        "archetype": scene["archetype"] == expected,
        "validate": scene["archetype"] == expected and scene["meta"]["provenance"] != "unsupported",
        "simulate": False,  # filled by the TypeScript solver after the loop
    }


def diagnose(
    root,
    *,
    split="val",
    boxes="model",
    ocr="none",
    limit=None,
    weights=None,
    style=None,
    strict=False,
):
    root = Path(root).resolve()
    manifest = load_dataset(root)
    records = [r for r in manifest["records"] if r["split"] == split and not r.get("replay")]
    if style:
        records = [r for r in records if r.get("style") == style]
    if limit:
        records = records[:limit]
    if not records:
        raise ValueError("No images in the requested partition")
    if boxes == "model" and weights:
        os.environ["MECHANICS_MODEL"] = str(Path(weights).resolve())
    from ...domains.mechanics.engine import analyze_mechanics_page
    from ...domains.mechanics.detect import checkpoint_readiness

    per = defaultdict(
        lambda: {"images": 0, **{s: 0 for s in STAGES}, "moves": 0, "tentative": 0, "forced": 0}
    )
    contradictions = defaultdict(Counter)
    wrong = defaultdict(Counter)
    reasons = defaultdict(Counter)
    warnings = defaultdict(Counter)
    rows = []
    scenes = []
    seconds = []
    for row in records:
        image_path = relative_file(root, row["image"])
        image = cv2.imread(str(image_path))
        h, w = image.shape[:2]
        expected = row["archetype"]
        detector = None
        if boxes == "gold":
            detector = gold_detector(read_labels(relative_file(root, row["label"]), w, h))
        scene_path = root / "scenes" / (Path(row["image"]).stem + ".json")
        reader = oracle_reader(scene_path) if ocr == "oracle" else silent_reader
        start = time.perf_counter()
        result = analyze_mechanics_page(
            image,
            {"style": "printed", "always_simulate": not strict},
            detector=detector,
            text_reader=reader,
        )
        seconds.append(time.perf_counter() - start)
        reached = stages_reached(result, expected)
        scenes.append(result["scene"])
        entry = per[expected]
        entry["images"] += 1
        for stage, ok in reached.items():
            entry[stage] += int(ok)
        if any(w["code"] == "tentative_interpretation" for w in result["warnings"]):
            entry["tentative"] += 1
        if any(w["code"] == "forced_interpretation" for w in result["warnings"]):
            entry["forced"] += 1
        hypothesis = next(
            (h for h in result["diagnostics"].get("hypotheses", []) if h["archetype"] == expected),
            None,
        )
        if hypothesis:
            contradictions[expected].update(hypothesis["contradictions"])
        if result["scene"]["archetype"] != expected:
            wrong[expected][result["scene"]["archetype"]] += 1
        if result["reason"]:
            reasons[expected][result["reason"][:120]] += 1
        warnings[expected].update(w["code"] for w in result["warnings"])
        rows.append(
            dict(
                image=row["image"],
                expected=expected,
                archetype=result["scene"]["archetype"],
                provenance=result["provenance"],
                readiness=result["readiness"]["status"],
                stages=reached,
                detections=len(result["diagnostics"].get("detections", [])),
                detected_classes=sorted(
                    {d["type"] for d in result["diagnostics"].get("detections", [])}
                ),
                reason=result["reason"],
                contradictions=hypothesis["contradictions"] if hypothesis else None,
                recognition=result["diagnostics"].get("recognition"),
            )
        )
    # Simulates: the expected archetype validated and the browser's own solver
    # produces a run. Moves: a body actually moves in that run without input
    # (an equal-mass Atwood machine at rest correctly does not).
    solver = defaultdict(Counter)
    for row, outcome in zip(rows, simulate(scenes)):
        row["solver"] = outcome
        ok = row["stages"]["validate"] and outcome["supported"]
        row["stages"]["simulate"] = ok
        per[row["expected"]]["simulate"] += int(ok)
        per[row["expected"]]["moves"] += int(ok and outcome["moved"])
        if row["stages"]["validate"] and not ok:
            solver[row["expected"]][outcome["reason"]] += 1
        elif ok and not outcome["moved"]:
            solver[row["expected"]]["at_rest"] += 1
    return {
        "domain": "mechanics",
        "origin": manifest["origin"],
        "label": "synthetic stage diagnosis, not real accuracy",
        "dataset": str(root),
        "split": split,
        "boxes": boxes,
        "ocr": ocr,
        "checkpoint": checkpoint_readiness() if boxes == "model" else None,
        "images": len(rows),
        "seconds_per_image_median": sorted(seconds)[len(seconds) // 2],
        "per_archetype": {
            a: {
                **per[a],
                "contradictions": contradictions[a].most_common(6),
                "wrong_archetypes": dict(wrong[a]),
                "reasons": reasons[a].most_common(3),
                "warnings": warnings[a].most_common(8),
                "solver_refusals": dict(solver[a]),
            }
            for a in ARCHETYPES
            if per[a]["images"]
        },
        "records": rows,
    }


def markdown(report):
    lines = [
        "| Archetype | Images | Detect | Geometry | Associate | Archetype | Validate | Simulates | Moves | Tentative | Forced | Most common contradictions for the expected archetype |",
        "| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | --- |",
    ]
    for name, entry in report["per_archetype"].items():
        common = "; ".join(f"{text} ({n})" for text, n in entry["contradictions"][:3]) or "none"
        lines.append(
            f"| {name} | {entry['images']} | {entry['detect']} | {entry['geometry']} | "
            f"{entry['associate']} | {entry['archetype']} | {entry['validate']} | "
            f"{entry['simulate']} | {entry['moves']} | {entry['tentative']} | "
            f"{entry['forced']} | {common} |"
        )
    return "\n".join(lines)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--dataset", required=True, type=Path)
    parser.add_argument("--split", default="val")
    parser.add_argument("--boxes", choices=["model", "gold"], default="model")
    parser.add_argument("--ocr", choices=["none", "oracle"], default="none")
    parser.add_argument("--weights", type=Path)
    parser.add_argument("--style")
    parser.add_argument("--limit", type=int)
    parser.add_argument("--strict", action="store_true", help="disable always-simulate completion")
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()
    report = diagnose(
        args.dataset,
        split=args.split,
        boxes=args.boxes,
        ocr=args.ocr,
        limit=args.limit,
        weights=args.weights,
        style=args.style,
        strict=args.strict,
    )
    write_json(contained(args.out), report)
    print(markdown(report))


if __name__ == "__main__":
    main()
