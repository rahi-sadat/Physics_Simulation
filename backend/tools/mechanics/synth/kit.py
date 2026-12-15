# SPDX-License-Identifier: AGPL-3.0-only
"""Reusable mechanics parts. Each part is ONE canvas element with ONE class.

Annotation conventions follow the CVAT reference set (mechanics_v1, 60 images):
- text_label: every diagram label (values, symbols, words); titles/captions/paragraphs: unlabeled
- arrow_force / arrow_velocity: shaft + head of a physical arrow; the free 'g' indicator: unlabeled
- floor: the floor line or a table top; ground_hatch: hatch strokes; ceiling: the support bar
- wall: cliffs, buildings, walls; incline: the whole wedge; rope: each straight string piece
- pivot: hinge point or pulley axle; pulley: the wheel; rod: rigid link or pulley bracket
- axis: dashed reference/vertical lines and coordinate axes; angle_mark: the arc only
- dimension_line: measurement line with its ends (not its text)
"""

import math

import numpy as np

from . import text as T
from .canvas import arc_points


def unit(v):
    v = np.asarray(v, float)
    return v / np.hypot(*v)


def perp(v):
    return np.array([-v[1], v[0]])


class Kit:
    def __init__(self, canvas, style, rng):
        self.cv, self.st, self.rng = canvas, style, rng
        self.s = style["scale"]
        self.pending = []

    # ---- strokes -----------------------------------------------------------------
    def arrow(self, p0, p1, cls, colour=None, width=None, head=None, dash=None, **meta):
        """Straight arrow p0 -> p1 (scene coords). cls None = unlabeled (e.g. g indicator)."""
        colour = colour or (
            self.st["arrow_force"]
            if cls == "arrow_force"
            else self.st["arrow_velocity"]
            if cls == "arrow_velocity"
            else self.st["ink"]
        )
        width = width or self.st["lw"] * 1.15
        head = head or self.st["head"]
        p0, p1 = np.asarray(p0, float), np.asarray(p1, float)
        d = unit(p1 - p0)
        n = perp(d)
        hl = max(9.0 * self.s, 4.2 * width)
        hw = hl * 0.42
        base = p1 - d * hl
        with self.cv.element(cls, **meta) as e:
            if head == "filled":
                e.line([p0, p1 - d * hl * 0.6], colour, width, dash=dash)
                e.polygon([p1, base + n * hw, base - n * hw], fill=colour, outline=colour, width=1)
            else:
                e.line([p0, p1 - d * width * 0.4], colour, width, dash=dash)
                e.line([base + n * hw, p1, base - n * hw], colour, width, joint="curve")
        return p0, p1

    def dimension(self, p0, p1, ends=None, colour=None, ext=None):
        """Measurement line with arrowheads or ticks. ext: (vector, length) extension lines (unlabeled)."""
        colour = colour or self.st["ink"]
        ends = ends or self.rng.choice(["arrows", "arrows", "ticks"])
        p0, p1 = np.asarray(p0, float), np.asarray(p1, float)
        d, w = unit(p1 - p0), self.st["thin"]
        n = perp(d)
        hl = max(8.0 * self.s, 5 * w)
        if ext is not None:
            v, length = ext
            with self.cv.element(None) as e:
                for p in (p0, p1):
                    e.line([p - unit(v) * 4 * self.s, p + unit(v) * length], colour, w * 0.8)
        with self.cv.element("dimension_line") as e:
            e.line([p0, p1], colour, w)
            if ends == "arrows":
                for tip, dd in ((p0, d), (p1, -d)):
                    b = tip + dd * hl
                    e.polygon(
                        [tip, b + n * hl * 0.35, b - n * hl * 0.35],
                        fill=colour,
                        outline=colour,
                        width=1,
                    )
            else:
                for p in (p0, p1):
                    e.line([p - n * hl * 0.6, p + n * hl * 0.6], colour, w)
        return (p0 + p1) / 2

    def floor(self, x0, x1, y, hatch=True, hatch_style=None, depth=None):
        ink, lw = self.st["ink"], self.st["lw"]
        with self.cv.element("floor") as e:
            e.line([(x0, y), (x1, y)], ink, lw * 1.1)
        if hatch:
            self.hatch_strip(
                (x0, y),
                (x1, y),
                depth or self.rng.uniform(10, 18) * self.s,
                below=True,
                style=hatch_style,
            )

    def hatch_strip(self, a, b, depth, below=True, style=None, cls="ground_hatch"):
        """Short slanted strokes along segment a-b on one side."""
        style = style or self.rng.choice(["slash", "slash", "slash_box", "back"])
        ink = self.st["ink"]
        a, b = np.asarray(a, float), np.asarray(b, float)
        d = unit(b - a)
        n = perp(d) * (1 if below else -1)
        if n[1] < 0 and below or n[1] > 0 and not below:
            n = -n
        length = np.hypot(*(b - a))
        gap = self.rng.uniform(9, 15) * self.s
        slant = 1 if style != "back" else -1
        with self.cv.element(cls) as e:
            t = gap * 0.5
            while t < length - gap * 0.3:
                p = a + d * t
                e.line(
                    [p + d * 0.0 + n * 1.5, p - d * slant * depth * 0.7 + n * depth],
                    ink,
                    self.st["thin"],
                )
                t += gap
            if style == "slash_box":
                e.line([a + n * depth, b + n * depth], ink, self.st["thin"])

    def ceiling(self, cx, half, y, hatch=True):
        """Support bar whose lower edge is at y. Returns bar box (scene)."""
        rng, ink = self.rng, self.st["ink"]
        h = rng.uniform(8, 16) * self.s
        kind = rng.choice(["wood", "plain", "hatched", "line"])
        fill = None
        if kind == "wood":
            fill = (
                (196, 150, 105)
                if self.st["look"] != "clean" or self.st["colored"]
                else (215, 215, 215)
            )
        elif kind == "plain":
            fill = (205, 205, 215) if self.st["colored"] else (230, 230, 230)
        with self.cv.element("ceiling") as e:
            if kind == "line":
                e.line([(cx - half, y), (cx + half, y)], ink, self.st["lw"] * 1.4)
                h = 0
            else:
                pts = [(cx - half, y - h), (cx + half, y - h), (cx + half, y), (cx - half, y)]
                e.polygon(
                    pts, fill=fill if fill else self.st["paper"], outline=ink, width=self.st["thin"]
                )
                if kind == "hatched":
                    k = cx - half + 6 * self.s
                    while k < cx + half - 2:
                        e.line([(k, y), (min(k + h, cx + half), y - h)], ink, self.st["thin"] * 0.8)
                        k += 9 * self.s
        if hatch:
            self.hatch_strip(
                (cx - half, y - h), (cx + half, y - h), rng.uniform(9, 15) * self.s, below=False
            )
        return y - h

    def pivot(self, p, style=None):
        style = style or self.rng.choice(["dot", "dot", "ring", "mount"])
        ink, r = self.st["ink"], self.rng.uniform(6.0, 11.0) * self.s
        with self.cv.element("pivot") as e:
            if style == "dot":
                e.circle(p, r, fill=ink)
            elif style == "ring":
                e.circle(p, r * 1.2, fill=self.st["paper"], outline=ink, width=self.st["thin"])
                e.circle(p, r * 0.45, fill=ink)
            else:  # small triangular mount with a hinge pin
                e.polygon(
                    [(p[0] - r * 1.6, p[1] - r * 2.2), (p[0] + r * 1.6, p[1] - r * 2.2), p],
                    fill=(120, 120, 140) if self.st["colored"] else (90, 90, 90),
                )
                e.circle(p, r * 0.8, fill=ink)

    def bob(self, c, r, cls="bob", kind=None):
        rng, ink = self.rng, self.st["ink"]
        kind = kind or rng.choice(
            ["sphere", "sphere", "sphere", "flat", "ring", "cylinder", "disk"]
        )
        colour = self.st["body"] or rng.choice([(150, 150, 150), (120, 120, 120), (190, 190, 190)])
        if not self.st["colored"] and kind == "sphere" and rng.random() < 0.4:
            colour = (130, 130, 130)
        with self.cv.element(cls, kind=kind) as e:
            if kind == "sphere":
                e.shaded_circle(c, r, colour, ink, self.st["thin"])
            elif kind == "flat":
                e.circle(
                    c,
                    r,
                    fill=colour if self.st["colored"] else self.st["paper"],
                    outline=ink,
                    width=self.st["lw"],
                )
            elif kind == "ring":
                e.circle(c, r, outline=ink, width=max(2.5, r * 0.28))
            elif kind == "cylinder":
                w, h = r * 1.6, r * 1.5
                x, y = c
                e.polygon(
                    [
                        (x - w / 2, y - h / 2),
                        (x + w / 2, y - h / 2),
                        (x + w / 2, y + h / 2),
                        (x - w / 2, y + h / 2),
                    ],
                    fill=colour,
                    outline=ink,
                    width=self.st["thin"],
                )
                e.ellipse(
                    (x - w / 2, y - h / 2 - r * 0.25, x + w / 2, y - h / 2 + r * 0.25),
                    fill=colour,
                    outline=ink,
                    width=self.st["thin"],
                )
                e.ellipse(
                    (x - w / 2, y + h / 2 - r * 0.25, x + w / 2, y + h / 2 + r * 0.25),
                    fill=colour,
                    outline=ink,
                    width=self.st["thin"],
                )
            else:  # disk seen at an angle
                e.ellipse(
                    (c[0] - r * 1.3, c[1] - r * 0.7, c[0] + r * 1.3, c[1] + r * 0.7),
                    fill=colour,
                    outline=ink,
                    width=self.st["thin"],
                )
        return kind

    def block(self, c, w, h, angle_deg=0.0, crate=None, cls="block", colour=None):
        """Rotated rectangle centred at c; angle measured like the slope (scene coords, y down)."""
        a = math.radians(angle_deg)
        u = np.array([math.cos(a), -math.sin(a)])
        v = np.array([math.sin(a), math.cos(a)])  # 'down' in the block frame
        c = np.asarray(c, float)
        pts = [
            c - u * w / 2 - v * h / 2,
            c + u * w / 2 - v * h / 2,
            c + u * w / 2 + v * h / 2,
            c - u * w / 2 + v * h / 2,
        ]
        if colour is None:
            colour = (
                self.st["body"]
                if self.st["colored"]
                else self.rng.choice([self.st["paper"], (200, 200, 200), (170, 170, 170)])
            )
        crate = self.rng.random() < 0.18 if crate is None else crate
        look = self.rng.choices(["flat", "3d", "wood"], [0.55, 0.25, 0.20])[0]
        ink = self.st["ink"]
        with self.cv.element(cls, look=look) as e:
            if look == "3d":  # extruded box (top + side faces), as in AI-drawn textbook art
                d = (u * 0.22 - v * 0.22) * min(w, h)
                dark = tuple(int(x * 0.72) for x in colour)
                light = tuple(min(255, int(x * 1.15 + 20)) for x in colour)
                e.polygon(
                    [pts[0], pts[1], pts[1] + d, pts[0] + d],
                    fill=light,
                    outline=ink,
                    width=self.st["thin"],
                )
                e.polygon(
                    [pts[1], pts[2], pts[2] + d, pts[1] + d],
                    fill=dark,
                    outline=ink,
                    width=self.st["thin"],
                )
            if look == "wood":
                colour = self.rng.choice([(196, 140, 80), (176, 120, 66), (210, 160, 100)])
            e.polygon(pts, fill=colour, outline=ink, width=self.st["lw"])
            if look == "wood":  # planks + cross brace
                for t in (0.25, 0.5, 0.75):
                    e.line(
                        [pts[0] + (pts[3] - pts[0]) * t, pts[1] + (pts[2] - pts[1]) * t],
                        (110, 70, 35),
                        self.st["thin"] * 0.8,
                    )
                e.line([pts[0], pts[2]], (110, 70, 35), self.st["thin"])
            if crate and look == "flat":
                for t in (0.33, 0.66):
                    e.line(
                        [pts[0] + (pts[3] - pts[0]) * t, pts[1] + (pts[2] - pts[1]) * t],
                        self.st["ink"],
                        self.st["thin"] * 0.8,
                    )
        return pts

    def rope(self, p0, p1, colour=None, dash=None, width=None):
        with self.cv.element("rope") as e:
            e.line([p0, p1], colour or self.st["ink"], width or self.st["lw"] * 0.85, dash=dash)

    def angle(self, c, r, a0, a1, double=False):
        with self.cv.element("angle_mark") as e:
            e.line(arc_points(c, r, a0, a1), self.st["ink"], self.st["thin"])
            if double:
                e.line(arc_points(c, r * 1.15, a0, a1), self.st["ink"], self.st["thin"])
        mid = math.radians((a0 + a1) / 2)
        return (c[0] + r * 1.05 * math.cos(mid), c[1] - r * 1.05 * math.sin(mid)), (
            math.cos(mid),
            -math.sin(mid),
        )

    def axis(self, p0, p1, dashed=True, arrow=False):
        ink = self.st["ink"]
        with self.cv.element("axis") as e:
            e.line([p0, p1], ink, self.st["thin"], dash=self.st["dash"] if dashed else None)
            if arrow:
                d = unit(np.asarray(p1, float) - p0)
                n = perp(d)
                hl = 9 * self.s
                b = np.asarray(p1) - d * hl
                e.polygon([p1, b + n * hl * 0.4, b - n * hl * 0.4], fill=ink)

    def gravity(self, p, length=None):
        """Free 'g' indicator: arrow unlabeled (reference convention), its text labeled."""
        length = length or self.rng.uniform(40, 70) * self.s
        colour = (
            self.st["ink"]
            if self.rng.random() < 0.6
            else self.rng.choice([(30, 120, 70), (40, 40, 160), (150, 30, 120)])
        )
        self.arrow(p, (p[0], p[1] + length), None, colour=colour, width=self.st["thin"] * 1.3)
        self.label([("g", "i")], (p[0], p[1] + length * 0.4), prefer=[(1, 0), (-1, 0)])

    # ---- labels --------------------------------------------------------------------
    def label(self, runs, anchor, **kw):
        """Queue a text_label. Labels are placed after ALL geometry is drawn, so no
        later stroke can cover a label and every label avoids every stroke."""
        self.pending.append((runs, np.asarray(anchor, float).copy(), kw))

    def flush(self):
        placed = 0
        for runs, anchor, kw in self.pending:
            placed += self._place(runs, anchor, **kw) is not None
        self.pending = []
        return placed

    def _place(
        self,
        runs,
        anchor,
        prefer=None,
        size=None,
        colour=None,
        boxed=None,
        leader=False,
        gap=None,
        required=False,
        inside=False,
    ):
        """Place one text_label near a scene anchor without covering existing ink.

        Returns the 1x image-space box, or None when no clean place exists.
        """
        st, cv = self.st, self.cv
        size = size or st["label_size"] * self.rng.uniform(0.9, 1.1)
        colour = colour or st["label_colour"]
        boxed = st["boxed_labels"] and self.rng.random() < 0.55 if boxed is None else boxed
        rgba = T.render(runs, size, colour, st["font"], st["bangla_face"], ss=cv.ss)
        w, h = rgba.width / cv.ss, rgba.height / cv.ss
        ax, ay = cv.T(anchor)
        g = (gap if gap is not None else 7 * self.s) + (4 * self.s if boxed else 0)
        pad = (5 if boxed else 3) * self.s
        dirs = prefer or [(0, -1), (1, 0), (-1, 0), (0, 1), (1, -1), (-1, -1), (1, 1), (-1, 1)]
        if cv.mirror:
            dirs = [(-dx, dy) for dx, dy in dirs]
        margin = 6
        best = None
        if inside:  # written on a body (e.g. 'm' on a block): centred, only text must not collide
            box = (ax - w / 2 - pad, ay - h / 2 - pad, ax + w / 2 + pad, ay + h / 2 + pad)
            if any(
                box[0] < b[2] and box[2] > b[0] and box[1] < b[3] and box[3] > b[1]
                for b in cv.text_boxes
            ):
                return None
            best = (0.0, ax, ay, box)
            boxed = False
        for rad in () if inside else (1.0, 1.5, 2.2, 3.2):
            for dx, dy in dirs:
                cx = ax + dx * (w / 2 + g) * rad
                cy = ay + dy * (h / 2 + g) * rad
                box = (cx - w / 2 - pad, cy - h / 2 - pad, cx + w / 2 + pad, cy + h / 2 + pad)
                if (
                    box[0] < margin
                    or box[1] < margin
                    or box[2] > cv.W - margin
                    or box[3] > cv.H - margin
                ):
                    continue
                if any(
                    box[0] < b[2] and box[2] > b[0] and box[1] < b[3] and box[3] > b[1]
                    for b in cv.text_boxes
                ):
                    continue
                f = cv.ink_fraction(box)
                if best is None or f < best[0]:
                    best = (f, cx, cy, box)
                if f <= 0.002:
                    break
            if best and best[0] <= 0.002:
                break
        if best is None or best[0] > (0.06 if required else 0.02):
            return None
        _, cx, cy, box = best
        if boxed:
            fill = st["paper"] if self.rng.random() < 0.7 else (250, 240, 215)
            corners = [
                cv.T((box[0], box[1])),
                cv.T((box[2], box[1])),
                cv.T((box[2], box[3])),
                cv.T((box[0], box[3])),
            ]
            with cv.element(None) as e:
                e.polygon(
                    corners,
                    fill=fill,
                    outline=st["ink"] if self.rng.random() < 0.7 else (150, 110, 60),
                    width=st["thin"] * 0.8,
                )
        with cv.element(
            "text_label", text="".join(t for t, k in runs if not k.startswith("bn"))
        ) as e:
            e.image(rgba, (cx - w / 2, cy - h / 2))
        cv.text_boxes.append(box)
        if leader:
            self._leader(box, (ax, ay))
        return box

    def _leader(self, box, target_img):
        """Thin unlabeled pointer from a label to its object (image coords)."""
        cx, cy = (box[0] + box[2]) / 2, (box[1] + box[3]) / 2
        tx, ty = target_img
        d = np.array([tx - cx, ty - cy])
        if np.hypot(*d) < 25:
            return
        d = unit(d)
        # leave the box edge
        t = min(
            ((box[2] - box[0]) / 2 + 3) / max(abs(d[0]), 1e-6),
            ((box[3] - box[1]) / 2 + 3) / max(abs(d[1]), 1e-6),
        )
        start = np.array([cx, cy]) + d * t
        end = np.array([tx, ty]) - d * 6 * self.s
        if np.dot(end - start, d) < 12:
            return
        cvT = self.cv.T
        with self.cv.element(None) as e:
            e.line([cvT(start), cvT(end)], self.st["ink"], self.st["thin"] * 0.8)
            n = perp(d)
            b = end - d * 8 * self.s
            e.polygon(
                [cvT(end), cvT(b + n * 3 * self.s), cvT(b - n * 3 * self.s)], fill=self.st["ink"]
            )

    # ---- vocabulary ------------------------------------------------------------------
    def bn(self):
        return self.st["bangla"]

    def value(self, symbol, number, unit, word=None, italic=True, sub=None):
        """'u = 18 m/s', optionally prefixed with a Bangla word ('কোণ θ = 30°')."""
        runs = []
        if word and self.bn() and self.rng.random() < 0.7:
            runs.append((" ", f"bn:{word}"))
        runs.append((symbol, "i" if italic else "r"))
        if sub:
            runs.append((sub, "sub"))
        num_kind = "bnd" if self.bn() and self.rng.random() < 0.3 else "r"
        runs.append((" = ", "r"))
        runs.append((number, num_kind))
        if unit == "ms" and self.rng.random() < 0.4:
            runs += [(" m s", "r"), ("−1", "sup")]
        elif unit == "ms":
            runs.append((" m/s", "r"))
        elif unit == "deg":
            runs.append(("°", "r"))
        elif unit:
            runs.append((" " + unit, "r"))
        return runs

    def deg(self, value):
        kind = "bnd" if self.bn() and self.rng.random() < 0.3 else "r"
        return [(str(value), kind), ("°", "r")]
