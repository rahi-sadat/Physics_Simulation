# SPDX-License-Identifier: AGPL-3.0-only
"""Refraction at a plane surface, read from the printed figure.

Works in both directions (air to glass, glass to air, total internal
reflection, normal incidence):

  1. the surface is the longest near-horizontal printed line;
  2. printed rays are vectorized segments that meet the surface at a common
     point O (a ray drawn straight through the surface is split at O);
  3. the direction of travel comes from the arrowheads printed on the rays;
  4. each medium's index comes from the label on its side of the surface:
     a printed number first, otherwise the standard value of a named medium
     (air, water, glass, ...), otherwise a value fitted to the printed rays.
"""
from __future__ import annotations

import math
import re
from difflib import get_close_matches

import cv2
import numpy as np

NAMED = {"air": 1.00, "vacuum": 1.00, "water": 1.33, "glass": 1.50, "crown glass": 1.52, "diamond": 2.42,
         "alcohol": 1.36, "kerosene": 1.44, "oil": 1.47, "benzene": 1.50,
         "বায়ু": 1.00, "পানি": 1.33, "জল": 1.33, "কাচ": 1.50, "হীরা": 2.42}


def _ink(image, readings):
    gray = cv2.cvtColor(image, cv2.COLOR_BGR2GRAY)
    paper = float(np.median(np.concatenate([gray[0], gray[-1], gray[:, 0], gray[:, -1]])))
    ink = (np.abs(gray.astype(np.int16) - paper) > 60).astype(np.uint8)
    h, w = ink.shape
    for r in readings:
        x0, y0, x1, y1 = r["bbox"]
        ink[max(0, int(y0) - 2):min(h, int(y1) + 3), max(0, int(x0) - 2):min(w, int(x1) + 3)] = 0
    return ink


def arrow_direction(ink, a, b, skip=()):
    """+1 if an arrowhead on segment a->b points towards b, -1 towards a, 0 if none.

    The ink width across the line is profiled along it. A filled arrowhead is a
    bump whose width jumps up abruptly at its base and tapers to the tip, so the
    position of the widest row inside the bump tells which way it points.
    Parts of the line near points in `skip` (e.g. the point of incidence, where
    other lines cross) are ignored.
    """
    a, b = np.asarray(a, float), np.asarray(b, float)
    length = np.linalg.norm(b - a)
    if length < 20:
        return 0
    d = (b - a) / length
    n = np.array([-d[1], d[0]])
    h, w = ink.shape
    widths = []
    for t in np.arange(0, length, 1.0):
        p = a + d * t
        if any(np.linalg.norm(p - np.asarray(q)) < 18 for q in skip):
            widths.append(np.nan)
            continue
        run = 0
        for sign in (1, -1):
            for s in range(0 if sign > 0 else 1, 16):
                x, y = int(round(p[0] + n[0] * s * sign)), int(round(p[1] + n[1] * s * sign))
                if 0 <= x < w and 0 <= y < h and ink[y, x]:
                    run += 1
                else:
                    break
        widths.append(run)
    widths = np.array(widths, float)
    base = np.nanmedian(widths)
    if not np.isfinite(base):
        return 0
    bump = np.where(widths > base + max(2, base * .8), 1, 0)
    votes = 0
    t = 0
    n_rows = len(widths)
    while t < n_rows:
        if not bump[t]:
            t += 1
            continue
        start = t
        while t < n_rows and bump[t]:
            t += 1
        end = t - 1
        # crossings with other lines sit at the ends of a ray (the surface, a face); skip them
        if end - start < 5 or start < 12 or end > n_rows - 13:
            continue
        seg = widths[start:end + 1]
        k = int(np.nanargmax(seg))
        if seg[k] < 2.2 * base:
            continue
        # a filled arrowhead jumps up at its base and tapers steadily to its tip
        before, after = seg[:k + 1][::-1], seg[k:]
        def taper(run):
            steps = np.diff(run)
            return len(steps) >= 4 and np.mean(steps <= .5) >= .75
        if taper(after) and not taper(before):
            votes += 1        # tip towards larger t
        elif taper(before) and not taper(after):
            votes -= 1
    return int(np.sign(votes))


def _side_indices(readings, y_surface):
    """Index of the medium above (-1) and below (+1) the surface, with provenance."""
    found = {}
    for r in readings:
        text = r["text"].strip()
        low = text.lower()
        cy = (r["bbox"][1] + r["bbox"][3]) / 2
        side = -1 if cy < y_surface else 1
        number = re.search(r"(?:^|[^a-z])(?:n|μ|µ)\s*_?\s*[12₁₂]?\s*[=:]\s*(\d+(?:\.\d+)?)", low)
        if number:
            found.setdefault(side, []).append((0, float(number[1]), f'printed "{text}"'))
            continue
        for name, value in NAMED.items():
            if re.search(rf"(?<![a-z]){re.escape(name)}(?![a-z])", low):
                found.setdefault(side, []).append((1, value, f'standard index of "{name}" (not printed)'))
                break
        else:
            # Short medium labels can contain a spelling/OCR insertion (e.g.
            # "Watter"). Prefer a close named medium to fitting an arbitrary
            # index from rays in a schematic drawing that is not to scale.
            words = re.findall(r"\b[a-z]{4,}\b", low)
            names = [name for name in NAMED if name.isascii() and " " not in name]
            for word in words:
                matches = get_close_matches(word, names, n=1, cutoff=.87)
                if matches:
                    name = matches[0]
                    found.setdefault(side, []).append((1, NAMED[name],
                        f'standard index of "{name}" (label "{text}"; not printed)'))
                    break
    return {side: min(values)[1:] for side, values in found.items()}


def _printed_incidence(readings):
    """Angle of incidence printed in the figure, e.g. "i = 45°", "∠i = 30", "θ1 = 41.8°"."""
    for r in readings:
        text = r["text"].replace(" ", "").lower()
        m = re.search(r"(?:^|[^a-z])(?:∠)?(?:i|θ1|θ₁|θi)[=:](\d+(?:\.\d+)?)", text)
        if m:
            return float(m[1])
    return None


def fit_interface(image, readings, segments):
    h, w = image.shape[:2]
    diag = math.hypot(w, h)
    horizontal = [s for s in segments if not s["dashed"] and abs(s["b"]["y"] - s["a"]["y"]) <= abs(s["b"]["x"] - s["a"]["x"]) * .05]
    if not horizontal:
        return None
    surface = max(horizontal, key=lambda s: abs(s["b"]["x"] - s["a"]["x"]))
    if abs(surface["b"]["x"] - surface["a"]["x"]) < w * .35:
        return None
    y_s = (surface["a"]["y"] + surface["b"]["y"]) / 2
    tol = max(6.0, diag * .012)
    # ray halves meeting the surface
    halves = []
    for s in segments:
        if s is surface or s["dashed"]:
            continue
        a = np.array([s["a"]["x"], s["a"]["y"]])
        b = np.array([s["b"]["x"], s["b"]["y"]])
        if np.linalg.norm(b - a) < diag * .04 or abs(b[1] - a[1]) < 1e-6:
            continue
        if abs(b[1] - a[1]) <= abs(b[0] - a[0]) * .05:
            continue  # parallel to the surface (another surface, or a grazing ray handled below)
        t = (y_s - a[1]) / (b[1] - a[1])
        hit = a + (b - a) * t
        for far, near_t in ((a, 0.0), (b, 1.0)):
            # the part of the segment on far's side of the surface
            span = abs(t - near_t)
            if (t < -tol / np.linalg.norm(b - a)) or (t > 1 + tol / np.linalg.norm(b - a)):
                continue  # does not reach the surface
            if span * np.linalg.norm(b - a) < diag * .04:
                continue
            halves.append({"far": far, "O": hit, "side": -1 if far[1] < y_s else 1, "seg": (a, b), "len": span * np.linalg.norm(b - a)})
    if len(halves) < 1:
        return None
    # point of incidence: where most halves meet
    xs = np.array([hf["O"][0] for hf in halves])
    best_x = max(xs, key=lambda x: np.sum(np.abs(xs - x) < tol))
    halves = [hf for hf in halves if abs(hf["O"][0] - best_x) < tol]
    crossing = np.array([float(np.median([hf["O"][0] for hf in halves])), y_s])
    ink = _ink(image, readings)
    for hf in halves:
        a, b = hf["seg"]
        direction = arrow_direction(ink, a, b, skip=[crossing])
        towards_far = 1 if np.allclose(hf["far"], b) else -1
        # +1: light travels towards O on this half (incident); -1: away from O (outgoing)
        hf["arrow"] = -direction * towards_far if direction else 0
        v = hf["far"] - crossing
        hf["angle"] = math.degrees(math.atan2(abs(v[0]), abs(v[1])))  # from the normal
    # a grazing refracted ray lies along the surface (critical angle): look for an arrowed line from O
    grazing = any(abs(s["a"]["y"] - y_s) < tol and abs(s["b"]["y"] - y_s) < tol and s is not surface
                  and min(abs(s["a"]["x"] - crossing[0]), abs(s["b"]["x"] - crossing[0])) < tol * 2 for s in segments)
    indices = _side_indices(readings, y_s)
    incoming = [hf for hf in halves if hf["arrow"] > 0]
    if incoming:
        inc = max(incoming, key=lambda hf: hf["len"])
        how = "arrowhead on the printed ray"
    else:
        # no readable arrowhead: by textbook convention medium 1 is the incident side
        label_side = next((side for side, (n, why) in indices.items() if "₁" in why or "_1" in why or "n1" in why.replace(" ", "")), None)
        cands = [hf for hf in halves if hf["side"] == label_side] or halves
        inc = max(cands, key=lambda hf: hf["len"])
        how = "no arrowhead found; medium labelled n1 taken as the incident side" if label_side else "no arrowhead found; longest ray taken as incident"
    side_in, side_out = inc["side"], -inc["side"]
    n_in, why_in = indices.get(side_in, (None, None))
    n_out, why_out = indices.get(side_out, (None, None))
    refracted = [hf for hf in halves if hf["side"] == side_out]
    if (n_in is None or n_out is None) and refracted:
        r = max(refracted, key=lambda hf: hf["len"])["angle"]
        i = inc["angle"]
        if math.sin(math.radians(r)) > 1e-3 and math.sin(math.radians(i)) > 1e-3:
            ratio = math.sin(math.radians(i)) / math.sin(math.radians(r))  # n_out / n_in
            if n_in is None and n_out is not None:
                n_in, why_in = round(n_out / ratio, 3), "fitted to the printed rays (Snell's law)"
            elif n_out is None and n_in is not None:
                n_out, why_out = round(n_in * ratio, 3), "fitted to the printed rays (Snell's law)"
    # keep the printed ray's own direction: aim along the incident segment through its own crossing
    d = (inc["O"] - inc["far"]) / max(1e-9, np.linalg.norm(inc["O"] - inc["far"]))
    hit = inc["O"]
    length = np.linalg.norm(inc["O"] - inc["far"])
    origin = hit - d * length
    # a printed angle label ("i = 45°") is the figure's stated value; the drawing may be schematic
    printed_i = _printed_incidence(readings)
    angle_note = None
    if printed_i is not None and abs(printed_i - inc["angle"]) > .5 and printed_i < 89.5:
        sx = 1 if inc["far"][0] >= hit[0] else -1
        rad = math.radians(printed_i)
        origin = hit + np.array([sx * math.sin(rad), side_in * math.cos(rad)]) * length
        angle_note = 'printed "i = %g deg" (drawn at %.1f deg)' % (printed_i, inc["angle"])
    element = {"id": "interface", "kind": "interface", "slope": 0,
               "rayOrigin": {"x": float(origin[0]), "y": float(origin[1])},
               "rayTarget": {"x": float(hit[0]), "y": float(y_s)},
               "provenance": {"element": "longest horizontal printed line (ray vectorizer)",
                              "incident_ray": how, **({"n1": why_in} if why_in else {}), **({"n2": why_out} if why_out else {})}}
    if n_in:
        element["n1"] = n_in
    if n_out:
        element["n2"] = n_out
    if angle_note:
        element["provenance"]["incidence_angle"] = angle_note
    if grazing:
        element["provenance"]["refracted_ray"] = "printed along the surface (grazing, critical angle)"
    element["index_sides"] = {"incident": side_in}
    return element
