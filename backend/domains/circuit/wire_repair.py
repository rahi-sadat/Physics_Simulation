"""Bounded skeleton repairs with explicit uncertainty and missing-part evidence."""

import math

import cv2
import numpy as np


def tangent(adj, point, steps=6):
    previous = point
    current = next(iter(adj[point]))
    for _ in range(steps):
        following = adj[current] - {previous}
        if len(following) != 1:
            break
        previous, current = current, next(iter(following))
    delta = np.array(point, float) - current
    return delta / max(1e-9, np.linalg.norm(delta))


def prune_arrowheads(adj, width, components, side):
    """Remove paired dead-end fins only where a continuous shaft passes their tip."""
    limit = max(9, min(42, side * 0.085), 5 * width)
    terminals = [t.xy for c in components for t in c.terminals]
    fins = []
    for tip, neighbors in adj.items():
        if len(neighbors) != 1 or any(math.dist(tip, t) <= max(3, 2 * width) for t in terminals):
            continue
        path = [tip]
        prev, node = tip, next(iter(neighbors))
        while len(adj[node]) == 2 and len(path) <= limit:
            path.append(node)
            prev, node = node, next(iter(adj[node] - {prev}))
        if len(adj[node]) >= 3 and 3 <= len(path) <= limit:
            fins.append((node, path))
    remove = set()
    for i, (p, first) in enumerate(fins):
        for q, second in fins[i + 1 :]:
            if math.dist(p, q) > max(6, 4 * width, 0.65 * min(len(first), len(second))) or min(
                len(first), len(second)
            ) < 0.4 * max(len(first), len(second)):
                continue
            v, w = np.subtract(first[0], p), np.subtract(second[0], q)
            bisector = v / np.linalg.norm(v) + w / np.linalg.norm(w)
            mag = np.linalg.norm(bisector)
            if not 0.85 < mag < 1.97:
                continue
            axis = bisector / mag
            # Both directions along the shaft must continue beyond the fins.
            center = (np.array(p) + q) / 2
            reach = max(6, min(np.linalg.norm(v), np.linalg.norm(w)) * 1.3)
            radius = (
                max(np.linalg.norm(np.array(tip) - center) for tip in (first[0], second[0])) + 2
            )
            if any(np.linalg.norm(np.array(t) - center) <= radius + 2 for t in terminals):
                continue
            cx, cy = center
            group = {
                (x, y)
                for x in range(math.floor(cx - radius), math.ceil(cx + radius) + 1)
                for y in range(math.floor(cy - radius), math.ceil(cy + radius) + 1)
                if (x, y) in adj and (x - cx) ** 2 + (y - cy) ** 2 <= radius**2
            }
            ports = {q for p0 in group for q in adj[p0] if q not in group}
            if len(ports) == 2:
                a, b = ports
                ua, ub = a - center, b - center
                alignment = np.dot(ua, ub) / max(1, np.linalg.norm(ua) * np.linalg.norm(ub))
                if alignment < -0.90 and abs(axis @ ua) / np.linalg.norm(ua) > 0.78:
                    # A diagonal head can leave a small cycle where its fins
                    # meet the shaft. Replace that entire local trace.
                    remove.update(group)
                    adj[a].add(b)
                    adj[b].add(a)
                    continue
            band = max(1.7, width)
            shaft = True
            for sign in (-1, 1):
                for distance in np.linspace(0.42 * reach, reach, 4):
                    x, y = np.rint(center + sign * distance * axis).astype(int)
                    if not any(
                        (x + dx, y + dy) in adj
                        for dx in range(-math.ceil(band), math.ceil(band) + 1)
                        for dy in range(-math.ceil(band), math.ceil(band) + 1)
                    ):
                        shaft = False
                        break
            if shaft:
                remove.update(first)
                remove.update(second)
    for p in remove:
        for q in adj[p] - remove:
            adj[q].discard(p)
    for p in remove:
        del adj[p]


def collapse_wire_dots(adj, binary, width):
    """Contract the skeleton inside a filled circular junction to its ink center.

    Returns {removed pixel: center} so callers holding skeleton points can follow them.
    """
    moved = {}
    radii = cv2.distanceTransform(binary, cv2.DIST_L2, 5)
    peaks = (radii >= max(2.7, 1.38 * width)) & (
        radii == cv2.dilate(radii, np.ones((5, 5), np.uint8))
    )
    _, _, stats, centers = cv2.connectedComponentsWithStats(peaks.astype(np.uint8))
    for info, (cx, cy) in zip(stats[1:], centers[1:]):
        x, y = round(cx), round(cy)
        rad = float(radii[y, x])
        if rad < 2.7 or max(info[2:4]) > rad or rad > 0.075 * min(binary.shape):
            continue
        extent = math.ceil(rad + 1)
        group = {
            (u, v)
            for u in range(x - extent, x + extent + 1)
            for v in range(y - extent, y + extent + 1)
            if (u, v) in adj and math.hypot(u - x, v - y) <= rad + 0.8
        }
        ports = {q for p in group for q in adj[p] if q not in group}
        if not 2 <= len(ports) <= 5:
            continue
        for p in group:
            for q in adj[p] - group:
                adj[q].discard(p)
        for p in group:
            del adj[p]
            moved[p] = (x, y)
        adj[x, y] = ports
        moved.pop((x, y), None)
        for q in ports:
            adj[q].add((x, y))
    return moved


def prune_spurs(adj, width, components):
    protected = [t.xy for c in components for t in c.terminals]
    for p in list(adj):
        if p not in adj or len(adj[p]) != 1:
            continue
        if any(math.dist(p, xy) < max(5, width * 3) for xy in protected):
            continue
        path = [p]
        prev = p
        current = next(iter(adj[p]))
        while len(adj[current]) == 2 and len(path) <= max(3, width * 3):
            path.append(current)
            prev, current = current, next(iter(adj[current] - {prev}))
        if len(adj[current]) >= 3 and len(path) <= max(3, width * 3):
            for q in path:
                for neighbor in adj[q]:
                    adj[neighbor].discard(q)
                del adj[q]


def separate_crossings(adj, binary, annotations, width, separated=None):
    warnings = []
    distance = cv2.distanceTransform(binary, cv2.DIST_L2, 5)
    branches = {p for p in adj if len(adj[p]) >= 3}
    while branches:
        start = min(branches)
        cluster = {start}
        stack = [start]
        branches.remove(start)
        while stack:
            p = stack.pop()
            near = [q for q in branches if math.dist(q, p) <= max(2, width * 2)]
            for q in near:
                branches.remove(q)
                cluster.add(q)
                stack.append(q)
        # Include short degree-two links between adjacent three-way centers.
        region = {p for p in adj if any(math.dist(p, q) <= max(1, width) for q in cluster)}
        ports = {q for p in region for q in adj[p] if q not in region}
        if len(ports) != 4:
            continue  # A T-junction is connected.
        center = np.mean(list(cluster), axis=0)
        x, y = center
        dotted = any(
            a.get("type") == "junction"
            and a["bbox"][0] - 3 <= x <= a["bbox"][2] + 3
            and a["bbox"][1] - 3 <= y <= a["bbox"][3] + 3
            for a in annotations
        )
        peak = max(distance[p[1], p[0]] for p in region)
        if dotted or peak > max(width * 1.35, width / 2 + 1.8):
            continue
        directions = {}
        for port in ports:
            previous, current = region, port
            for _ in range(max(6, round(4 * width))):
                following = adj[current] - previous
                if len(following) != 1:
                    break
                previous, current = {current}, next(iter(following))
            directions[port] = np.array(current) - center
        left = set(ports)
        pairs = []
        stable = True
        while left:
            a = min(left)
            left.remove(a)
            va = directions[a]
            b = min(
                left,
                key=lambda q: np.dot(va, directions[q]) / max(1e-9, np.linalg.norm(directions[q])),
            )
            vb = directions[b]
            left.remove(b)
            if np.dot(va, vb) / max(1e-9, np.linalg.norm(va) * np.linalg.norm(vb)) > -0.85:
                stable = False
                break
            pairs.append((a, b))
        if not stable:
            continue
        for p in region:
            for q in adj[p]:
                if q not in region:
                    adj[q].discard(p)
        for p in region:
            del adj[p]
        for a, b in pairs:
            adj[a].add(b)
            adj[b].add(a)
        ref = f"xy:{round(x)},{round(y)}"
        if separated is not None:
            separated.append((pairs[0][0], pairs[1][0], ref))
        warnings.append(("ambiguous_crossing", ref))
    return warnings


def glyph_pieces(adj, find, components, limit, width):
    """Skeleton pixels of separate pieces too small to be a wire: printed letters.

    A label's letters ("A", "I", "I1") end in strokes that point anywhere, often at
    the wire beside them; a first-hit ray from such an end, or into such a piece,
    would make the label part of the circuit. A piece is a letter when its whole
    extent is within a few repair lengths, it starts at no component terminal (a
    short terminal lead stays repairable) and it bends or branches: one straight
    stroke is how a broken wire's fragment looks, so it keeps its repairs.
    """
    pieces = {}
    for p in adj:
        pieces.setdefault(find(p), []).append(p)
    terminals = [t.xy for c in components for t in c.terminals]
    reach = max(2 * limit, 10 * width)
    lead = max(5, 3 * width)
    glyphs = set()
    for points in pieces.values():
        xs, ys = [x for x, _ in points], [y for _, y in points]
        if max(max(xs) - min(xs), max(ys) - min(ys)) > reach:
            continue
        if any(
            min(xs) - lead <= tx <= max(xs) + lead
            and min(ys) - lead <= ty <= max(ys) + lead
            and any(math.dist(p, (tx, ty)) <= lead for p in points)
            for tx, ty in terminals
        ):
            continue
        ends = [p for p in points if len(adj[p]) == 1]
        if len(ends) == 2 and all(len(adj[p]) <= 2 for p in points):
            a, b = np.array(ends[0], float), np.array(ends[1], float)
            chord = max(1e-9, float(np.linalg.norm(b - a)))
            dx, dy = b - a
            bend = max(abs(dx * (p[1] - a[1]) - dy * (p[0] - a[0])) / chord for p in points)
            if bend <= max(1.5, width):
                continue
        glyphs.update(points)
    return glyphs


def repair_gaps(
    adj, components, blocked, width, handwritten=False, repair=True, check=lambda: None
):
    warnings = []
    ghosts = []
    sizes = [
        math.dist(c.terminals[0].xy, c.terminals[1].xy)
        for c in components
        if c.bbox[2] > c.bbox[0] and c.bbox[3] > c.bbox[1]
    ]
    symbol = float(np.median(sizes)) if sizes else 0.0
    limit = (
        min(28, max(12, symbol * 0.45 + width * 2))
        if repair and symbol
        else (12 if handwritten else 6)
    )
    ends = sorted(p for p in adj if len(adj[p]) == 1)
    boxes = [c.bbox for c in components if c.bbox[2] > c.bbox[0] and c.bbox[3] > c.bbox[1]]
    parent = {p: p for p in adj}

    def find(p):
        while parent[p] != p:
            parent[p] = parent[parent[p]]
            p = parent[p]
        return p

    def join(p, q):
        parent[find(p)] = find(q)

    for p, neighbors in adj.items():
        for q in neighbors:
            join(p, q)
    glyphs = glyph_pieces(adj, find, components, limit, width)
    for index, p in enumerate(ends):
        check()
        if len(adj[p]) != 1:
            continue
        direction = tangent(adj, p)
        for q in sorted(ends[index + 1 :], key=lambda q: math.dist(p, q)):
            if len(adj[q]) != 1:
                continue
            if find(p) == find(q):
                continue
            d = math.dist(p, q)
            if d <= 1 or d > max(limit, symbol * 2):
                continue
            delta = (np.array(q) - p) / d
            other = tangent(adj, q)
            if np.dot(direction, delta) < 0.96 or np.dot(other, -delta) < 0.96:
                continue
            samples = [
                np.array(p) + (np.array(q) - p) * f for f in np.linspace(0.05, 0.95, max(3, int(d)))
            ]
            if any(
                any(
                    x + 1 < r[0] < right - 1 and y + 1 < r[1] < bottom - 1
                    for x, y, right, bottom in boxes
                )
                for r in samples
            ):
                continue
            if any(blocked[round(r[1]), round(r[0])] for r in samples):
                continue
            # Never bridge through a different stroke/crossing on the way.
            occupied = set(adj) - {p, q} - adj[p] - adj[q]
            if any((round(r[0]), round(r[1])) in occupied for r in samples[2:-2]):
                continue
            if d > limit:
                ghosts.append(
                    {
                        "bbox": [
                            min(p[0], q[0]) - 6,
                            min(p[1], q[1]) - 6,
                            max(p[0], q[0]) + 6,
                            max(p[1], q[1]) + 6,
                        ],
                        "from": list(p),
                        "to": list(q),
                        "reason": "missing_part",
                    }
                )
                continue
            adj[p].add(q)
            adj[q].add(p)
            join(p, q)
            warnings.append(("gap_bridged", None))
            break
        if not repair or len(adj[p]) != 1 or p in glyphs:
            continue
        # A bounded first-hit ray can repair a missing T contact. It stops at
        # the first stroke; it cannot jump over a crossing to another endpoint.
        for distance in range(2, round(limit) + 1):
            location = np.array(p) + direction * distance
            x, y = map(round, location)
            if not (0 <= x < blocked.shape[1] and 0 <= y < blocked.shape[0]):
                break
            if blocked[y, x] or any(
                a + 1 < x < c - 1 and b + 1 < y < d - 1 for a, b, c, d in boxes
            ):
                break
            radius = max(1, min(3, round(width)))
            nearby = [
                (x + dx, y + dy)
                for dx in range(-radius, radius + 1)
                for dy in range(-radius, radius + 1)
                if (x + dx, y + dy) in adj
                and find((x + dx, y + dy)) != find(p)
                and (x + dx, y + dy) not in glyphs
            ]
            if not nearby:
                continue
            q = min(nearby, key=lambda q: math.dist(q, location))
            adj[p].add(q)
            adj[q].add(p)
            join(p, q)
            warnings.append(("gap_bridged", None))
            break
    return warnings, ghosts
