# SPDX-License-Identifier: AGPL-3.0-only
"""Colour-coded annotation overlays and contact sheets (never written into training images)."""

import colorsys

from PIL import Image, ImageDraw, ImageFont

from ..common import NAMES


def colour(class_id):
    r, g, b = colorsys.hsv_to_rgb((class_id * 0.137) % 1, 0.85, 0.85)
    return int(r * 255), int(g * 255), int(b * 255)


def overlay(image, boxes):
    im = image.convert("RGB").copy()
    d = ImageDraw.Draw(im)
    try:
        f = ImageFont.truetype("C:/Windows/Fonts/arial.ttf", max(11, im.width // 110))
    except OSError:
        f = ImageFont.load_default()
    for b in boxes:
        c = colour(b["class_id"])
        x0, y0, x1, y1 = b["bbox_xyxy"]
        d.rectangle([x0, y0, x1, y1], outline=c, width=2)
        name = NAMES[b["class_id"]]
        tw = d.textlength(name, font=f)
        ty = y0 - f.size - 3 if y0 > f.size + 4 else y1 + 1
        d.rectangle([x0, ty, x0 + tw + 4, ty + f.size + 2], fill=c)
        d.text((x0 + 2, ty), name, fill=(255, 255, 255), font=f)
    return im


def sheet(images, columns=4, cell=520, captions=None):
    rows = (len(images) + columns - 1) // columns
    out = Image.new("RGB", (columns * cell, rows * (cell + 18)), "white")
    d = ImageDraw.Draw(out)
    for i, im in enumerate(images):
        t = im.copy()
        t.thumbnail((cell - 6, cell - 6))
        x, y = (i % columns) * cell, (i // columns) * (cell + 18)
        out.paste(t, (x + 3, y + 3))
        if captions:
            d.text((x + 4, y + cell - 2), captions[i][:70], fill=(200, 0, 0))
    return out
