# SPDX-License-Identifier: AGPL-3.0-only
"""Rich labels (roman/italic/super/subscript runs + shaped Bangla sprites) as RGBA ink.

Latin runs are drawn by Pillow from real TrueType fonts. Bangla runs come from
sprites shaped by a browser engine (see render_bangla.mjs) because this Pillow
build has no complex-script shaping. The returned image is cropped to its ink,
so its alpha channel *is* the text_label annotation.
"""

from functools import lru_cache
import json
from pathlib import Path

import matplotlib
import numpy as np
from PIL import Image, ImageDraw, ImageFont

from ..common import ROOT

WIN = Path("C:/Windows/Fonts")
DEJAVU = Path(matplotlib.__file__).parent / "mpl-data/fonts/ttf"
SPRITES = ROOT / ".cache/mech_synth/bangla"
PHRASES = json.loads((Path(__file__).with_name("bangla_phrases.json")).read_text(encoding="utf-8"))

# (roman, italic) pairs. Every family covers θ μ ° ω α Δ; super/subscripts are drawn
# as scaled runs, so no family relies on dedicated superscript glyphs.
FAMILIES = {
    "times": (WIN / "times.ttf", WIN / "timesi.ttf"),
    "cambria": (WIN / "cambria.ttc", WIN / "cambriai.ttf"),
    "georgia": (WIN / "georgia.ttf", WIN / "georgiai.ttf"),
    "dejavu_serif": (DEJAVU / "DejaVuSerif.ttf", DEJAVU / "DejaVuSerif-Italic.ttf"),
    "dejavu_sans": (DEJAVU / "DejaVuSans.ttf", DEJAVU / "DejaVuSans-Oblique.ttf"),
    "calibri": (WIN / "calibri.ttf", WIN / "calibrii.ttf"),
    "arial": (WIN / "arial.ttf", WIN / "ariali.ttf"),
}
BOLD = {"times": WIN / "timesbd.ttf", "georgia": WIN / "georgiab.ttf", "arial": WIN / "arialbd.ttf"}
BANGLA_FONTS = ("noto", "nirmala", "siyam")


def available_families():
    return [k for k, (r, i) in FAMILIES.items() if r.is_file() and i.is_file()]


def check_assets():
    missing = [k for k in PHRASES["phrases"] if not (SPRITES / "nirmala" / f"{k}.png").is_file()]
    if missing:
        raise FileNotFoundError(
            "Bangla sprites are missing. Run: node backend/tools/mechanics/synth/render_bangla.mjs"
        )
    if len(available_families()) < 3:
        raise FileNotFoundError("Need at least three Latin font families")


@lru_cache(maxsize=256)
def font(path, size):
    return ImageFont.truetype(str(path), int(size))


@lru_cache(maxsize=512)
def sprite(face, key):
    """Untrimmed alpha of a phrase rendered at 96 px (fixed line box => fixed baseline)."""
    return Image.open(SPRITES / face / f"{key}.png").convert("RGBA").split()[3]


@lru_cache(maxsize=8)
def baseline(face):
    """Baseline row inside the untrimmed sprite box: Bangla digit ০ sits on it."""
    return sprite(face, "d0").getbbox()[3]


def _bangla(face, key, size):
    """Scaled alpha and the baseline offset for one phrase at Latin font size ``size``."""
    alpha = sprite(face, key)
    scale = size / 96.0
    g = alpha.resize(
        (max(1, round(alpha.width * scale)), max(1, round(alpha.height * scale))), Image.LANCZOS
    )
    box = g.getbbox()
    return g.crop((box[0], 0, box[2], g.height)), baseline(face) * scale


def bn_digits(text):
    return "".join(PHRASES["phrases"][f"d{c}"] if c.isdigit() else c for c in text)


def render(runs, size, color, family, bangla_face="nirmala", bold=False, ss=2):
    """runs: list of (text, kind). kind: r, i, b(old), sup, sub, isup, isub, bn:<id>, bnd (Bangla digits).

    Returns an RGBA image at ``ss`` scale cropped to ink (alpha = glyph coverage).
    """
    size = size * ss
    roman, italic = FAMILIES[family]
    bn_width = sum(
        _bangla(bangla_face, k[3:], size)[0].width for t, k in runs if k.startswith("bn:")
    )
    W = int(
        size * (2 + sum(len(t) for t, k in runs if not k.startswith("bn:")) * 0.9)
        + bn_width * 1.1
        + size
    )
    H = int(size * 4)
    canvas = Image.new("L", (W, H), 0)
    d = ImageDraw.Draw(canvas)
    x = size * 0.5
    base = size * 2.4
    for text, kind in runs:
        if kind.startswith("bn:"):
            g, b = _bangla(bangla_face, kind[3:], size)
            canvas.paste(255, (int(x), int(round(base - b))), g)
            x += g.width + size * 0.25
            continue
        if kind == "bnd":
            for c in text:
                if c.isdigit():
                    g, b = _bangla(bangla_face, "d" + c, size)
                    canvas.paste(255, (int(x), int(round(base - b))), g)
                    x += g.width + size * 0.05
                else:
                    f = font(roman, size)
                    d.text((x, base), c, font=f, fill=255, anchor="ls")
                    x += f.getlength(c)
            continue
        path = italic if kind in ("i", "isup", "isub") else roman
        if kind == "b" and family in BOLD:
            path = BOLD[family]
        if kind in ("sup", "isup"):
            f = font(path, size * 0.62)
            d.text((x, base - size * 0.40), text, font=f, fill=255, anchor="ls")
            x += f.getlength(text) + size * 0.03
        elif kind in ("sub", "isub"):
            f = font(path, size * 0.62)
            d.text((x, base + size * 0.20), text, font=f, fill=255, anchor="ls")
            x += f.getlength(text) + size * 0.03
        else:
            f = font(path, size)
            d.text((x, base), text, font=f, fill=255, anchor="ls")
            x += f.getlength(text) + (size * 0.06 if kind == "i" else 0)
    box = canvas.getbbox()
    if box is None:
        raise ValueError(f"Empty label {runs}")
    alpha = canvas.crop(box)
    rgba = Image.new("RGBA", alpha.size, tuple(color) + (0,))
    rgba.putalpha(alpha)
    return rgba


def plain(text):
    return [(text, "r")]


# ---- label vocabularies (runs) ------------------------------------------------


def num(v, nd=0):
    s = f"{v:.{nd}f}"
    return s


def unit_runs(unit, style):
    """Units: 'm/s' or 'm s^-1' styles, keeping physical meaning."""
    if unit == "ms":
        return [(" m s", "r"), ("−1", "sup")] if style else [(" m/s", "r")]
    return [(" " + unit, "r")]
