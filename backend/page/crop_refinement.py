# SPDX-License-Identifier: AGPL-3.0-only
"""Paragraph-aware figure boundaries; all coordinates remain in page pixels.

Text is masked only on an analysis copy. Delivered crops always use original pixels.
"""

import math

import cv2
import numpy as np

from .layout_detector import TEXT_KINDS


def area(box):
    return max(0, box[2] - box[0]) * max(0, box[3] - box[1])


def intersection(a, b):
    return area((max(a[0], b[0]), max(a[1], b[1]), min(a[2], b[2]), min(a[3], b[3])))


def distance(a, b):
    return math.hypot(max(a[0] - b[2], b[0] - a[2], 0), max(a[1] - b[3], b[1] - a[3], 0))


def union(boxes):
    return [
        min(b[0] for b in boxes),
        min(b[1] for b in boxes),
        max(b[2] for b in boxes),
        max(b[3] for b in boxes),
    ]


def clip(box, shape, pad=0):
    h, w = shape[:2]
    return [
        max(0, math.floor(box[0] - pad)),
        max(0, math.floor(box[1] - pad)),
        min(w, math.ceil(box[2] + pad)),
        min(h, math.ceil(box[3] + pad)),
    ]


def suppress_duplicates(regions):
    """Class-agnostic containment NMS; preserve adjacent, disjoint diagrams."""
    regions = list(regions)

    def contains(outer, inner):
        return (
            outer is not inner
            and area(inner.bbox) < 0.7 * area(outer.bbox)
            and intersection(inner.bbox, outer.bbox) > 0.85 * area(inner.bbox)
        )

    # An exercise frame proposed as one image yields to the separate diagrams
    # inside it; otherwise two figures would be read as one circuit.
    def holds_separate(outer):
        inner = [r for r in regions if contains(outer, r)]
        return any(
            intersection(a.bbox, b.bbox) < 0.15 * min(area(a.bbox), area(b.bbox))
            for i, a in enumerate(inner)
            for b in inner[i + 1 :]
        )

    regions = [r for r in regions if not holds_separate(r)]
    kept = []
    for region in sorted(regions, key=lambda r: r.confidence, reverse=True):
        if any(
            intersection(region.bbox, k.bbox) / min(area(region.bbox), area(k.bbox)) > 0.85
            for k in kept
        ):
            continue
        kept.append(region)
    return kept


def _closed_frame(mask, inset):
    """A frame runs along all four sides; an L- or U-shaped wire run does not."""
    rows, cols = mask.any(axis=1), mask.any(axis=0)
    sides = (
        mask[:inset].any(axis=0),
        mask[-inset:].any(axis=0),
        mask[:, :inset].any(axis=1),
        mask[:, -inset:].any(axis=1),
    )
    spans = (cols, cols, rows, rows)
    return all(side.sum() >= 0.6 * max(1, span.sum()) for side, span in zip(sides, spans))


class CropRefiner:
    def __init__(self, image, texts, regions):
        from .figures import _ink

        self.shape = image.shape
        self.texts = texts
        self.font = float(np.median([b[3] - b[1] for b in texts])) if texts else 12.0
        self.paragraphs = [
            list(r.bbox)
            for r in regions
            if r.kind in TEXT_KINDS
            and r.confidence >= 0.35
            and r.bbox[2] - r.bbox[0] > 7 * self.font
        ]
        self.layout_paragraphs = list(self.paragraphs)
        self.captions = [
            r.bbox for r in regions if r.kind == "figure_title" and r.confidence >= 0.35
        ]
        self.figure_titles = list(self.captions)
        # OCR often returns a full line even when the layout model misses prose.
        self.paragraphs += [b for b in texts if b[2] - b[0] > 8.5 * max(1, b[3] - b[1])]
        ink = _ink(cv2.cvtColor(image, cv2.COLOR_BGR2GRAY))
        _, _, raw_stats, _ = cv2.connectedComponentsWithStats(ink)
        self.bars = [
            list(map(int, (x, y, x + w, y + h)))
            for x, y, w, h, count in raw_stats[1:]
            if w > max(6 * self.font, 0.30 * image.shape[1])
            and w > 4 * h
            and h > 0.5 * self.font
            and count > 0.50 * w * h
        ]
        # Opening separates a thick heading from a thin exercise frame to which
        # it is connected. Connected-component filtering alone cannot do that.
        opened = cv2.morphologyEx(
            ink,
            cv2.MORPH_OPEN,
            np.ones(
                (max(3, round(0.35 * self.font)), max(15, round(0.15 * image.shape[1]))), np.uint8
            ),
        )
        _, _, heading_stats, _ = cv2.connectedComponentsWithStats(opened)
        # Thin printed rules (under an exercise heading, between sections) are
        # too slight to count as bars but still separate a label from a figure.
        thin = cv2.morphologyEx(
            ink, cv2.MORPH_OPEN, np.ones((1, max(15, round(6 * self.font))), np.uint8)
        )
        _, _, rule_stats, _ = cv2.connectedComponentsWithStats(thin)
        self.rules = [
            list(map(int, (x, y, x + w, y + h)))
            for x, y, w, h, _ in rule_stats[1:]
            if w > max(6 * self.font, 0.15 * image.shape[1]) and h < 0.5 * self.font
        ]
        self.bars += [
            list(map(int, (x, y, x + w, y + h)))
            for x, y, w, h, count in heading_stats[1:]
            if w > max(6 * self.font, 0.25 * image.shape[1]) and w > 4 * h
        ]
        self.captions += [
            r.bbox
            for r in regions
            if r.kind in {"paragraph_title", "header", "footer"} and r.confidence >= 0.35
        ]
        for a, b, c, d in texts:
            cv2.rectangle(ink, (int(a), int(b)), (math.ceil(c), math.ceil(d)), 0, -1)
        _, labels, stats, _ = cv2.connectedComponentsWithStats(ink)
        self.structures = []
        for index, (x, y, w, h, count) in enumerate(stats[1:], 1):
            if max(w, h) < max(24, 2.2 * self.font) or min(w, h) < max(5, 0.35 * self.font):
                continue
            if count < 20 or count / (w * h) > 0.65:
                continue  # filled exercise headings
            if max(w, h) > 12 * min(w, h) and (
                w > 0.55 * image.shape[1] or h > 0.55 * image.shape[0]
            ):
                continue  # column rules, page edges and section bars
            # Exercise frames surround content but are not part of the drawing.
            inset = max(2, round(min(w, h) * 0.07))
            interior = labels[y + inset : y + h - inset, x + inset : x + w - inset]
            if np.count_nonzero(interior == index) < 0.14 * count and _closed_frame(
                labels[y : y + h, x : x + w] == index, inset
            ):
                continue
            self.structures.append([int(x), int(y), int(x + w), int(y + h)])

    def is_paragraph(self, text, figure, *, layout_only=False):
        # OCR boxes a caption line taller than the layout model does; its centre
        # still falls inside the caption region.
        cx, cy = (text[0] + text[2]) / 2, (text[1] + text[3]) / 2
        if any(c[0] <= cx <= c[2] and c[1] <= cy <= c[3] for c in self.captions):
            return True
        if any(
            intersection(text, caption) / max(1, area(text)) > 0.5
            for caption in self.captions + self.bars
        ):
            return True
        for paragraph in self.layout_paragraphs if layout_only else self.paragraphs:
            # A broad layout text region can accidentally cover a figure. A label
            # already well inside its drawing should not inherit that assignment.
            if intersection(paragraph, figure) / max(1, area(figure)) > 0.65:
                continue
            if intersection(text, paragraph) / max(1, area(text)) > 0.65:
                return True
        return False

    def initial_box(self, region, anchors=()):
        box = list(region.bbox)
        cores = [s for s in self.structures if intersection(s, box) / area(s) > 0.65]
        blockers = self.paragraphs + self.captions + self.bars
        clean_cores = [
            s for s in cores if sum(intersection(p, s) for p in blockers) < 0.15 * area(s)
        ]
        if clean_cores:
            cores = clean_cores
        # Only tighten a model box when there is positive evidence of surrounding
        # prose/heading or a large frame. Otherwise preserve its visual extent.
        prose = sum(intersection(p, box) for p in blockers)
        if cores and prose > 0.08 * area(box):
            core = union(cores)
            if area(core) > 0.12 * area(box):
                box = core
        # OCR can mistake an entire short wire/resistor row for a word. Visible
        # physics parts in the surrounding model region protect that row from
        # being removed by the text mask.
        if anchors:
            protected = clip(union(anchors), self.shape, pad=0.65 * self.font)
            protected = [
                max(region.bbox[0], protected[0]),
                max(region.bbox[1], protected[1]),
                min(region.bbox[2], protected[2]),
                min(region.bbox[3], protected[3]),
            ]
            if area(protected):
                box = union([box, protected])
                if cores:
                    extent = clip(union(cores + [protected]), self.shape, pad=0.35 * self.font)
                    # Remove large empty margins without tightening onto a lone
                    # component: the drawing structures protect wires and rays.
                    if extent[0] - box[0] > 1.5 * self.font:
                        box[0] = extent[0]
                    if box[2] - extent[2] > 1.5 * self.font:
                        box[2] = extent[2]
        # Dark exercise headings are visual objects too. They must not pull the
        # figure's top boundary upward. Keep any drawing ink that overlaps a
        # slanted heading's y range rather than cutting through the diagram.
        if cores:
            core = union(cores)
            for bar in self.bars:
                overlap = max(0, min(box[2], bar[2]) - max(box[0], bar[0]))
                if overlap < 0.45 * (box[2] - box[0]):
                    continue
                if box[1] <= (bar[1] + bar[3]) / 2 < box[1] + 0.40 * (box[3] - box[1]):
                    box[1] = max(box[1], min(bar[3] + 2, core[1]))
        return clip(box, self.shape)

    def has_structure(self, box):
        return any(
            intersection(s, box) / area(s) > 0.65
            and area(s) > 0.025 * area(box)
            and not any(intersection(s, b) / area(s) > 0.4 for b in self.bars)
            for s in self.structures
        )

    def include_labels(self, box, *, competitors=(), anchors=()):
        """Attach whole labels once against a fixed box: no growth into paragraphs."""
        attached = [box]
        width, height = box[2] - box[0], box[3] - box[1]
        reach = max(1.5 * self.font, 0.065 * max(width, height))
        for text in self.texts:
            tw, th = text[2] - text[0], text[3] - text[1]
            if self.is_paragraph(text, box):
                continue
            if th > max(2 * self.font, 0.22 * height) or tw > max(0.65 * width, 6 * th):
                continue
            if tw > 11 * max(1, th):
                continue
            gap = distance(text, box)
            overlaps = intersection(text, box) > 0.1 * area(text)
            if not overlaps and gap > reach:
                continue
            corridor = union([text, box])
            if not overlaps and any(
                min(text[2], rule[2]) - max(text[0], rule[0]) > 0.5 * tw
                # The figure's own edge wire is not a separating rule.
                and not intersection(rule, box)
                and (
                    text[3] <= rule[1] + 1 and rule[3] < box[1] - 0.25 * self.font
                    or rule[1] > box[3] + 0.25 * self.font and rule[3] - 1 <= text[1]
                )
                for rule in self.rules
            ):
                continue
            if not overlaps and any(
                intersection(bar, corridor) > 0
                and distance(text, bar) < gap
                and distance(box, bar) < gap
                for bar in self.bars
            ):
                continue
            # Diagonally distant text is rarely a figure annotation. A component
            # anchor can establish ownership when a value sits at a corner.
            dx = max(box[0] - text[2], text[0] - box[2], 0)
            dy = max(box[1] - text[3], text[1] - box[3], 0)
            near_part = any(
                distance(text, a) < max(2 * th, 0.12 * max(width, height)) for a in anchors
            )
            overlap_x = max(0, min(box[2], text[2]) - max(box[0], text[0]))
            overlap_y = max(0, min(box[3], text[3]) - max(box[1], text[1]))
            diagonal = (dx and overlap_y < 0.4 * th) or (dy and overlap_x < 0.25 * tw)
            if (dx and dy or diagonal) and not near_part:
                continue
            if not overlaps and any(
                distance(text, other) + 0.25 * th < gap for other in competitors
            ):
                continue
            attached.append(text)
        result = clip(union(attached), self.shape, pad=max(3, 0.15 * self.font))
        return self._without_edge_captions(result)

    def _without_edge_captions(self, box):
        """A figure caption printed inside the image box is not part of the drawing."""
        x, y, r, b = box
        height = b - y
        for c in self.figure_titles:
            if min(r, c[2]) - max(x, c[0]) < 0.5 * (c[2] - c[0]):
                continue
            # The layout model's caption box can reach up into the figure's
            # lowest labels; never cut through a text line above the caption.
            mid = (c[1] + c[3]) / 2
            above = [t[3] for t in self.texts if t[3] < mid and t[1] < c[1] and t[3] > c[1] - self.font
                     and min(r, t[2]) > max(x, t[0])]
            below = [t[1] for t in self.texts if t[1] > mid and t[3] > c[3] and t[1] < c[3] + self.font
                     and min(r, t[2]) > max(x, t[0])]
            if y + 0.7 * height < c[1] < b:
                b = min(b, int(max([c[1] - 1] + [v + 2 for v in above])))
            elif y < c[3] < y + 0.3 * height:
                y = max(y, int(min([c[3] + 1] + [v - 2 for v in below])))
        return [x, y, r, b] if b - y > 0.5 * height else box
