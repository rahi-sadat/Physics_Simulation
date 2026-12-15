# SPDX-License-Identifier: AGPL-3.0-only
"""Supersampled drawing canvas that records every drawn element's exact ink.

Every primitive is drawn inside an ``element`` context. The element's pixels are
painted on the visible image *and* on a scratch mask, so annotation boxes come
from the real rendered ink (text glyphs included), never from estimated sizes.
An owner map records which element is on top at every pixel, so heavily
occluded objects can be rejected instead of silently mislabelled.
"""

from contextlib import contextmanager
import math

import numpy as np
from PIL import Image, ImageDraw

from ..common import NAMES


def _pt(p):
    return float(p[0]), float(p[1])


def bezier(p0, p1, p2, n=40):
    t = np.linspace(0, 1, n)[:, None]
    p0, p1, p2 = map(np.asarray, (p0, p1, p2))
    return ((1 - t) ** 2 * p0 + 2 * (1 - t) * t * p1 + t**2 * p2).tolist()


def arc_points(c, r, a0, a1, n=None):
    """Points on a circle; angles in degrees, mathematical (counter-clockwise, y up)."""
    n = n or max(8, int(abs(a1 - a0) / 3) + 2)
    angles = np.radians(np.linspace(a0, a1, n))
    return [(c[0] + r * math.cos(a), c[1] - r * math.sin(a)) for a in angles]


def dash_runs(points, dash, gap):
    """Split a polyline into dash pieces measured along its length."""
    pts = [np.asarray(p, float) for p in points]
    runs, cur, on, left = [], [pts[0]], True, dash
    for a, b in zip(pts, pts[1:]):
        seg = b - a
        length = float(np.hypot(*seg))
        pos = 0.0
        while length - pos > 1e-9:
            step = min(left, length - pos)
            pos += step
            p = a + seg * (pos / length)
            if on:
                cur.append(p)
            left -= step
            if left <= 1e-9:
                if on and len(cur) > 1:
                    runs.append(cur)
                on = not on
                left = dash if on else gap
                cur = [p]
    if on and len(cur) > 1:
        runs.append(cur)
    return [[tuple(p) for p in r] for r in runs]


class Element:
    def __init__(self, canvas, cls, meta):
        self.canvas, self.cls, self.meta = canvas, cls, meta

    # All coordinates are 1x pixel coordinates; the canvas scales them.
    def _both(self, fn):
        fn(self.canvas.draw, True)
        fn(self.canvas.mdraw, False)

    def line(self, pts, color, width, dash=None, joint="curve"):
        pts = [self.canvas.S(p) for p in pts]
        w = max(1, round(width * self.canvas.ss))
        runs = (
            [pts]
            if not dash
            else dash_runs(pts, dash[0] * self.canvas.ss, dash[1] * self.canvas.ss)
        )
        for run in runs:
            self._both(lambda d, vis: d.line(run, fill=color if vis else 255, width=w, joint=joint))
            if w >= 3:  # round caps
                for p in (run[0], run[-1]):
                    r = w / 2
                    self._both(
                        lambda d, vis: d.ellipse(
                            [p[0] - r, p[1] - r, p[0] + r, p[1] + r], fill=color if vis else 255
                        )
                    )

    def polygon(self, pts, fill=None, outline=None, width=0):
        pts = [self.canvas.S(p) for p in pts]
        w = max(1, round(width * self.canvas.ss)) if outline else 0
        self._both(
            lambda d, vis: d.polygon(
                pts,
                fill=(fill if vis else 255) if fill is not None else None,
                outline=(outline if vis else 255) if outline else None,
                width=w,
            )
        )

    def circle(self, c, r, fill=None, outline=None, width=0):
        x, y = self.canvas.S(c)
        r = r * self.canvas.ss
        w = max(1, round(width * self.canvas.ss)) if outline else 0
        self._both(
            lambda d, vis: d.ellipse(
                [x - r, y - r, x + r, y + r],
                fill=(fill if vis else 255) if fill is not None else None,
                outline=(outline if vis else 255) if outline else None,
                width=w,
            )
        )

    def ellipse(self, box, fill=None, outline=None, width=0):
        (a, b), (c, d) = self.canvas.S(box[:2]), self.canvas.S(box[2:])
        box = [min(a, c), min(b, d), max(a, c), max(b, d)]
        w = max(1, round(width * self.canvas.ss)) if outline else 0
        self._both(
            lambda dr, vis: dr.ellipse(
                box,
                fill=(fill if vis else 255) if fill is not None else None,
                outline=(outline if vis else 255) if outline else None,
                width=w,
            )
        )

    def shaded_circle(self, c, r, base, outline, width):
        """Sphere look: concentric discs from rim colour to a highlight."""
        x, y = c
        base = np.asarray(base, float)
        steps = 14
        for k in range(steps):
            t = k / steps
            col = tuple(int(v) for v in np.clip(base * (0.62 + 0.55 * t) + 70 * t**2, 0, 255))
            rr = r * (1 - 0.82 * t)
            off = r * 0.32 * t
            self.circle((x - off, y - off), rr, fill=col)
        self.circle(c, r, outline=outline, width=width)

    def image(self, rgba, xy):
        """Paste an RGBA image whose top-left is at 1x position xy (not mirrored)."""
        x, y = round(xy[0] * self.canvas.ss), round(xy[1] * self.canvas.ss)
        alpha = rgba.split()[3]
        self.canvas.img.paste(rgba.convert("RGB"), (x, y), alpha)
        solid = alpha.point(lambda v: 255 if v >= 80 else 0)
        self.canvas.mask.paste(255, (x, y), solid)


class Canvas:
    def __init__(self, width, height, background, ss=2, mirror=False):
        self.W, self.H, self.ss, self.mirror = width, height, ss, mirror
        self.img = Image.new("RGB", (width * ss, height * ss), background)
        self.draw = ImageDraw.Draw(self.img)
        self.mask = Image.new("L", self.img.size, 0)
        self.mdraw = ImageDraw.Draw(self.mask)
        self.owner = np.full((height * ss, width * ss), -1, np.int16)
        # Strokes/bodies/text that a new label must not cover (large fills excluded).
        self.ink = np.zeros((height * ss, width * ss), bool)
        self.elements = []
        self.text_boxes = []

    def X(self, x):
        return self.W - x if self.mirror else x

    def T(self, p):
        """Scene point -> 1x image point (applies the scene mirror)."""
        return (self.X(p[0]), p[1])

    def S(self, p):
        x, y = self.T(p)
        return x * self.ss, y * self.ss

    @contextmanager
    def element(self, cls=None, background=False, **meta):
        """background=True: a large fill that labels may sit on (not counted as ink)."""
        if cls is not None and cls not in NAMES:
            raise ValueError(f"Unknown class {cls}")
        el = Element(self, cls, meta)
        yield el
        box = self.mask.getbbox()
        if box is None:
            if cls is not None:
                raise ValueError(f"{cls} element drew no ink")
            return
        x0, y0, x1, y1 = box
        crop = np.asarray(self.mask.crop(box)) > 0
        index = len(self.elements)
        self.owner[y0:y1, x0:x1][crop] = index
        if not background:
            self.ink[y0:y1, x0:x1] |= crop
        self.elements.append(dict(cls=cls, meta=meta, box_ss=box, mask=crop))
        self.mdraw.rectangle(box, fill=0)

    def ink_fraction(self, box):
        """Fraction of an image-space 1x box already covered by stroke/body/text ink."""
        s = self.ss
        x0, y0, x1, y1 = [int(round(v * s)) for v in box]
        x0, y0 = max(0, x0), max(0, y0)
        x1, y1 = min(self.W * s, x1), min(self.H * s, y1)
        if x1 <= x0 or y1 <= y0:
            return 1.0
        return float(self.ink[y0:y1, x0:x1].mean())

    def finish(self):
        """Downsample to 1x and return image + per-element 1x masks (full size, uint8)."""
        image = self.img.resize((self.W, self.H), Image.LANCZOS)
        records = []
        for index, el in enumerate(self.elements):
            x0, y0, x1, y1 = el["box_ss"]
            total = int(el["mask"].sum())
            visible = int((self.owner[y0:y1, x0:x1][el["mask"]] == index).sum())
            records.append(
                dict(
                    cls=el["cls"],
                    meta=el["meta"],
                    box_ss=el["box_ss"],
                    mask_ss=el["mask"],
                    visible_fraction=visible / total if total else 0.0,
                )
            )
        return image, records

    def full_mask(self, record):
        """1x float mask of one element, for geometric warps."""
        s = self.ss
        x0, y0, x1, y1 = record["box_ss"]
        big = np.zeros((self.H * s, self.W * s), np.float32)
        big[y0:y1, x0:x1] = record["mask_ss"]
        return big.reshape(self.H, s, self.W, s).mean(axis=(1, 3))


def box_from_ss(box_ss, ss, width, height):
    """Exact 1x box covering every supersampled ink pixel."""
    x0, y0, x1, y1 = box_ss
    return [
        max(0, math.floor(x0 / ss)),
        max(0, math.floor(y0 / ss)),
        min(width, math.ceil(x1 / ss)),
        min(height, math.ceil(y1 / ss)),
    ]
