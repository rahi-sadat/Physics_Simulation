# SPDX-License-Identifier: AGPL-3.0-only
"""One drawn object cannot be two things: resolve competing detector classes.

A detector can report a block and a cart, or a bob and a pulley, on the same
drawn shape. Those are rival readings of one object, not two objects. The
higher-confidence reading wins, except where measured topology decides: a rod
ends at a bob and never passes over a pulley, so a round shape at a rod's end is
the moving body. The losing reading is retained as an alternative for review.
"""

import math

MOVING = {"block", "cart", "ball", "bob"}
ROUND = {"ball", "bob", "pulley"}


def iou(a, b):
    w = max(0.0, min(a[2], b[2]) - max(a[0], b[0]))
    h = max(0.0, min(a[3], b[3]) - max(a[1], b[1]))
    inter = w * h
    union = (a[2] - a[0]) * (a[3] - a[1]) + (b[2] - b[0]) * (b[3] - b[1]) - inter
    return inter / union if union > 0 else 0.0


def centre(box):
    return [(box[0] + box[2]) / 2, (box[1] + box[3]) / 2]


def same_object(a, b):
    size = min(a.bbox[2] - a.bbox[0], a.bbox[3] - a.bbox[1], b.bbox[2] - b.bbox[0])
    return iou(a.bbox, b.bbox) >= 0.6 and math.dist(centre(a.bbox), centre(b.bbox)) <= max(
        2.0, 0.2 * size
    )


def contained(a, b):
    """Fraction of the smaller box that lies inside the other one."""
    w = max(0.0, min(a[2], b[2]) - max(a[0], b[0]))
    h = max(0.0, min(a[3], b[3]) - max(a[1], b[1]))
    smaller = min((a[2] - a[0]) * (a[3] - a[1]), (b[2] - b[0]) * (b[3] - b[1]))
    return w * h / smaller if smaller > 0 else 0.0


def part_of_same_body(a, b):
    # Solid bodies never overlap: a moving-body box mostly inside another is a
    # partial reading of that same body (common for a rotated block on a slope).
    return {a.type, b.type} <= MOVING and contained(a.bbox, b.bbox) >= 0.6


def rivals(a, b):
    return a.type == b.type or {a.type, b.type} <= MOVING or {a.type, b.type} <= ROUND


def touches(link, box, pad=6.0):
    x0, y0, x1, y1 = link.bbox
    return not (x1 < box[0] - pad or x0 > box[2] + pad or y1 < box[1] - pad or y0 > box[3] + pad)


def resolve(detections):
    """Return (kept detections, alternatives with the reason each lost)."""
    rods = [d for d in detections if d.type == "rod"]
    kept, alternatives = [], []
    for candidate in sorted(detections, key=lambda d: (-d.confidence, d.id)):
        rival = next((k for k in kept if rivals(k, candidate) and same_object(k, candidate)), None)
        if rival is None:
            part = next((k for k in kept if part_of_same_body(k, candidate)), None)
            if part is not None:
                # Keep the confident reading's class, covering the whole drawn body.
                union = [
                    min(part.bbox[0], candidate.bbox[0]),
                    min(part.bbox[1], candidate.bbox[1]),
                    max(part.bbox[2], candidate.bbox[2]),
                    max(part.bbox[3], candidate.bbox[3]),
                ]
                kept[kept.index(part)] = type(part)(part.id, part.type, union, part.confidence)
                alternatives.append(
                    {
                        **candidate.as_dict(),
                        "alternative_to": part.id,
                        "reason": "part_of_same_body",
                    }
                )
                continue
            kept.append(candidate)
            continue
        winner, loser, reason = rival, candidate, "lower_confidence_reading"
        pair = {rival.type, candidate.type}
        if "pulley" in pair and pair & {"bob", "ball"}:
            body = rival if rival.type != "pulley" else candidate
            if any(touches(rod, body.bbox) for rod in rods):
                winner = body
                loser = candidate if body is rival else rival
                reason = "round_object_at_rod_end_is_a_body"
        if winner is not rival:
            kept[kept.index(rival)] = winner
        alternatives.append({**loser.as_dict(), "alternative_to": winner.id, "reason": reason})
    kept.sort(key=lambda d: (d.bbox[1], d.bbox[0], d.id))
    return kept, alternatives
