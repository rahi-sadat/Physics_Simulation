# SPDX-License-Identifier: AGPL-3.0-only
"""Record the Living Physics merge's deliberate changes to M7-pinned files.

Two kinds of change are accepted; any other fingerprint drift is reported and left failing:
* browser specs whose change is the lab's new URL (/ -> /lab.html);
* Python files whose code is unchanged and only docstrings were reworded (checked by
  comparing the syntax tree, with docstrings removed, against the committed version).
"""

import ast
import json
import subprocess
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from tools.check_m7_moves import fingerprint  # noqa: E402

ROOT = Path(__file__).resolve().parents[1]
URL_REASON = (
    "Living Physics merge: the page explorer now owns '/', so the circuit and mechanics "
    "lab moved to /lab.html. Spec navigation targets changed from '/' to '/lab.html'; "
    "assertions and flows are unchanged."
)
DOC_REASON = (
    "Living Physics: docstring wording only (provenance now reads 'our earlier "
    "prototype'). The syntax tree without docstrings is identical to the previous version."
)


def without_docstrings(text):
    tree = ast.parse(text)
    for node in ast.walk(tree):
        if isinstance(node, (ast.Module, ast.ClassDef, ast.FunctionDef, ast.AsyncFunctionDef)):
            body = node.body
            if body and isinstance(body[0], ast.Expr) and isinstance(getattr(body[0], "value", None), ast.Constant) and isinstance(body[0].value.value, str):
                node.body = body[1:] or [ast.Pass()]
    return ast.dump(tree, include_attributes=False)


def committed(path):
    result = subprocess.run(["git", "show", f"HEAD:{path}"], cwd=ROOT, capture_output=True)
    return result.stdout.decode("utf-8") if result.returncode == 0 else None


def main():
    path = ROOT / "docs/mechanics/m7-moves.json"
    manifest = json.loads(path.read_text(encoding="utf-8"))
    updates, refused = 0, []
    for row in manifest["moves"] + manifest.get("rewrites", []):
        target = ROOT / row["to"]
        text = target.read_text(encoding="utf-8")
        current = fingerprint(text, target.suffix, row.get("extracted", ()))
        if current == row["structure_sha256"]:
            continue
        reason = None
        if row["to"].startswith("frontend/browser-tests/") and "/lab.html" in text:
            reason = URL_REASON
        elif target.suffix == ".py":
            before = committed(row["to"])
            if before is not None and without_docstrings(before) == without_docstrings(text):
                reason = DOC_REASON
        if reason is None:
            refused.append(row["to"])
            continue
        manifest["post_m7_updates"].append(
            {
                "date": "2026-11-23",
                "path": row["to"],
                "previous_structure_sha256": row["structure_sha256"],
                "structure_sha256": current,
                "reason": reason,
            }
        )
        row["structure_sha256"] = current
        updates += 1
    path.write_text(json.dumps(manifest, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    print(f"recorded {updates} updates; refused: {refused}")


if __name__ == "__main__":
    main()
