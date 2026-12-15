# SPDX-License-Identifier: AGPL-3.0-only
"""Spatial mechanics label grammar. Bare names never acquire a physical unit."""

from dataclasses import dataclass, asdict
import math
import re
import unicodedata

from ...core import OCR_DIGITS

# HUMAN: Bengali unit words need native-speaker review; never a reviewed-language claim.
BN_UNITS_PENDING_REVIEW = {
    "কিলোগ্রাম": "kg",
    "কেজি": "kg",
    "গ্রাম": "g",
    "সেন্টিমিটার": "cm",
    "মিলিমিটার": "mm",
    "মিটার": "m",
    "সেকেন্ড": "s",
    "নিউটন": "N",
    "ডিগ্রি": "deg",
}
NUM = r"[+-]?(?:\d+(?:\.\d*)?|\.\d+)(?:[eE][+-]?\d+)?"
UNIT = r"N\s*/\s*m|m\s*/\s*s\s*(?:\^\s*2|2)|m\s*/\s*s|kg\s*/\s*s|rad\s*/\s*s|1\s*/\s*s|kg|cm|mm|deg|°|[gmN]"
PATTERN = re.compile(
    r"(?<![\w.])(?:(?P<name>[A-Za-zμµθΘωαβφϕ][\w]*)\s*[:=]\s*)?(?P<number>"
    + NUM
    + r")\s*(?P<unit>"
    + UNIT
    + r")?(?![\w./])"
)


# Greek letters that name an angle in a figure (θ = 30°, α, β, φ).
ANGLE_NAMES = {"θ", "Θ", "α", "β", "φ", "ϕ", "theta", "alpha", "beta", "phi"}


def normalize(raw):
    text = unicodedata.normalize("NFC", raw or "").translate(OCR_DIGITS)
    text = text.replace("−", "-").replace("–", "-")
    text = text.replace("⁻¹", "^-1").replace("⁻²", "^-2").replace("²", "^2")
    text = text.replace("µ", "μ").replace("٫", ".")
    text = text.replace("ₛ", "s").replace("ₖ", "k").replace("ₓ", "x").replace("ᵧ", "y")
    for a, b in BN_UNITS_PENDING_REVIEW.items():
        text = text.replace(a, b)
    text = re.sub(r"(?<=\d),(?=\d)", ".", text)
    # Textbook unit forms with negative powers: "m s⁻¹", "ms-1", "m·s^-2", "N m⁻¹".
    # (Only directly after a number, so a word such as "seconds" is never touched.)
    text = re.sub(r"(?<=[\d\s])m\s*[·.\s]?\s*s\s*\^?\s*-\s*2(?![\d])", "m/s^2", text)
    text = re.sub(r"(?<=[\d\s])m\s*[·.\s]?\s*s\s*\^?\s*-\s*1(?![\d])", "m/s", text)
    text = re.sub(r"(?<=[\d\s])N\s*[·.\s]?\s*m\s*\^?\s*-\s*1(?![\d])", "N/m", text)
    # "θ35" / "θ 35°": an angle letter directly before its number (OCR drops "=").
    text = re.sub(r"(?<![\w])([θΘαβφϕ])\s*(?==?\s*\d)(?!\s*=)", r"\1=", text)
    return text


@dataclass
class Token:
    kind: str
    number: float | None
    unit: str
    name: str | None
    text: str
    bbox: list[float]
    confidence: float
    source: str = "ocr"
    conflict: bool = False

    def as_dict(self):
        return asdict(self)


def parse(raw, bbox=(0.0, 0.0, 1.0, 1.0), confidence=1.0, source="ocr"):
    text = normalize(raw).strip()
    result = []
    for match in PATTERN.finditer(text):
        n = float(match["number"])
        if not math.isfinite(n):
            continue
        name = match["name"]
        unit = re.sub(r"\s+", "", match["unit"] or "")
        kind = "unplaced"
        if unit in {"kg", "g"}:
            kind = "mass"
            n *= 0.001 if unit == "g" else 1
            unit = "kg"
        elif unit in {"m", "cm", "mm"}:
            kind = "length"
            n *= {"m": 1, "cm": 0.01, "mm": 0.001}[unit]
            unit = "m"
        elif unit in {"deg", "°"} or (not unit and name in ANGLE_NAMES):
            # θ/α/β/φ name an angle; printed in degrees when no unit survives OCR.
            kind = "angle"
            unit = "deg"
        elif unit == "m/s":
            kind = "speed"
        elif unit == "m/s^2" or unit == "m/s2":
            kind = "acceleration" if name and name.lower() not in {"g", "gravity"} else "gravity"
            unit = "m/s^2"
        elif unit == "N/m":
            kind = "spring_constant"
        elif unit == "N":
            kind = "force"
        elif unit in {"kg/s", "1/s"}:
            kind = "damping"
        elif name and (name.startswith(("μ", "mu")) or name.lower() == "e") and not unit:
            kind = (
                "friction_static"
                if name.endswith(("s", "_s")) or "static" in name.lower()
                else "friction_kinetic"
                if name.startswith(("μ", "mu"))
                else "restitution"
            )
            unit = "1"
        elif unit == "rad/s":
            kind = "angular_speed"
        result.append(
            Token(
                kind,
                n,
                unit or "1",
                name,
                raw,
                list(map(float, bbox)),
                min(1.0, max(0.0, float(confidence))),
                source,
            )
        )
    if not result and re.fullmatch(r"[A-Za-zμθΘ][\w]*", text):
        result.append(
            Token("name", None, "1", text, raw, list(map(float, bbox)), float(confidence), source)
        )
    return result


def read_tokens(readings):
    result = []
    for row in readings:
        if re.match(r"^\s*Fig(?:ure)?\.?\s*\d+\b", row.get("text", ""), re.I):
            continue
        choices = [
            r for r in [row, *row.get("alternatives", [])] if r.get("binding_eligible", True)
        ]
        if not choices:
            continue
        parsed = [
            parse(
                r.get("text", ""),
                r.get("bbox", row["bbox"]),
                r.get("confidence", row.get("confidence", 0)),
                r.get("source", "ocr"),
            )
            for r in choices
        ]
        selected = max(
            parsed,
            key=lambda ts: (
                sum(t.kind not in {"unplaced", "name"} for t in ts),
                max((t.confidence for t in ts), default=0),
            ),
        )
        # Confident incompatible readings remain unresolved; engine scores are
        # not calibrated votes that can silently settle contradictory numbers.
        for token in selected:
            token.conflict = any(
                other.kind not in {"unplaced", "name"}
                and token.kind not in {"unplaced", "name"}
                and other.confidence >= 0.65
                and token.confidence >= 0.65
                # A much less confident alternative ("00°" at 0.79 against "50°"
                # at 0.99) is a misreading, not an equally credible rival.
                and other.confidence >= token.confidence - 0.15
                and (
                    other.kind != token.kind
                    or other.unit != token.unit
                    or other.number != token.number
                )
                for candidates in parsed
                for other in candidates
            )
        result.extend(selected)
    return _join_angle_names(result)


def _join_angle_names(tokens):
    """'θ' and '35' read as two boxes on one line are the single label θ = 35°.

    The page reader often splits a Greek angle name from its value (it drops the
    '=' and '°'). A lone angle name directly left of a bare number on the same line
    names that number; anything else stays as read.
    """
    used = set()
    for name in tokens:
        if name.kind != "name" or (name.name or "") not in ANGLE_NAMES:
            continue
        nx0, ny0, nx1, ny1 = name.bbox
        height = max(1.0, ny1 - ny0)
        best = None
        for index, number in enumerate(tokens):
            if index in used or number.kind != "unplaced" or number.name or number.unit != "1":
                continue
            x0, y0, x1, y1 = number.bbox
            overlap = min(ny1, y1) - max(ny0, y0)
            if overlap < 0.5 * min(height, max(1.0, y1 - y0)):
                continue
            gap = x0 - nx1
            if x0 < nx0 or gap > 1.5 * max(height, y1 - y0):
                continue
            if best is None or gap < best[0]:
                best = (gap, index)
        if best is None:
            continue
        number = tokens[best[1]]
        used.add(best[1])
        number.kind, number.unit, number.name = "angle", "deg", name.name
        # The number keeps its own box: the printed label is matched back by box.
        number.text = f"{name.text} = {number.text}"
        number.confidence = min(number.confidence, name.confidence)
        name.kind = "joined"
    return [t for t in tokens if t.kind != "joined"]
