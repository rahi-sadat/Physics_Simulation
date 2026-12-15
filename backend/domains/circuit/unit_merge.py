# SPDX-License-Identifier: AGPL-3.0-only
"""Living Physics enhancement to the imported circuit reader (kept outside the
hash-pinned import so the original files stay byte-identical).

OCR often splits a printed value such as "230 V" into a bare "230" and a lone "V".
Alone, the number fails the unit check (unit_mismatch) and the unit is not parseable,
so the source silently fell back to an assumed 12 V. Joining the two tokens before
association lets the printed value reach the simulation.
"""

import re

_BARE_NUMBER = re.compile(r"^\d+(?:[.,]\d+)?$")
_UNIT_ONLY = re.compile(r"^(?:k|K|M|m|µ|μ|u|n|p)?(?:V|Ω|ohm|A|F|H|W)$")


def merge_split_units(texts):
    """Join a bare number with a unit-only token printed just after it on the same line."""
    used = set()
    for i, num in enumerate(texts):
        if i in used or num.get("user_confirmed") or not _BARE_NUMBER.match(num["text"].strip()):
            continue
        a = num["bbox"]
        height = max(1.0, a[3] - a[1])
        best, best_gap = None, None
        for j, unit in enumerate(texts):
            if j == i or j in used or unit.get("user_confirmed"):
                continue
            if not _UNIT_ONLY.match(unit["text"].strip()):
                continue
            b = unit["bbox"]
            gap = b[0] - a[2]
            overlap = min(a[3], b[3]) - max(a[1], b[1])
            if -0.3 * height <= gap <= 1.2 * height and overlap >= 0.5 * min(height, b[3] - b[1]):
                if best_gap is None or gap < best_gap:
                    best, best_gap = j, gap
        if best is None:
            continue
        unit = texts[best]
        b = unit["bbox"]
        num["text"] = f"{num['text'].strip()} {unit['text'].strip()}"
        if "normalized_text" in num:
            num["normalized_text"] = num["text"]
        num["bbox"] = [min(a[0], b[0]), min(a[1], b[1]), max(a[2], b[2]), max(a[3], b[3])]
        num["confidence"] = min(num.get("confidence", 1.0), unit.get("confidence", 1.0))
        num.setdefault("normalizations", []).append("merged_split_unit")
        used.add(best)
    for j in sorted(used, reverse=True):
        del texts[j]
    return texts


def infer_source_units(components, texts):
    """A bare number printed right beside a battery/source symbol is its voltage.

    The imported reader refuses unitless numbers (it must not fabricate values), so a
    "230" whose "V" the OCR dropped left the source at an assumed 12 V. Only the case
    where the number's nearest component is a voltage source, close to it, and no
    other number competes is accepted; the value is marked as inferred at reduced
    confidence so the student still sees it as something to confirm.
    """
    from ...core.value_tokens import component_unit

    sources = [c for c in components if component_unit(c.type) == "V"]
    if not sources:
        return texts

    def distance(box, comp):
        x0, y0, x1, y1 = comp.bbox
        cx, cy = (box[0] + box[2]) / 2, (box[1] + box[3]) / 2
        dx = max(x0 - cx, 0, cx - x1)
        dy = max(y0 - cy, 0, cy - y1)
        return (dx * dx + dy * dy) ** 0.5

    # The legacy OCR path already infers units for bare values natively; only the hybrid
    # path (which rejects them as unit_mismatch) needs this.
    bare = [
        t
        for t in texts
        if t.get("ocr_backend") == "hybrid"
        and not t.get("user_confirmed")
        and _BARE_NUMBER.match(t["text"].strip())
    ]
    for source in sources:
        size = max(source.bbox[2] - source.bbox[0], source.bbox[3] - source.bbox[1], 24)
        near = [t for t in bare if distance(t["bbox"], source) <= 1.6 * size]
        if len(near) != 1:
            continue
        token = near[0]
        nearest = min(components, key=lambda c: distance(token["bbox"], c))
        if nearest is not source:
            continue
        token["text"] = f"{token['text'].strip()} V"
        if "normalized_text" in token:
            token["normalized_text"] = token["text"]
        # just over the hybrid reader's 0.65 floor: accepted, but shown with reduced confidence
        token["confidence"] = min(token.get("confidence", 1.0), 0.66)
        token.setdefault("normalizations", []).append("source_unit_from_context")
        token["source_unit_inferred"] = True
        bare.remove(token)
    return texts


def mark_inferred(components, texts, warnings):
    """Give context-inferred source values the reader's native unit-inference marking."""
    by_id = {c.id: c for c in components}
    for item in texts:
        if not item.get("source_unit_inferred") or item.get("outcome") != "assigned":
            continue
        part = by_id.get(item.get("assigned_to"))
        if part is None or part.value.source != "ocr":
            continue
        part.value.unit_inferred = True
        part.value.confidence = min(part.value.confidence, 0.6)
        if ("unit_inferred", part.id) not in warnings:
            warnings.append(("unit_inferred", part.id))
    return warnings


def install():
    """Run the merge in front of the imported association step (idempotent)."""
    from . import associate as module

    original = module._associate
    if getattr(original, "merges_split_units", False):
        return

    def associate_with_merge(components, texts, weight=1.0):
        merge_split_units(texts)
        infer_source_units(components, texts)
        warnings = original(components, texts, weight=weight)
        return mark_inferred(components, texts, warnings)

    associate_with_merge.merges_split_units = True
    module._associate = associate_with_merge
