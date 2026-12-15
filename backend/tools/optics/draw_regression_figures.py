# SPDX-License-Identifier: AGPL-3.0-only
"""Draw the two lens figures used by the optics upload regression tests.

They replace third-party diagrams, so every regression figure is the project's own
work. The figures are drawn at twice the size and scaled down for smooth lines.

    .venv\\Scripts\\python.exe -m backend.tools.optics.draw_regression_figures
"""

from pathlib import Path

import matplotlib
from PIL import Image, ImageDraw, ImageFont

ROOT = Path(__file__).resolve().parents[3]
OUT = ROOT / "fixtures/optics/regression"
FONT = Path(matplotlib.get_data_path()) / "fonts/ttf/DejaVuSans.ttf"
S = 2  # drawing scale
INK = (20, 20, 20)
GLASS = (170, 225, 245)
EDGE = (40, 70, 90)


class Figure:
    def __init__(self, width, height):
        self.image = Image.new("RGB", (width * S, height * S), "white")
        self.draw = ImageDraw.Draw(self.image)
        self.font = ImageFont.truetype(str(FONT), 19 * S)

    def line(self, *points, width=2, dash=None):
        pts = [(x * S, y * S) for x, y in points]
        if not dash:
            self.draw.line(pts, fill=INK, width=width * S)
            return
        for (x0, y0), (x1, y1) in zip(pts, pts[1:]):
            length = ((x1 - x0) ** 2 + (y1 - y0) ** 2) ** 0.5
            step = dash * S
            n = int(length // step)
            for i in range(0, n, 2):
                a, b = i / n, min(i + 1, n) / n
                self.draw.line([(x0 + (x1 - x0) * a, y0 + (y1 - y0) * a),
                                (x0 + (x1 - x0) * b, y0 + (y1 - y0) * b)], fill=INK, width=width * S)

    def arrow(self, a, b, width=2, head=12):
        """Line from a to b with a filled head at b."""
        (x0, y0), (x1, y1) = a, b
        self.line(a, b, width=width)
        dx, dy = x1 - x0, y1 - y0
        length = (dx * dx + dy * dy) ** 0.5
        ux, uy = dx / length, dy / length
        bx, by = x1 - ux * head, y1 - uy * head
        px, py = -uy * head * 0.45, ux * head * 0.45
        self.draw.polygon([(x1 * S, y1 * S), ((bx + px) * S, (by + py) * S), ((bx - px) * S, (by - py) * S)], fill=INK)

    def mid_arrow(self, a, b, t=0.5):
        """Direction marker part-way along a ray."""
        (x0, y0), (x1, y1) = a, b
        p = (x0 + (x1 - x0) * t, y0 + (y1 - y0) * t)
        q = (x0 + (x1 - x0) * (t - 0.02), y0 + (y1 - y0) * (t - 0.02))
        self.arrow(q, p, head=13)

    def dot(self, x, y, r=4):
        self.draw.ellipse(((x - r) * S, (y - r) * S, (x + r) * S, (y + r) * S), fill=INK)

    def text(self, x, y, value, anchor="la"):
        self.draw.text((x * S, y * S), value, font=self.font, fill=INK, anchor=anchor)

    def convex_lens(self, x, half_height, half_width):
        right = [(x + half_width * (1 - t * t), t) for t in (-1 + 2 * i / 40 for i in range(41))]
        outline = []
        for px, t in right:
            outline.append((px * S, (self.axis + t * half_height) * S))
        for px, t in reversed(right):
            outline.append(((2 * x - px) * S, (self.axis + t * half_height) * S))
        self.draw.polygon(outline, fill=GLASS, outline=EDGE, width=2 * S)

    def concave_lens(self, x, half_height, waist, rim):
        """Biconcave lens: rim half-width at the ends, waist half-width on the axis."""
        right, left = [], []
        for i in range(41):
            t = -1 + 2 * i / 40
            w = waist + (rim - waist) * t * t
            y = self.axis + t * half_height
            right.append(((x + w) * S, y * S))
            left.append(((x - w) * S, y * S))
        self.draw.polygon(right + list(reversed(left)), fill=GLASS, outline=EDGE, width=2 * S)

    def save(self, path):
        w, h = self.image.size
        self.image.resize((w // S, h // S), Image.LANCZOS).save(path, quality=92)
        print("wrote", path.relative_to(ROOT))


def concave_lens_figure(path):
    """Object at F in front of a concave lens; virtual, upright, diminished image."""
    fig = Figure(760, 480)
    fig.axis = 250
    lens_x, f = 450, 190
    obj_x, obj_h = lens_x - f, 85
    v = f / 2  # object at F: image half-way to the lens
    img_x, img_h = lens_x - v, obj_h / 2
    fig.line((20, fig.axis), (740, fig.axis))
    fig.concave_lens(lens_x, 135, 9, 32)
    fig.line((lens_x, 100), (lens_x, 405), width=1, dash=7)
    fig.arrow((obj_x, fig.axis), (obj_x, fig.axis - obj_h), width=3, head=15)
    fig.arrow((img_x, fig.axis), (img_x, fig.axis - img_h), width=2, head=11)
    top = (obj_x, fig.axis - obj_h)
    hit = (lens_x, fig.axis - obj_h)
    # Parallel ray diverges as if from the near focus.
    fig.line(top, hit)
    slope = obj_h / f
    far = (700, fig.axis - obj_h - slope * (700 - lens_x))
    fig.arrow(hit, far)
    fig.line((lens_x - f, fig.axis), hit, width=1, dash=6)
    # Ray through the centre goes straight on.
    k = (fig.axis - top[1]) / (lens_x - top[0])
    fig.arrow(top, (680, top[1] + k * (680 - top[0])))
    fig.mid_arrow(top, hit, 0.55)
    for x, label in ((lens_x - f, "F"), (lens_x - 2 * f, "2F"), (lens_x + f, "F")):
        fig.dot(x, fig.axis)
        fig.text(x, fig.axis + 12, label, anchor="ma")
    fig.text(obj_x - 12, fig.axis - obj_h - 40, "Object", anchor="ra")
    fig.text(img_x + 4, fig.axis + 40, "Image", anchor="ma")
    fig.text(lens_x, 62, "Diverging lens", anchor="ma")
    fig.save(path)


def compound_lens_figure(path):
    """A convex lens followed by a concave lens, forming an image on a screen."""
    fig = Figure(760, 480)
    fig.axis = 235
    obj_x, obj_h = 40, 80
    l1, l2, screen_x = 230, 410, 690
    fig.convex_lens(l1, 120, 24)
    fig.concave_lens(l2, 105, 10, 30)
    fig.line((20, fig.axis), (740, fig.axis))  # the axis shows through the glass
    fig.arrow((obj_x, fig.axis), (obj_x, fig.axis - obj_h), width=3, head=15)
    top = (obj_x, fig.axis - obj_h)
    focus = (345, fig.axis)
    # Parallel ray: through the convex lens towards its focus, then spread by the concave lens.
    a = (l1, top[1])
    fig.line(top, a)
    fig.mid_arrow(top, a, 0.55)
    b = (l2 - 10, fig.axis + (fig.axis - a[1]) * (l2 - 10 - focus[0]) / (focus[0] - l1))
    fig.line(a, b)
    fig.mid_arrow(a, b, 0.5)
    image = (screen_x, fig.axis + 55)
    fig.line(b, image)
    # Ray through the convex lens centre.
    k = (fig.axis - top[1]) / (l1 - obj_x)
    d = (l2 - 10, fig.axis + k * (l2 - 10 - l1))
    fig.line(top, (l1, fig.axis))
    fig.mid_arrow(top, (l1, fig.axis), 0.6)
    fig.line((l1, fig.axis), d)
    fig.line(d, image)
    fig.dot(*focus)
    # Screen seen edge-on: a grey bar behind the inverted image.
    fig.draw.rectangle(((screen_x + 4) * S, (fig.axis - 110) * S, (screen_x + 14) * S, (fig.axis + 110) * S),
                       fill=(150, 150, 150))
    fig.arrow((screen_x, fig.axis), image, width=2, head=12)
    fig.text(obj_x - 8, fig.axis - obj_h - 34, "Object")
    fig.text(l1, 70, "Convex lens", anchor="ma")
    fig.text(l2, 70, "Concave lens", anchor="ma")
    fig.text(screen_x + 9, fig.axis + 125, "Screen", anchor="ma")
    fig.save(path)


def main(out=OUT):
    out.mkdir(parents=True, exist_ok=True)
    concave_lens_figure(out / "concave-lens.jpg")
    compound_lens_figure(out / "compound-lenses.jpg")


if __name__ == "__main__":
    main()
