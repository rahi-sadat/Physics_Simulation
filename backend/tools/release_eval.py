# SPDX-License-Identifier: AGPL-3.0-only
"""Frozen release test: run unseen figures through the real upload pipeline.

The test set lives in data/release-test (see its README). It is frozen once, before
any results are looked at, and every later run checks that the images are unchanged.

    .venv\\Scripts\\python.exe -m backend.tools.release_eval freeze
    .venv\\Scripts\\python.exe -m backend.tools.release_eval run

`freeze` records each image's SHA-256, the date and the app commit in manifest.json,
and checks that no image is a copy or near-copy of an image used during development.
`run` refuses to start if an image was added, removed or changed after freezing. It
writes results.json (every figure) and results.md (the summary tables).
"""

import argparse
import datetime
import hashlib
import json
import os
import statistics
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
TEST = ROOT / "data/release-test"
IMAGES = TEST / "images"
SUFFIXES = {".png", ".jpg", ".jpeg", ".webp"}
DOMAINS = ("circuit", "optics", "mechanics")
# Images the developers saw while building the system. A test image must not match any.
DEVELOPMENT = [ROOT / "data", ROOT / "fixtures", ROOT / "frontend/public", ROOT / "backend/tests"]


def sha256(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def images():
    return sorted(p for p in IMAGES.glob("*") if p.suffix.lower() in SUFFIXES)


def commit():
    try:
        return subprocess.run(["git", "rev-parse", "--short", "HEAD"], cwd=ROOT, capture_output=True,
                              text=True, check=True).stdout.strip()
    except (OSError, subprocess.CalledProcessError):
        return None


def load_gold():
    path = TEST / "gold.json"
    gold = json.loads(path.read_text(encoding="utf-8"))
    by_file = {row["file"]: row for row in gold["figures"]}
    for row in gold["figures"]:
        if row["domain"] not in DOMAINS:
            raise SystemExit(f"{row['file']}: domain must be one of {DOMAINS}")
    return by_file


def development_images():
    for folder in DEVELOPMENT:
        for path in folder.rglob("*"):
            if path.suffix.lower() in SUFFIXES and TEST not in path.parents:
                yield path


def freeze(args):
    from ..core.leakage import check_frozen

    test = images()
    if not test:
        raise SystemExit(f"No images in {IMAGES.relative_to(ROOT)}")
    manifest_path = TEST / "manifest.json"
    if manifest_path.exists() and not args.force:
        raise SystemExit("Already frozen. A frozen set must not change; use --force only to restart "
                         "before any results were looked at.")
    gold = load_gold()
    missing = [p.name for p in test if p.name not in gold]
    extra = sorted(set(gold) - {p.name for p in test})
    if missing or extra:
        raise SystemExit(f"gold.json must list every image exactly. Missing: {missing}. No image: {extra}")
    print(f"Checking {len(test)} images against development images...")
    collisions = check_frozen(list(development_images()), test)
    if collisions:
        for c in collisions:
            print("  overlap:", Path(c["test"]).name, "~", Path(c["training"]).relative_to(ROOT),
                  "(exact copy)" if c["exact"] else "(near copy)")
        raise SystemExit("Replace the overlapping images, then freeze again.")
    manifest = {
        "purpose": "Release test set. Never used for training, tuning or debugging.",
        "frozen": datetime.date.today().isoformat(),
        "app_commit": commit(),
        "count": len(test),
        "images": [{"file": p.name, "sha256": sha256(p)} for p in test],
    }
    manifest_path.write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8")
    print(f"Frozen {len(test)} images; no overlap with development images.")


def quantities(node, out):
    """Every value the app reports, as dicts with number/unit/status."""
    if isinstance(node, dict):
        if "number" in node and "status" in node:
            out.append(node)
        for value in node.values():
            quantities(value, out)
    elif isinstance(node, list):
        for value in node:
            quantities(value, out)
    return out


def kinds(result):
    found = set()
    scene = result.get("scene") or {}
    netlist = result.get("netlist") or {}
    found.update(c.get("type") for c in netlist.get("components", []))
    found.update(e.get("kind") for e in scene.get("elements", []))
    found.update(b.get("type") for b in scene.get("bodies", []))
    found.update(s.get("type") for s in scene.get("surfaces", []))
    found.add(scene.get("archetype"))
    return {k for k in found if k}


def is_live(domain, result):
    if result.get("state") in {"review", "failed", "error"}:
        return False
    if domain == "circuit":
        return bool(result.get("netlist", {}).get("components")) and bool(result.get("solution"))
    scene = result.get("scene") or {}
    return bool(scene.get("elements") or scene.get("bodies"))


def score_values(expected, reported, tolerance):
    matched = []
    for value in expected:
        hit = any(abs(q["number"] - value) <= tolerance * max(abs(value), 1e-9) for q in reported
                  if isinstance(q.get("number"), (int, float)) and q.get("status") == "given")
        matched.append(hit)
    return matched


def evaluate(client, path, gold, tolerance):
    row = {"file": path.name, "domain": gold["domain"], "kind": gold.get("kind"),
           "found": False, "domain_correct": False, "kind_correct": None, "live": False,
           "values_expected": len(gold.get("values", [])), "values_read": 0, "seconds": None}
    start = time.perf_counter()
    document = client.post("/api/doc", files={"image": (path.name, path.read_bytes(), "image/png")}).json()
    figures = client.post(f"/api/doc/{document['doc_id']}/page/0/figures").json().get("figures", [])
    row["figures_found"] = len(figures)
    if not figures:
        row["seconds"] = time.perf_counter() - start
        return row
    row["found"] = True
    figure = max(figures, key=lambda f: (f["bbox"][2] - f["bbox"][0]) * (f["bbox"][3] - f["bbox"][1]))
    row["domain_found"] = figure["domain"]
    row["domain_correct"] = figure["domain"] == gold["domain"]
    result = client.post(figure["prepare_url"] + "&domain=" + gold["domain"]).json()
    row["seconds"] = time.perf_counter() - start
    row["state"] = result.get("state")
    row["reason"] = result.get("reason")
    row["live"] = is_live(gold["domain"], result)
    found_kinds = kinds(result)
    row["kinds_found"] = sorted(found_kinds)
    if gold.get("kind"):
        row["kind_correct"] = gold["kind"] in found_kinds
    reported = quantities(result, [])
    row["values_reported"] = len(reported)
    row["values_assumed"] = sum(q.get("status") != "given" for q in reported)
    matched = score_values(gold.get("values", []), reported, tolerance)
    row["values_read"] = sum(matched)
    row["values_missed"] = [v for v, hit in zip(gold.get("values", []), matched) if not hit]
    return row


def share(rows, key):
    n = len(rows)
    k = sum(bool(r[key]) for r in rows)
    return f"{k} / {n} ({100 * k / n:.0f}%)" if n else "–"


def summary(rows, manifest, tolerance):
    lines = ["# Release test results", "",
             f"Frozen {manifest['frozen']} at app commit `{manifest['app_commit']}`; "
             f"run {datetime.date.today().isoformat()} at `{commit()}`. "
             f"Figures: {len(rows)}. A value counts as read when the app reports it as given "
             f"(not assumed) within {tolerance:.0%} of the printed value.", "",
             "| Domain | Figures | Figure found | Domain right | Main element right | Became live | Values read | Median seconds |",
             "| --- | --- | --- | --- | --- | --- | --- | --- |"]
    for domain in DOMAINS + ("all",):
        part = rows if domain == "all" else [r for r in rows if r["domain"] == domain]
        if not part:
            continue
        with_kind = [r for r in part if r["kind_correct"] is not None]
        expected = sum(r["values_expected"] for r in part)
        read = sum(r["values_read"] for r in part)
        values = f"{read} / {expected} ({100 * read / expected:.0f}%)" if expected else "–"
        seconds = statistics.median(r["seconds"] for r in part if r["seconds"] is not None)
        lines.append(f"| {domain} | {len(part)} | {share(part, 'found')} | {share(part, 'domain_correct')} | "
                     f"{share(with_kind, 'kind_correct') if with_kind else '–'} | {share(part, 'live')} | "
                     f"{values} | {seconds:.1f} |")
    lines += ["", "## Figures that did not fully work", "",
              "| File | Domain | Found as | Live | Values missed | Reason |", "| --- | --- | --- | --- | --- | --- |"]
    for r in rows:
        if not (r["domain_correct"] and r["live"] and not r.get("values_missed") and r["kind_correct"] is not False):
            lines.append(f"| {r['file']} | {r['domain']} | {r.get('domain_found', 'not found')} | "
                         f"{'yes' if r['live'] else 'no'} | {r.get('values_missed', '')} | {r.get('reason') or ''} |")
    return "\n".join(lines) + "\n"


def run(args):
    manifest = json.loads((TEST / "manifest.json").read_text(encoding="utf-8"))
    frozen = {row["file"]: row["sha256"] for row in manifest["images"]}
    current = {p.name: sha256(p) for p in images()}
    if current != frozen:
        changed = sorted(set(frozen) ^ set(current) | {f for f in frozen if current.get(f, frozen[f]) != frozen[f]})
        raise SystemExit(f"The frozen set changed: {changed}. Restore the original images.")
    gold = load_gold()
    os.environ.setdefault("OPTICS_SAM", "0")
    from fastapi.testclient import TestClient
    from ..app.server import app

    rows = []
    with TestClient(app) as client:
        for i, path in enumerate(images(), 1):
            row = evaluate(client, path, gold[path.name], args.tolerance)
            rows.append(row)
            print(f"[{i}/{len(current)}] {path.name}: {row['domain']} found={row['found']} "
                  f"live={row['live']} values {row['values_read']}/{row['values_expected']}", flush=True)
    (TEST / "results.json").write_text(json.dumps(rows, indent=2) + "\n", encoding="utf-8")
    text = summary(rows, manifest, args.tolerance)
    (TEST / "results.md").write_text(text, encoding="utf-8")
    sys.stdout.reconfigure(encoding="utf-8")
    print(text)


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = parser.add_subparsers(dest="command", required=True)
    f = sub.add_parser("freeze", help="record hashes and check for overlap with development images")
    f.add_argument("--force", action="store_true")
    r = sub.add_parser("run", help="run every frozen figure through the pipeline")
    r.add_argument("--tolerance", type=float, default=0.02)
    args = parser.parse_args()
    {"freeze": freeze, "run": run}[args.command](args)


if __name__ == "__main__":
    main()
