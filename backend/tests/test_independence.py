"""The imported circuit is local source and remains usable without its origin."""

import ast
import hashlib
import json
from pathlib import Path
import re
import subprocess
import sys
import tomllib

import numpy as np

ROOT = Path(__file__).resolve().parents[2]
UPSTREAM = "THE-FOOL-T/" + "circuit-sim"
# M1 explicitly authorizes these shared boundaries (plan-M1.md). M7 follows
# exact move mappings and checks algorithm structure; tests/assets stay hashed.
M1_SHARED_FILES = {
    "backend/app/analysis.py",
    "backend/app/jobs.py",
    "backend/app/main.py",
    "frontend/src/main.ts",
    "frontend/src/ui/upload.ts",
    "frontend/src/ui/canvas-editor.ts",
    "frontend/src/ui/text-inspector.ts",
    "frontend/src/i18n/en.json",
    "frontend/src/i18n/bn.json",
}
M1_LAYOUT_SNAPSHOTS = {
    f"frontend/browser-tests/layout.spec.ts-snapshots/{width}-{lang}-{theme}.png"
    for width in (1440, 1024, 390)
    for lang in ("en", "bn")
    for theme in ("light", "dark")
}
# Bundle packaging can evolve independently of the preserved circuit algorithms.
BUNDLE_PACKAGING_FILES = {"backend/tools/check_models.py"}
# Living Physics merge (docs/living-physics/MERGE.md): the page explorer owns "/", so the
# circuit/mechanics lab moved to /lab.html and these specs navigate there. Only their
# navigation targets changed; every circuit algorithm file stays pinned.
LIVING_PHYSICS_ENTRY_FILES = {
    f"frontend/browser-tests/{name}.spec.ts"
    for name in (
        "canvas-editor",
        "export-qa",
        "flow",
        "layout-states",
        "layout",
        "mobile-zoom",
        "ocr-timeout",
        "ocr",
        "privacy",
        "quick-controls",
        "robustness",
        "semantics",
        "trace",
        "upload-recovery",
        "upload",
        "workspace",
    )
}


def tracked_files():
    output = subprocess.check_output(["git", "ls-files", "-z"], cwd=ROOT)
    return [ROOT / name for name in output.decode("utf-8").split("\0") if name]


def test_no_upstream_remote_submodule_or_linked_source():
    assert not (ROOT / ".gitmodules").exists()
    remotes = subprocess.check_output(["git", "remote", "-v"], cwd=ROOT).decode()
    assert UPSTREAM.lower() not in remotes.lower()
    for path in tracked_files():
        assert path.resolve().is_relative_to(ROOT)
        assert not path.is_symlink(), path


def test_runtime_bundle_has_no_machine_state_or_external_source_dependency():
    model_formats = {".pt", ".pth", ".onnx", ".npz", ".ckpt", ".safetensors"}
    for path in tracked_files():
        relative = path.relative_to(ROOT)
        if path.suffix.lower() in model_formats:
            assert relative.parts[0] == "models", relative
        assert not {".venv", "node_modules", ".cache", "dist"}.intersection(relative.parts)
        assert path.name != ".env", relative
    project = tomllib.loads((ROOT / "pyproject.toml").read_text(encoding="utf-8"))
    assert project["project"]["name"] == "augphys"
    requirements = (ROOT / "requirements.txt").read_text(encoding="utf-8").lower()
    assert "circuit-sim" not in requirements
    assert "git+" not in requirements


def test_upstream_checkout_references_are_consolidated_in_import_note():
    remote = re.compile(r"https?://github[.]com/" + re.escape(UPSTREAM), re.I)
    checkout = re.compile(r"[A-Z]:[/\\]+Circuit Simu[/\\]+circuit_sim", re.I)
    for path in tracked_files():
        if path == ROOT / "docs/IMPORT.md":
            continue
        if path.suffix.lower() in {".pt", ".pth", ".onnx"}:
            continue
        try:
            text = path.read_text(encoding="utf-8")
        except UnicodeDecodeError:
            continue
        assert not remote.search(text), path.relative_to(ROOT)
        assert not checkout.search(text), path.relative_to(ROOT)


def test_public_and_compatibility_imports_resolve_inside_this_checkout(tmp_path):
    code = """
import importlib, json
names = ['augphys', 'augphys.backend.pipeline.engine',
         'augphys.backend.domains.circuit.engine',
         'circuit_sim', 'circuit_sim.backend.pipeline.engine',
         'circuit_sim.backend.domains.circuit.engine']
for ns in ('augphys.backend', 'circuit_sim.backend'):
    for old, new in [('pipeline.engine', 'domains.circuit.engine'),
                     ('pipeline.detect', 'domains.circuit.detect'),
                     ('pipeline.text', 'core.text'),
                     ('pipeline.ocr_hybrid.worker', 'core.ocr_hybrid.worker'),
                     ('config', 'core.config'), ('app.jobs', 'core.jobs'),
                     ('solver.mna', 'domains.circuit.solver.mna')]:
        assert importlib.import_module(ns + '.' + old) is importlib.import_module(ns + '.' + new)
print(json.dumps({name: importlib.import_module(name).__file__ for name in names}))
"""
    result = subprocess.run(
        [sys.executable, "-I", "-c", code],
        cwd=tmp_path,
        capture_output=True,
        text=True,
        check=True,
    )
    for location in json.loads(result.stdout).values():
        assert Path(location).resolve().is_relative_to(ROOT), location


def test_circuit_implementation_fixtures_and_original_tests_match_import():
    from tools.check_m7_moves import verify_moves

    # M7 changes paths/imports only. Check the recorded implementation structure
    # and extracted helper bodies instead of exempting the moved algorithms.
    moved = verify_moves(ROOT)
    move_manifest = json.loads((ROOT / "docs/mechanics/m7-moves.json").read_text(encoding="utf-8"))
    origins = {
        row["from"]: row["source_sha256"]
        for row in move_manifest["moves"] + move_manifest.get("rewrites", [])
    }
    manifest = json.loads((ROOT / "docs/import-manifest.json").read_text(encoding="utf-8"))
    prefixes = (
        "backend/",
        "frontend/src/",
        "frontend/tests/",
        "frontend/browser-tests/",
        "frontend/public/",
        "fixtures/",
    )
    for item in manifest["files"]:
        if item["path"] in (
            M1_SHARED_FILES
            | M1_LAYOUT_SNAPSHOTS
            | BUNDLE_PACKAGING_FILES
            | LIVING_PHYSICS_ENTRY_FILES
        ):
            continue
        if item["path"].startswith(prefixes):
            if item["path"] in moved:
                # The before-move bytes must still be the protected import.
                assert origins[item["path"]] == item.get("text_sha256_lf", item["sha256"])
                continue
            path = ROOT / item["path"]
            data = path.read_bytes()
            if "text_sha256_lf" in item:
                # Git's declared LF policy must also pass after a fresh checkout.
                data = data.replace(b"\r\n", b"\n")
            expected = item.get("text_sha256_lf", item["sha256"])
            assert hashlib.sha256(data).hexdigest() == expected, item["path"]
    original = next(item for item in manifest["files"] if item["path"] == "config.example.yaml")
    config = (ROOT / original["path"]).read_bytes()
    marker = b"\n# Mechanics M4: independent model; no runtime downloads.\n"
    prefix, separator, addition = config.partition(marker)
    # The owner selected the seven-class textbook checkpoint at 960 px. Restore only
    # those two approved settings before checking every other imported byte.
    selected = b"  weights: models/circuit-textbook-hard-negatives.pt\n"
    assert prefix.count(selected) == 1 and prefix.count(b"  input_size: 960\n") == 1
    imported_prefix = prefix.replace(selected, b"  weights: models/v2_original.pt\n", 1)
    imported_prefix = imported_prefix.replace(b"  input_size: 960\n", b"  input_size: 640\n", 1)
    assert separator and hashlib.sha256(imported_prefix).hexdigest() == original["sha256"]
    import yaml

    assert yaml.safe_load(addition) == {
        "mechanics": {
            "weights": "models/mechanics.pt",
            "confidence": 0.25,
            # yolo26s-20261121 detector is trained at 960; OCR needs ~40 s on CPU.
            "input_size": 960,
            "ocr_seconds": 40,
            "device": "cpu",
        }
    }


def test_circuit_analysis_transport_is_local_except_the_opt_in_label_reader():
    forbidden = {"httpx", "requests", "urllib", "aiohttp", "http.client"}
    for directory in (
        ROOT / "backend/pipeline",
        ROOT / "backend/solver",
        ROOT / "backend/app",
        ROOT / "backend/core",
        ROOT / "backend/domains",
    ):
        for path in directory.rglob("*.py"):
            if path.name == "label_reader.py" or path == ROOT / "backend/core/ocr_label_reader.py":
                continue
            for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
                if isinstance(node, ast.Import):
                    assert not forbidden.intersection(alias.name for alias in node.names), path
                if isinstance(node, ast.ImportFrom) and node.level == 0 and node.module:
                    assert node.module.split(".")[0] not in forbidden, path
    for path in (ROOT / "frontend/src").rglob("*.ts"):
        assert not re.search(r"fetch\(\s*['\"]https?://", path.read_text(encoding="utf-8")), path


def test_missing_detector_is_explicit_and_does_not_import_a_model(monkeypatch, tmp_path):
    from circuit_sim.backend.pipeline import detect, engine, text

    monkeypatch.setenv("CIRCUIT_MODEL", str(tmp_path / "missing.pt"))
    monkeypatch.setattr(text, "read_text", lambda *a, **k: ([], []))
    model_was_loaded = "ultralytics" in sys.modules
    detect.detector.cache_clear()
    try:
        result = engine.analyze_page(np.full((180, 240, 3), 255, dtype=np.uint8))
    finally:
        detect.detector.cache_clear()
    assert result["provenance"] == "demo_fallback"
    assert any(w["code"] == "detector_unavailable" for w in result["warnings"])
    assert result["source_image"].startswith("data:image/png;base64,")
    assert ("ultralytics" in sys.modules) == model_was_loaded


def test_runtime_models_and_configuration_are_shareable_but_generated_state_is_ignored():
    shared = ["config.local.yaml", "models/owner.pt", "models/ocr/owner.onnx", "models/bn.pth"]
    ignored = [".env", ".venv/owner.txt", "frontend/node_modules/owner.txt", ".cache/owner.pt"]
    result = subprocess.run(
        ["git", "check-ignore", "--no-index", *shared, *ignored],
        cwd=ROOT,
        capture_output=True,
        text=True,
        check=True,
    )
    assert set(result.stdout.splitlines()) == set(ignored)


def test_bundled_models_are_tracked_with_git_lfs():
    manifest = json.loads((ROOT / "models/manifest.json").read_text(encoding="utf-8"))
    paths = [model["path"] for model in manifest["models"]]
    tracked = {path.relative_to(ROOT).as_posix() for path in tracked_files()}
    assert set(paths) <= tracked
    attributes = subprocess.check_output(["git", "check-attr", "filter", "--", *paths], cwd=ROOT)
    assert all(line.endswith(": filter: lfs") for line in attributes.decode().splitlines())
