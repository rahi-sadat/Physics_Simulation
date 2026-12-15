# SPDX-License-Identifier: AGPL-3.0-only
"""Compose a synthetic textbook page: paragraph text and three figures from three domains.

Used by the page-pipeline tests (figure layout + domain routing). Output:
fixtures/pages/mixed_page.png and its ground truth mixed_page.json.
"""

import json
import sys
from pathlib import Path

import cv2
import numpy as np

ROOT = Path(__file__).resolve().parents[3]
FIGURES = [
    ("circuit", ROOT / "frontend/public/samples/parallel-circuit.png"),
    ("optics", ROOT / "frontend/public/optics/library/03_convex_lens_between_F_2F.png"),
    ("mechanics", ROOT / "backend/tests/mechanics/assets/user-pendulum.png"),
]
TEXT = (
    "Exercise 4. Study each figure below. Find the equivalent resistance, "
    "locate the image formed by the lens and find the period of the pendulum."
)


def fit(image, width):
    scale = width / image.shape[1]
    return cv2.resize(image, None, fx=scale, fy=scale, interpolation=cv2.INTER_AREA)


def paragraph(page, y, text, width=1340, x=80):
    words, line = text.split(), ""
    for word in words:
        trial = (line + " " + word).strip()
        if cv2.getTextSize(trial, cv2.FONT_HERSHEY_SIMPLEX, 0.85, 2)[0][0] > width:
            cv2.putText(page, line, (x, y), cv2.FONT_HERSHEY_SIMPLEX, 0.85, (30, 30, 30), 2, cv2.LINE_AA)
            y += 40
            line = word
        else:
            line = trial
    cv2.putText(page, line, (x, y), cv2.FONT_HERSHEY_SIMPLEX, 0.85, (30, 30, 30), 2, cv2.LINE_AA)
    return y + 60


def main(out=ROOT / "fixtures/pages"):
    out.mkdir(parents=True, exist_ok=True)
    page = np.full((2000, 1500, 3), 255, np.uint8)
    y = paragraph(page, 110, TEXT)
    truth = []
    slots = [(80, y, 640), (800, y, 620), (80, y + 640, 640)]
    for (domain, path), (x, top, width) in zip(FIGURES, slots):
        fig = cv2.imread(str(path))
        fig = fit(fig, width)
        h = min(fig.shape[0], 600)
        page[top : top + h, x : x + width] = fig[:h]
        truth.append({"domain": domain, "bbox": [x, top, x + width, top + h]})
        cv2.putText(page, f"Fig. {len(truth)}", (x + width // 2 - 40, top + h + 36),
                    cv2.FONT_HERSHEY_SIMPLEX, 0.8, (30, 30, 30), 2, cv2.LINE_AA)
    paragraph(page, 1880, "Answer all parts. Use g = 9.8 m/s^2 where needed.")
    cv2.imwrite(str(out / "mixed_page.png"), page)
    (out / "mixed_page.json").write_text(json.dumps({"figures": truth}, indent=2))
    print(out / "mixed_page.png")


if __name__ == "__main__":
    main(*(Path(a) for a in sys.argv[1:]))


def second_page(out=ROOT / "fixtures/pages"):
    """A second page (mirror, incline, parallel circuit) and a 2-page PDF of both pages."""
    from PIL import Image

    page = np.full((2000, 1500, 3), 255, np.uint8)
    y = paragraph(page, 110, "Exercise 5. For each figure, predict what changes when you move the object, "
                  "steepen the incline or remove one resistor. Then check it in the lab.")
    items = [
        (ROOT / "frontend/public/optics/library/06_concave_mirror_beyond_C.png", (80, y, 700)),
        (ROOT / "frontend/public/samples/incline.png", (840, y + 40, 580)),
        (ROOT / "frontend/public/samples/series-parallel.png", (300, y + 760, 820)),
    ]
    for path, (x, top, width) in items:
        fig = fit(cv2.imread(str(path)), width)
        h = min(fig.shape[0], 680)
        page[top : top + h, x : x + width] = fig[:h]
    cv2.imwrite(str(out / "second_page.png"), page)
    first = Image.open(out / "mixed_page.png").convert("RGB")
    second = Image.open(out / "second_page.png").convert("RGB")
    first.save(out / "two_pages.pdf", save_all=True, append_images=[second], resolution=150)
    print(out / "two_pages.pdf")
