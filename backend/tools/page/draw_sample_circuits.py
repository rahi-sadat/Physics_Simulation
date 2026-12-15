# SPDX-License-Identifier: AGPL-3.0-only
"""Draw the two circuit figures used by the home-page samples and the test pages.

They replace scanned textbook circuits, so every sample figure is the project's own
work. The figures are drawn at twice the size and scaled down for smooth lines.

    .venv\\Scripts\\python.exe -m backend.tools.page.draw_sample_circuits
"""

from pathlib import Path

import matplotlib
from PIL import Image, ImageDraw, ImageFont

ROOT = Path(__file__).resolve().parents[3]
OUT = ROOT / "frontend/public/samples"
FONT = Path(matplotlib.get_data_path()) / "fonts/ttf/DejaVuSerif.ttf"
S = 2  # drawing scale
INK = (25, 25, 25)


class Figure:
    def __init__(self, width, height):
        self.image = Image.new("RGB", (width * S, height * S), "white")
        self.draw = ImageDraw.Draw(self.image)
        self.font = ImageFont.truetype(str(FONT), 26 * S)

    def wire(self, *points):
        self.draw.line([(x * S, y * S) for x, y in points], fill=INK, width=3 * S, joint="curve")

    def dot(self, x, y):
        r = 6 * S
        self.draw.ellipse((x * S - r, y * S - r, x * S + r, y * S + r), fill=INK)

    def text(self, x, y, value):
        self.draw.text((x * S, y * S), value, font=self.font, fill=INK)

    def resistor(self, a, b, peaks=6, amplitude=13):
        """Zigzag resistor from a to b (vertical or horizontal), wire leads included."""
        (x0, y0), (x1, y1) = a, b
        vertical = x0 == x1
        length = (y1 - y0) if vertical else (x1 - x0)
        lead = length * 0.22
        body = length - 2 * lead
        points = [a]
        for i in range(2 * peaks + 1):
            t = lead + body * i / (2 * peaks)
            side = 0 if i in (0, 2 * peaks) else (amplitude if i % 2 else -amplitude)
            points.append((x0 + side, y0 + t) if vertical else (x0 + t, y0 + side))
        points.append(b)
        self.wire(*points)

    def battery(self, x, top, bottom):
        """Cell on a vertical wire: long plate (+) above the short plate (-)."""
        mid = (top + bottom) / 2
        self.wire((x, top), (x, mid - 10))
        self.wire((x, mid + 10), (x, bottom))
        self.draw.line([((x - 34) * S, (mid - 10) * S), ((x + 34) * S, (mid - 10) * S)], fill=INK, width=3 * S)
        self.draw.line([((x - 17) * S, (mid + 10) * S), ((x + 17) * S, (mid + 10) * S)], fill=INK, width=7 * S)

    def save(self, path):
        w, h = self.image.size
        self.image.resize((w // S, h // S), Image.LANCZOS).save(path)
        print(path)


def parallel(path):
    f = Figure(700, 470)
    left, right, top, bottom = 110, 600, 90, 390
    f.battery(left, top, bottom)
    f.text(4, 222, "12 V")
    f.wire((left, top), (right, top))
    f.wire((left, bottom), (right, bottom))
    for x, name, value in [(280, "R₁", "6 Ω"), (440, "R₂", "3 Ω"), (right, "R₃", "2 Ω")]:
        f.resistor((x, top), (x, bottom))
        f.text(x + 22, 200, name)
        f.text(x + 22, 238, value)
        if x != right:
            f.dot(x, top)
            f.dot(x, bottom)
    f.save(path)


def series_parallel(path):
    f = Figure(720, 470)
    left, right, top, bottom = 110, 610, 110, 400
    f.battery(left, top, bottom)
    f.text(4, 238, "9 V")
    f.resistor((left, top), (330, top))
    f.text(200, 10, "R₁")
    f.text(200, 48, "4 Ω")
    f.wire((330, top), (right, top))
    f.wire((left, bottom), (right, bottom))
    for x, name, value in [(450, "R₂", "6 Ω"), (right, "R₃", "3 Ω")]:
        f.resistor((x, top), (x, bottom))
        f.text(x + 22, 215, name)
        f.text(x + 22, 253, value)
    f.dot(450, top)
    f.dot(450, bottom)
    f.save(path)


def main(out=OUT):
    out.mkdir(parents=True, exist_ok=True)
    parallel(out / "parallel-circuit.png")
    series_parallel(out / "series-parallel.png")


if __name__ == "__main__":
    import sys

    main(*(Path(a) for a in sys.argv[1:]))
