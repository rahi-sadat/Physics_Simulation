# SPDX-License-Identifier: AGPL-3.0-only
import argparse
import hashlib
import json
import sys
import zipfile
from collections import Counter
from pathlib import Path

import cv2
import numpy as np

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))


def record_result(row, result):
    from backend.domains.circuit.netlist import Netlist
    from backend.domains.circuit.solver.mna import solve

    net = Netlist.model_validate(result["netlist"])

    def readings(net):
        sol = solve(net)
        return [
            {
                "id": c.id,
                "type": c.type,
                "label": c.label,
                "value": c.value.number,
                "value_status": c.value.status,
                "internal_resistance": c.internal_resistance,
                "closed": c.switch_closed if c.type == "switch" else None,
                "nodes": [t.node for t in c.terminals],
                "current_A": sol["components"][c.id]["current"],
            }
            for c in net.components
        ]

    rec = dict(
        source=row["file"],
        sha256=row["sha256"],
        split=row["split"],
        components=readings(net),
        provenance=result["provenance"],
        warnings=dict(Counter(w.code for w in net.warnings)),
    )
    rec["toggled"] = {}
    for c in net.components:
        if c.type == "switch":
            c.switch_closed = not c.switch_closed
            rec["toggled"][c.id] = readings(net)
            c.switch_closed = not c.switch_closed
    return rec


def main():
    from backend.domains.circuit.engine import analyze_page

    parser = argparse.ArgumentParser(
        description="Replay the unmodified textbook PNGs through the upload analysis and solve each switch position."
    )
    parser.add_argument("archive", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("--only", nargs="+", help="Filename stems to include")
    args = parser.parse_args()
    index = json.loads((ROOT / "data/textbook-circuits/reviewed.json").read_text())
    report = []
    with zipfile.ZipFile(args.archive) as archive:
        for row in index["records"]:
            stem = Path(row["file"]).stem
            if row["duplicate"] or (args.only and stem not in args.only):
                continue
            data = archive.read(row["file"])
            assert hashlib.sha256(data).hexdigest() == row["sha256"]
            image = cv2.imdecode(np.frombuffer(data, np.uint8), cv2.IMREAD_COLOR)
            result = analyze_page(image, style="printed")
            rec = record_result(row, result)
            report.append(rec)
            args.output.parent.mkdir(parents=True, exist_ok=True)
            args.output.write_text(json.dumps(report, indent=2), encoding="utf-8")
            print(
                stem,
                [(c["type"], c["value"], round(c["current_A"], 5)) for c in rec["components"]],
                flush=True,
            )


if __name__ == "__main__":
    main()
