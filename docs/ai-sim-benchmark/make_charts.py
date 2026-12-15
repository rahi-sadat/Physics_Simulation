# SPDX-License-Identifier: AGPL-3.0-only
"""Draw the benchmark charts from findings.json.

Usage: .venv\\Scripts\\python.exe docs\\ai-sim-benchmark\\make_charts.py
"""

import json
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402

HERE = Path(__file__).parent
DATA = json.loads((HERE / "findings.json").read_text(encoding="utf-8"))

# Validated categorical slots (dataviz reference palette, light mode). Light slots 2-4 are
# below 3:1 contrast, so every mark carries a text label.
COLOR = {"Living Physics": "#257de0", "Claude": "#f47230", "ChatGPT": "#00b894", "Gemini": "#f2a600"}
ORDER = ["Living Physics", "Claude", "ChatGPT", "Gemini"]
TEXT, MUTED, GRID = "#191919", "#666666", "#e6e6e6"

plt.rcParams.update({
    "font.family": "DejaVu Sans", "font.size": 10, "text.color": TEXT,
    "axes.edgecolor": MUTED, "axes.labelcolor": TEXT, "xtick.color": MUTED, "ytick.color": TEXT,
    "axes.spines.top": False, "axes.spines.right": False,
})


def tally():
    files = DATA["files"]
    out = {}
    for ai in ["Claude", "ChatGPT", "Gemini"]:
        mine = [f for f in files if f["ai"] == ai]
        runs = sum(f["runs"] for f in mine)
        edges = [v for f in mine for v in f.get("edge", {}).values()]
        read = [f["read_ok"] for f in mine if f["fig"] in DATA["figures"] and "read_ok" in f
                and DATA["figures"][f["fig"]].get("image") and DATA["figures"][f["fig"]]["printed"]]
        orig = [f["uses_original_image"] for f in mine if f["runs"]]
        out[ai] = {"runs": (runs, len(mine)), "edge": (sum(edges), len(edges)),
                   "read": (sum(read), len(read)), "orig": (sum(orig), len(orig))}
    sys_figs = DATA["system"]["figures"]
    sys_read = [v["read_ok"] for k, v in sys_figs.items() if "read_ok" in v]
    out["Living Physics"] = {"runs": (13, 13), "edge": (2, 2), "read": (sum(sys_read), len(sys_read)),
                             "orig": (13, 13)}
    return out


def scorecard(t):
    panels = [
        ("orig", "Runs on the original figure", "simulation drawn on the student's own\nprinted figure, not a redrawn copy"),
        ("runs", "Simulation opens and works", "files that ran / files received\n(Living Physics: images processed)"),
        ("edge", "Physics right in edge cases", "object at the focus, block held by friction\n(Living Physics: its automated tests)"),
        ("read", "Printed values read correctly", "figures with printed numbers"),
    ]
    fig, axes = plt.subplots(1, 4, figsize=(17, 3.6), sharey=True)
    for ax, (key, title, sub) in zip(axes, panels):
        names = ORDER[::-1]
        vals = [t[n][key][0] / t[n][key][1] * 100 for n in names]
        ax.barh(names, vals, color=[COLOR[n] for n in names], height=0.6, edgecolor="white", linewidth=2)
        for i, n in enumerate(names):
            a, b = t[n][key]
            ax.text(min(vals[i], 100) + 2, i, f"{a}/{b}", va="center", fontsize=10, color=TEXT)
        ax.set_xlim(0, 118)
        ax.set_xticks([0, 50, 100])
        ax.set_xticklabels(["0 %", "50 %", "100 %"])
        ax.grid(axis="x", color=GRID)
        ax.set_axisbelow(True)
        ax.set_title(title, loc="left", fontsize=11, fontweight="bold", pad=30)
        ax.text(0, 1.03, sub, fontsize=8, color=MUTED, transform=ax.transAxes, va="bottom")
    fig.suptitle("AI-generated simulations vs Living Physics on the same textbook figures",
                 x=0.01, ha="left", fontsize=12, fontweight="bold")
    fig.tight_layout(rect=(0, 0, 1, 0.94))
    fig.savefig(HERE / "chart_scorecard.png", dpi=160)
    plt.close(fig)


def disagreement():
    f = {(x["fig"], x["ai"]): x for x in DATA["files"]}
    s = DATA["system"]["figures"]
    panels = [
        ("Lens, u = 50 cm: image distance v (cm)", [("ChatGPT", f["F5", "ChatGPT"]["v_cm"]), ("Gemini", f["F5", "Gemini"]["v_cm"])],
         ("as drawn", DATA["figures"]["F5"]["drawn_v_cm"]), "f is not printed: each AI guessed one"),
        ("Lens, object inside F: magnification m", [("Claude", f["F6", "Claude"]["m"]), ("ChatGPT", f["F6", "ChatGPT"]["m"]), ("Gemini", f["F6", "Gemini"]["m"]), ("Living Physics", s["F6"]["m_measured"])],
         ("as drawn", DATA["figures"]["F6"]["drawn_magnification"]), "no numbers printed"),
        ("Rough incline: angle used (°)", [("Claude", 30), ("ChatGPT", 30), ("Gemini", 30), ("Living Physics", s["F4"]["angle_used"])],
         ("as drawn", DATA["figures"]["F4"]["drawn_angle_deg"]), "no angle printed"),
        ("Wheatstone bridge: galvanometer current (mA)", [("Claude", f["F8", "Claude"]["IG_mA"]), ("ChatGPT", f["F8", "ChatGPT"]["IG_mA"]), ("Living Physics", s["F8"]["IG_mA"])],
         None, "galvanometer resistance not printed:\nClaude guessed 50 Ω, ChatGPT 10 Ω, LP ideal"),
        ("Circuit 35: VA − VB (V)", [("Claude", f["F7", "Claude"]["VA_minus_VB"]), ("ChatGPT", f["F7", "ChatGPT"]["VA_minus_VB"]), ("Living Physics", s["F7"]["VA_minus_VB_as_read"])],
         ("correct", DATA["figures"]["F7"]["answer"]["VA_minus_VB_V"]), "Gemini file broken; LP before its\n3 corrections (1.667 after)"),
    ]
    heights = [len(p[1]) + 1.4 for p in panels]
    fig, axes = plt.subplots(len(panels), 1, figsize=(9, sum(heights) * 0.42 + 1.0),
                             gridspec_kw={"height_ratios": heights})
    for ax, (title, pts, ref, note) in zip(axes, panels):
        xs = [v for _, v in pts] + ([ref[1]] if ref else [])
        lo, hi = min(xs), max(xs)
        pad = (hi - lo) * 0.18 or 1
        ax.set_xlim(lo - pad, hi + pad * 1.9)
        rows = [w for w, _ in pts][::-1]
        ax.set_ylim(-0.7, len(rows) - 0.3)
        for y in range(len(rows)):
            ax.axhline(y, color=GRID, lw=1, zorder=0)
        if ref:
            ax.axvline(ref[1], color=TEXT, lw=1, ls=(0, (3, 3)), zorder=1)
            ax.text(ref[1], len(rows) - 0.32, f" {ref[0]} {ref[1]:g}", ha="left", va="bottom",
                    fontsize=8, color=TEXT)
        for y, who in enumerate(rows):
            v = dict(pts)[who]
            ax.scatter([v], [y], s=90, color=COLOR[who], edgecolor="white", linewidth=2, zorder=3)
            ax.text(v + pad * 0.12, y, f"  {v:g}", va="center", fontsize=8.5, color=TEXT)
        ax.set_yticks(range(len(rows)))
        ax.set_yticklabels(rows, fontsize=9)
        ax.tick_params(axis="y", length=0)
        ax.spines["left"].set_visible(False)
        ax.set_title(title, loc="left", fontsize=10, fontweight="bold", pad=26)
        ax.text(0, 1.0, note.replace("\n", " "), transform=ax.transAxes, ha="left", va="bottom",
                fontsize=7.5, color=MUTED)
        ax.set_ylim(-0.7, len(rows) + 0.1)
    fig.suptitle("Same figure, different answers", x=0.01, ha="left", fontsize=12, fontweight="bold")
    fig.tight_layout(rect=(0, 0, 1, 0.98), h_pad=1.6)
    fig.savefig(HERE / "chart_disagreement.png", dpi=160)
    plt.close(fig)


def capabilities(t):
    rows = [
        ("Simulation runs on the original figure", "13/13", "0/10", "1/10", "0/7"),
        ("Simulation file opens and works", "13/13", "10/10", "10/10", "7/9"),
        ("Edge-case physics right", "2/2 tests", "3/3", "1/4", "4/4"),
        ("Printed values read right", "3/6", "4/5", "6/6", "3/3"),
        ("Unread values flagged, not hidden", "yes", "yes", "yes", "yes"),
        ("Same output on a second run", "13/13", "not tested", "not tested", "not tested"),
        ("One answer per figure", "one engine", "AIs differ", "AIs differ", "AIs differ"),
        ("Automated physics tests", "283+", "0", "0", "0"),
        ("New code written per figure", "0 lines", "new file", "new file", "new file"),
        ("Runs offline, image stays on the laptop", "yes", "no", "no", "no"),
    ]
    good = {"13/13", "10/10", "6/6", "3/3", "4/4", "yes", "283+", "0 lines", "2/2 tests", "one engine"}
    bad = {"no", "0", "1/4", "7/9", "new file", "AIs differ", "3/6", "0/10", "1/10", "0/7"}
    fig, ax = plt.subplots(figsize=(10, 4.8))
    ax.axis("off")
    cols = ["", *ORDER]
    cell_text = [list(r) for r in rows]
    table = ax.table(cellText=cell_text, colLabels=cols, loc="center", cellLoc="center", colLoc="center")
    table.auto_set_font_size(False)
    table.set_fontsize(9)
    table.scale(1, 1.55)
    for (r, c), cell in table.get_celld().items():
        cell.set_edgecolor("white")
        cell.set_linewidth(2)
        if r == 0:
            cell.set_facecolor("#f3f3f3")
            cell.set_text_props(fontweight="bold")
            if c > 0:
                cell.get_text().set_color(TEXT)
            continue
        txt = cell.get_text().get_text()
        if c == 0:
            cell.set_text_props(ha="left")
            cell._loc = "left"
            cell.set_facecolor("white")
        elif txt in good:
            cell.set_facecolor("#e3f3e6")
            cell.get_text().set_text("✓ " + txt)
        elif txt in bad:
            cell.set_facecolor("#fbe4e4")
            cell.get_text().set_text("✗ " + txt)
        else:
            cell.set_facecolor("#f7f7f7")
    table.auto_set_column_width([0, 1, 2, 3, 4])
    ax.set_title("What each one gave the student (measured 5 December 2026)", loc="left", fontsize=12,
                 fontweight="bold")
    fig.tight_layout()
    fig.savefig(HERE / "chart_capabilities.png", dpi=160)
    plt.close(fig)


def original_vs_redraw():
    """The same rough-incline page photo: Living Physics animates the print, the AIs redraw it."""
    from PIL import Image

    S = HERE / "screens"
    tiles = [
        ("The textbook photo (input)", Image.open(S / "original_incline.png"), None, TEXT),
        ("Living Physics: the printed block slides\ndown the printed slope on the photo",
         Image.open(S / "lp_incline_live.jpg"), (160, 125, 572, 405), COLOR["Living Physics"]),
        ("Claude: redrawn cartoon, angle 30°", Image.open(S / "claude_incline.jpg"), (20, 92, 468, 345), TEXT),
        ("ChatGPT: redrawn cartoon, angle 30°", Image.open(S / "chatgpt_incline.jpg"), (25, 142, 455, 395), TEXT),
        ("Gemini: redrawn cartoon, angle 30°", Image.open(S / "gemini_incline.jpg"), (25, 115, 432, 332), TEXT),
    ]
    fig = plt.figure(figsize=(15, 7.6))
    spec = fig.add_gridspec(2, 6, height_ratios=[1.25, 1])
    places = [spec[0, 0:3], spec[0, 3:6], spec[1, 0:2], spec[1, 2:4], spec[1, 4:6]]
    for place, (title, im, box, color) in zip(places, tiles):
        ax = fig.add_subplot(place)
        ax.imshow(im.crop(box) if box else im)
        ax.set_xticks([])
        ax.set_yticks([])
        for side in ax.spines.values():
            side.set_visible(True)
            side.set_color(color if color != TEXT else GRID)
            side.set_linewidth(3 if color != TEXT else 1)
        ax.set_title(title, loc="left", fontsize=10.5, fontweight="bold")
    fig.suptitle("Same figure (rough incline, page 128): augmented print vs AI redraws",
                 x=0.01, ha="left", fontsize=13, fontweight="bold")
    fig.tight_layout(rect=(0, 0, 1, 0.95))
    fig.savefig(HERE / "chart_original_vs_redraw.png", dpi=140)
    plt.close(fig)


if __name__ == "__main__":
    t = tally()
    print(json.dumps(t))
    scorecard(t)
    disagreement()
    capabilities(t)
    original_vs_redraw()
