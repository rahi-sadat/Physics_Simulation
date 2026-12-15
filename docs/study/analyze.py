# SPDX-License-Identifier: AGPL-3.0-only
"""Score the predict-first pilot study and compare the two conditions.

    .venv\\Scripts\\python.exe docs\\study\\analyze.py docs\\study\\responses.csv

Rows with no condition or no answers are skipped. Writes results.md next to the
CSV and prints it.
"""

import csv
import itertools
import statistics
import sys
from pathlib import Path

PRACTISED = [f"q{k}" for k in range(1, 9)]
CONTROL = ["q9", "q10"]
ALL = PRACTISED + CONTROL


def load(path):
    rows = []
    with open(path, newline="", encoding="utf-8-sig") as fh:
        for r in csv.DictReader(fh):
            cond = (r.get("condition") or "").strip().lower()
            if cond not in {"app", "chat"}:
                continue
            try:
                pre = {q: int(r[f"pre_{q}"]) for q in ALL}
                post = {q: int(r[f"post_{q}"]) for q in ALL}
            except (KeyError, ValueError):
                print(f"skipping {r.get('participant')}: incomplete answers")
                continue
            rows.append({"id": r["participant"], "cond": cond, "pre": pre, "post": post})
    return rows


def norm_gain(pre, post, top):
    return None if pre == top else (post - pre) / (top - pre)


def exact_mann_whitney(a, b):
    """Two-sided exact p for the difference in mean rank (small samples, ties allowed)."""
    pooled = a + b
    order = sorted(range(len(pooled)), key=lambda i: pooled[i])
    ranks = [0.0] * len(pooled)
    i = 0
    while i < len(order):
        j = i
        while j + 1 < len(order) and pooled[order[j + 1]] == pooled[order[i]]:
            j += 1
        for k in range(i, j + 1):
            ranks[order[k]] = (i + j) / 2 + 1
        i = j + 1
    observed = sum(ranks[: len(a)])
    mean = len(a) * (len(pooled) + 1) / 2
    extreme = total = 0
    for combo in itertools.combinations(range(len(pooled)), len(a)):
        s = sum(ranks[c] for c in combo)
        total += 1
        extreme += abs(s - mean) >= abs(observed - mean) - 1e-9
    return extreme / total


def summary(rows, cond):
    sub = [r for r in rows if r["cond"] == cond]
    out = {"n": len(sub)}
    if not sub:
        return out
    pre = [sum(r["pre"].values()) for r in sub]
    post = [sum(r["post"].values()) for r in sub]
    g = [norm_gain(a, b, len(ALL)) for a, b in zip(pre, post)]
    prac = [sum(r["post"][q] - r["pre"][q] for q in PRACTISED) for r in sub]
    ctrl = [sum(r["post"][q] - r["pre"][q] for q in CONTROL) for r in sub]
    out.update(pre=statistics.mean(pre), post=statistics.mean(post),
               gain=statistics.mean(b - a for a, b in zip(pre, post)),
               g=[x for x in g if x is not None], practised=statistics.mean(prac),
               control=statistics.mean(ctrl), people=[(r["id"], a, b) for r, a, b in zip(sub, pre, post)])
    return out


def main():
    path = Path(sys.argv[1] if len(sys.argv) > 1 else Path(__file__).with_name("responses.csv"))
    rows = load(path)
    s = {c: summary(rows, c) for c in ("app", "chat")}
    lines = ["# Predict-first pilot: results", "", f"Participants analysed: {len(rows)} "
             f"(app {s['app']['n']}, chat {s['chat']['n']}). Quiz out of {len(ALL)}.", "",
             "| | App (predict-first) | Chat explanation |", "|---|---|---|"]
    if not rows:
        lines += ["", "No complete rows yet."]
    else:
        def cell(c, key, fmt="{:.2f}"):
            return fmt.format(s[c][key]) if key in s[c] else "–"
        for label, key in [("Mean pre-quiz score", "pre"), ("Mean post-quiz score", "post"),
                           ("Mean raw gain", "gain"), ("Mean gain on practised items (Q1–Q8)", "practised"),
                           ("Mean gain on control items (Q9–Q10)", "control")]:
            lines.append(f"| {label} | {cell('app', key)} | {cell('chat', key)} |")
        for c in ("app", "chat"):
            s[c]["g_mean"] = statistics.mean(s[c]["g"]) if s[c].get("g") else None
        lines.append("| Mean normalised gain g | " + " | ".join(
            f"{s[c]['g_mean']:.2f}" if s[c].get("g_mean") is not None else "–" for c in ("app", "chat")) + " |")
        if s["app"].get("g") and s["chat"].get("g"):
            p = exact_mann_whitney(s["app"]["g"], s["chat"]["g"])
            lines += ["", f"Exact two-sided Mann–Whitney test on normalised gains: p = {p:.3f}. "
                      "With this few students treat any result as preliminary."]
        lines += ["", "## Every participant", "", "| participant | condition | pre | post |", "|---|---|---|---|"]
        for c in ("app", "chat"):
            for pid, a, b in s[c].get("people", []):
                lines.append(f"| {pid} | {c} | {a} | {b} |")
    text = "\n".join(lines) + "\n"
    path.with_name("results.md").write_text(text, encoding="utf-8")
    print(text)


if __name__ == "__main__":
    main()
