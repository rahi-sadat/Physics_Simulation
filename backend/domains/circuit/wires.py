"""Skeleton extraction, bounded repairs and direction-aware terminal attachment."""

import math
import re

import cv2
import numpy as np
from skimage.morphology import skeletonize

from .netlist import Node, Point, Segment, WireGraph
from .wire_geometry import (
    binary_image,
    stroke_width,
    refine_terminals,
    erase_label_preserving_wires,
    terminal_hit,
)
from .wire_repair import prune_spurs, prune_arrowheads, collapse_wire_dots, separate_crossings, repair_gaps


# Point and current names printed beside wires ("A", "B", "I1", "I_2"). They carry
# no value, so parse_value rejects them, yet their strokes must leave the wire mask
# or gap repair joins them to the wire. A lone one-stroke glyph ("I", "l", "|") is
# also how OCR reads a bare wire stub, so it is left to repair_gaps' glyph guard.
_NAME = re.compile(r"[A-Z][a-z]?_?[0-9]{0,2}")
_ONE_STROKE = {"I", "L", "T"}


def name_label(text, bbox=None, components=()):
    """A printed point/current name beside the circuit (never a read of a symbol)."""
    if bbox is not None:
        cx, cy = (bbox[0] + bbox[2]) / 2, (bbox[1] + bbox[3]) / 2
        if any(c.bbox[0] <= cx <= c.bbox[2] and c.bbox[1] <= cy <= c.bbox[3] for c in components):
            return False  # "W", "VW": OCR of a zigzag or a meter face
    token = re.sub(r"[\s.,:;'`]", "", str(text or "")).translate(
        str.maketrans("₀₁₂₃₄₅₆₇₈₉", "0123456789")
    )
    return bool(_NAME.fullmatch(token)) and token not in _ONE_STROKE


def wire_groups(adj):
    membership = {}
    groups = []
    for p in sorted(adj):
        if p in membership:
            continue
        group = []
        stack = [p]
        index = len(groups)
        while stack:
            q = stack.pop()
            if q in membership:
                continue
            membership[q] = index
            group.append(q)
            stack.extend(adj[q])
        groups.append(group)
    return membership, groups


def parallel_junctions(components, separated, membership, candidates, width, short_side):
    """Resolve an undotted rail only with evidence of adjacent parallel branches.

    A middle branch running between two rails can visually cross both rails.
    Its siblings then form an isolated loop, or touch the circuit at one end.
    Require two outer branches with identical nets and a middle branch joining
    the corresponding crossing sites. An ordinary wire crossover stays split.
    """
    if not separated:
        return []
    branches = []
    for part in components:
        if part.type not in {"resistor", "rheostat", "lamp"}:
            continue
        a, b = part.terminals
        tolerance = min(50, max(12, min(40, short_side * 0.04), math.dist(a.xy, b.xy) * 0.6))
        hits = [
            terminal_hit(t, other, candidates, tolerance, width) for t, other in ((a, b), (b, a))
        ]
        if all(hits):
            ends = [np.array(hit[0], dtype=float) for hit in hits]
            nets = tuple(membership[hit[0]] for hit in hits)
            if nets[0] != nets[1]:
                branches.append((nets, ends))
    result = set()
    for nets, ends in branches:
        delta = ends[1] - ends[0]
        length = max(1.0, np.linalg.norm(delta))
        axis = delta / length
        normal = np.array([-axis[1], axis[0]])
        sides = []
        for i in (0, 1):
            options = [(nets[i], None)]
            for split in separated:
                a, b, _ = split
                if a not in membership or b not in membership or a == b:
                    continue  # the site no longer exists in the final skeleton
                groups = (membership[a], membership[b])
                if nets[i] not in groups or groups[0] == groups[1]:
                    continue
                offset = (np.array(a) + b) / 2 - ends[i]
                if abs(offset @ normal) > max(5, width * 3) or (offset @ axis) * (2 * i - 1) < -3:
                    continue
                options.append((groups[1 - groups.index(nets[i])], split))
            sides.append(options)
        for left, first in sides[0]:
            for right, second in sides[1]:
                if not (first or second) or left == right:
                    continue
                offsets = [
                    ((a + b) / 2 - ends[0]) @ normal
                    for nodes, (a, b) in branches
                    if set(nodes) == {left, right}
                ]
                if offsets and min(offsets) < -width * 2 and max(offsets) > width * 2:
                    result.update(site for site in (first, second) if site is not None)
    return sorted(result)


def prepare_trace(
    image,
    components,
    texts=(),
    annotations=(),
    handwritten=False,
    alternative=False,
    repair=True,
    check=lambda: None,
):
    check()
    binary = binary_image(image, alternative)
    h, w = binary.shape
    width = stroke_width(binary)
    from .annotations import dashed_mask, preserve_terminal_leads

    annotation_mask = dashed_mask(binary)
    preserve_terminal_leads(binary, annotation_mask, components, width)
    binary[annotation_mask > 0] = 0
    if handwritten:
        binary = (cv2.GaussianBlur(binary, (3, 3), 0.5) > 80).astype(np.uint8) * 255
    # An OCR box sometimes swallows the symbol it labels ("24 V" boxed together with
    # the battery's plates). Erasing it would delete the symbol, so a component that
    # an erased box mostly covers gets its own ink back; refine_terminals masks the
    # body precisely afterwards. A label merely touching a body's edge stays erased.
    bodies = []
    for c in components:
        x, y, right, bottom = (int(round(v)) for v in c.bbox)
        x, y = max(0, x), max(0, y)
        right, bottom = min(w, right + 1), min(h, bottom + 1)
        if right > x and bottom > y:
            saved = binary[y:bottom, x:right].copy()
            # A padded text box can clip only the first bend of a zigzag.
            # Keep connected strokes spanning the body; a nearby separate
            # glyph in the same detector box can still be erased normally.
            count, labels, stats, _ = cv2.connectedComponentsWithStats(saved)
            spanning = (
                np.flatnonzero(
                    (stats[1:, cv2.CC_STAT_WIDTH] >= 0.70 * (right - x))
                    | (stats[1:, cv2.CC_STAT_HEIGHT] >= 0.70 * (bottom - y))
                )
                + 1
            )
            body_ink = np.where(np.isin(labels, spanning), saved, 0) if count > 1 else saved
            bodies.append([x, y, right, bottom, saved, False, body_ink])

    def swallowed(box):
        for body in bodies:
            x, y, right, bottom = body[:4]
            ix = max(0, min(right, box[2]) - max(x, box[0]))
            iy = max(0, min(bottom, box[3]) - max(y, box[1]))
            if ix * iy >= 0.5 * (right - x) * (bottom - y):
                body[5] = True

    # Keep the actual winding wire under a padded OCR box. A serif or digit
    # confined to the box cannot extend across the surrounding circuit.
    _, ink_ids, ink_stats, _ = cv2.connectedComponentsWithStats(binary)
    original = binary.copy()
    for item in [*texts, *annotations]:
        check()
        if item.get("type") in {"junction", "arrow"}:
            continue
        if "text" in item:
            if item.get("wire_overlap") and item.get("outcome") != "assigned":
                continue
            from .values import parse_value

            parsed = parse_value(item["text"])
            if (
                parsed is None or (parsed["number"] is None and not parsed["label"])
            ) and not name_label(item["text"], item.get("bbox"), components):
                continue
        erase_label_preserving_wires(binary, item["bbox"], width)
        if "text" in item:
            x, y, r, b = [int(v) for v in item["bbox"]]
            x, r = max(0, x), min(w, r + 1)
            y, b = max(0, y), min(h, b + 1)
            if x < r and y < b:
                ids = ink_ids[y:b, x:r]
                keep = []
                for k in np.unique(ids):
                    if not k:
                        continue
                    ix, iy, iw, ih, _ = ink_stats[k]
                    extent = np.array([x - ix, ix + iw - r, y - iy, iy + ih - b])
                    if np.count_nonzero(extent > max(5, 3 * width)) >= 2:
                        keep.append(k)
                np.copyto(binary[y:b, x:r], original[y:b, x:r], where=np.isin(ids, keep))
        swallowed(item["bbox"])
    for x, y, right, bottom, saved, restore, body_ink in bodies:
        region = binary[y:bottom, x:right]
        np.maximum(region, saved if restore else body_ink, out=region)
    for polygon in refine_terminals(binary, components):
        cv2.fillConvexPoly(binary, polygon, 0)
    sk = skeletonize(binary > 0)
    ys, xs = np.nonzero(sk)
    pixels = {(int(x), int(y)) for x, y in zip(xs, ys)}
    adj = {p: set() for p in pixels}
    for x, y in pixels:
        for dx, dy in [
            (1, 0),
            (-1, 0),
            (0, 1),
            (0, -1),
            (1, 1),
            (-1, 1),
            (1, -1),
            (-1, -1),
        ]:
            q = x + dx, y + dy
            if q in pixels:
                if dx and dy and ((x + dx, y) in pixels or (x, y + dy) in pixels):
                    continue
                adj[(x, y)].add(q)
    prune_arrowheads(adj, width, components, min(w,h))
    prune_spurs(adj, width, components)
    separated = []
    warnings = separate_crossings(adj, binary, annotations, width, separated)
    moved = collapse_wire_dots(adj, binary, width)
    # Crossing sites were recorded before the dot collapse. Follow any pixel that
    # moved into a dot center so later steps never look up a deleted point.
    separated[:] = [(moved.get(a, a), moved.get(b, b), ref) for a, b, ref in separated]
    repairs, ghosts = repair_gaps(
        adj, components, annotation_mask, width, handwritten, repair, check
    )
    warnings += repairs
    membership, groups = wire_groups(adj)
    candidates = np.array(sorted(adj), dtype=float).reshape(-1, 2)
    joined = parallel_junctions(components, separated, membership, candidates, width, min(w, h))
    if joined:
        for a, b, ref in joined:
            adj[a].add(b)
            adj[b].add(a)
            warnings.remove(("ambiguous_crossing", ref))
            warnings.append(("inferred_junction", ref))
        membership, groups = wire_groups(adj)
    return {
        "adj": adj,
        "membership": membership,
        "groups": groups,
        "warnings": warnings,
        "candidates": candidates,
        "shape": (h, w),
        "stroke_width": width,
        "ghosts": ghosts,
        "terminals": {t.id: t.xy for c in components for t in c.terminals},
    }


def trace(
    image,
    components,
    texts=(),
    annotations=(),
    snap_scale=1.0,
    handwritten=False,
    prepared=None,
    diagnostics=None,
    check=lambda: None,
):
    cache = (
        prepared
        if prepared is not None
        else prepare_trace(image, components, texts, annotations, handwritten, check=check)
    )
    adj = cache["adj"]
    membership = cache["membership"]
    groups = cache["groups"]
    warnings = list(cache["warnings"])
    candidates = cache["candidates"]
    h, w = cache["shape"]
    nodes = []
    points = []
    segments = []
    anchors = {}
    used_groups = set()
    snapped = floating = off_axis = 0
    tolerance = min(40, max(12, min(w, h) * 0.04)) * snap_scale
    width = cache.get("stroke_width", 1.0)
    for c in components:
        check()
        for t in c.terminals:
            t.xy = cache.get("terminals", {}).get(t.id, t.xy)
        hits = []
        lead_tolerance = min(50, max(tolerance, math.dist(*[t.xy for t in c.terminals]) * 0.6))
        for index, t in enumerate(c.terminals):
            hits.append(terminal_hit(t, c.terminals[1 - index], candidates, lead_tolerance, width))
        # A same-group hit needs an actual outside-body path, not the same pixel.
        if all(hits) and membership[hits[0][0]] == membership[hits[1][0]]:
            if math.dist(hits[0][0], hits[1][0]) < max(3, width * 2):
                hits[1] = None
                warnings.append(("terminal_same_group", c.id))
            elif c.bbox[2] > c.bbox[0] and c.bbox[3] > c.bbox[1]:
                warnings.append(("possible_bypass", c.id))
        for t, hit in zip(c.terminals, hits):
            if hit is not None:
                p, offset = hit
                g = membership[p]
                used_groups.add(g)
                anchors[t.id] = p
                t.node = "n" + str(g + 1)
                snapped += 1
                if offset > max(2, width):
                    off_axis += 1
                    warnings.append(("off_axis_snap", c.id))
            else:
                floating += 1
                t.node = "isolated." + t.id
                c.confidence = min(c.confidence, 0.35)
                warnings.append(("uncertain_topology", c.id))
                nodes.append(Node(id=t.node))
                points.append(Point(id=t.id, xy=t.xy, node=t.node, kind="terminal"))
    for gi in sorted(used_groups):
        check()
        group = groups[gi]
        node = "n" + str(gi + 1)
        nodes.append(Node(id=node))
        critical = {p for p in group if len(adj[p]) != 2}
        critical.update(p for p in anchors.values() if membership[p] == gi)
        if not critical:
            critical.add(min(group))
        pointids = {p: f"p{len(points) + i + 1}" for i, p in enumerate(sorted(critical))}
        for p, id_ in pointids.items():
            points.append(
                Point(
                    id=id_,
                    xy=p,
                    node=node,
                    kind="junction" if len(adj[p]) >= 3 else "bend",
                )
            )
        traversed = set()
        for start in sorted(critical):
            check()
            for q in sorted(adj[start]):
                edge = frozenset([start, q])
                if edge in traversed:
                    continue
                path = [start, q]
                traversed.add(edge)
                prev = start
                current = q
                while current not in critical:
                    nxt = next(iter(adj[current] - {prev}))
                    traversed.add(frozenset([current, nxt]))
                    path.append(nxt)
                    prev, current = current, nxt
                approx = (
                    cv2.approxPolyDP(
                        np.array(path, dtype=np.float32).reshape(-1, 1, 2),
                        1.8 if handwritten else 1.2,
                        False,
                    )
                    .reshape(-1, 2)
                    .tolist()
                )
                if len(approx) < 2:
                    approx = [list(path[0]), list(path[-1])]
                segments.append(
                    Segment(
                        id=f"w{len(segments) + 1}",
                        from_=pointids[start],
                        to=pointids[current],
                        node=node,
                        polyline=approx,
                        confidence=0.6 if handwritten else 0.8,
                    )
                )
        for c in components:
            check()
            for t in c.terminals:
                p = anchors.get(t.id)
                if p is not None and membership[p] == gi:
                    points.append(Point(id=t.id, xy=t.xy, node=node, kind="terminal"))
                    axis = np.array(c.terminals[1].xy) - c.terminals[0].xy
                    delta = np.array(p) - t.xy
                    offset = abs(delta[0] * axis[1] - delta[1] * axis[0]) / max(
                        1, np.linalg.norm(axis)
                    )
                    segments.append(
                        Segment(
                            id=f"w{len(segments) + 1}",
                            from_=t.id,
                            to=pointids[p],
                            node=node,
                            polyline=[t.xy, p],
                            confidence=0.45
                            if offset > max(2, width)
                            else 0.6
                            if handwritten
                            else 0.85,
                        )
                    )
    if diagnostics is not None:
        diagnostics.update(
            terminals_snapped=snapped,
            terminals_floating=floating,
            off_axis_snaps=off_axis,
            gaps_bridged=sum(code == "gap_bridged" for code, _ in warnings),
            stroke_width=width,
            ghosts=cache.get("ghosts", []),
        )
    return nodes, WireGraph(points=points, segments=segments), warnings
