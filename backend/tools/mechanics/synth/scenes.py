# SPDX-License-Identifier: AGPL-3.0-only
"""Scene builders: geometry is physically consistent (drawn angles = labelled angles,
parabolas from the chosen launch angle, ropes tangent to pulleys)."""

import math

import numpy as np

from .canvas import arc_points
from .kit import unit, perp


def _rad(d):
    return math.radians(d)


# ---------------------------------------------------------------- projectile ----
def projectile(k, area, variant):
    rng, s, st = k.rng, k.s, k.st
    x0, y0, x1, y1 = area
    Wd, Hd = x1 - x0, y1 - y0
    floor_y = y1 - rng.uniform(40, 70) * s
    u_val = rng.randrange(8, 31)
    r = rng.uniform(13, 26) * s
    meta = {}
    if variant == "ground":
        ang = rng.randrange(25, 66)
        rng_px = Wd * rng.uniform(0.55, 0.78)
        apex = rng_px * math.tan(_rad(ang)) / 4
        limit = (floor_y - y0) * 0.72
        if apex > limit:
            rng_px *= limit / apex
            apex = limit
        # Centre a flat flight vertically instead of leaving the page top empty.
        floor_y = min(floor_y, y0 + (Hd + apex) / 2 + rng.uniform(30, 60) * s)
        launch = np.array([x0 + rng.uniform(0.06, 0.16) * Wd, floor_y - r])
        xs = np.linspace(0, rng_px, 60)
        ys = xs * math.tan(_rad(ang)) * (1 - xs / rng_px)
        traj = [(launch[0] + x, launch[1] - y) for x, y in zip(xs, ys)]
        base_x0, base_x1 = x0, x1
        k.floor(base_x0, base_x1, floor_y)
        dir_v = np.array([math.cos(_rad(ang)), -math.sin(_rad(ang))])
    else:  # horizontal (table) or elevated (cliff/building) launch
        h_px = (floor_y - y0) * rng.uniform(0.38, 0.62)
        top_y = floor_y - h_px
        edge_x = x0 + Wd * rng.uniform(0.18, 0.32)
        ang = 0 if variant == "table" or rng.random() < 0.55 else rng.randrange(15, 46)
        k.floor(x0, x1, floor_y)
        if variant == "table":
            leg = rng.uniform(10, 16) * s
            slab = rng.uniform(10, 16) * s
            tx0 = max(x0 + 4, edge_x - Wd * rng.uniform(0.18, 0.26))
            col = (190, 205, 215) if st["colored"] else st["paper"]
            with k.cv.element(None) as e:  # legs: unlabeled furniture
                for lx in (tx0 + leg, edge_x - leg * 1.6):
                    e.polygon(
                        [
                            (lx, top_y + slab),
                            (lx + leg, top_y + slab),
                            (lx + leg, floor_y),
                            (lx, floor_y),
                        ],
                        fill=col,
                        outline=st["ink"],
                        width=st["thin"],
                    )
            with k.cv.element("floor", what="table_top") as e:
                e.polygon(
                    [(tx0, top_y), (edge_x, top_y), (edge_x, top_y + slab), (tx0, top_y + slab)],
                    fill=col,
                    outline=st["ink"],
                    width=st["thin"],
                )
        else:
            fill = (205, 170, 120) if st["colored"] or rng.random() < 0.5 else st["paper"]
            wx0 = max(x0 + 2, edge_x - Wd * rng.uniform(0.12, 0.2))
            with k.cv.element("wall", what="cliff") as e:
                e.polygon(
                    [(wx0, top_y), (edge_x, top_y), (edge_x, floor_y), (wx0, floor_y)],
                    fill=fill,
                    outline=st["ink"],
                    width=st["lw"],
                )
                step = 11 * s
                t = 0
                while t < (edge_x - wx0) + (floor_y - top_y):  # diagonal texture inside the cliff
                    a = (wx0 + min(t, edge_x - wx0), top_y + max(0, t - (edge_x - wx0)))
                    b = (wx0 + max(0, t - (floor_y - top_y)), top_y + min(t, floor_y - top_y))
                    e.line([a, b], st["ink"], st["thin"] * 0.6)
                    t += step
        launch = np.array([edge_x - r * 0.2, top_y - r])
        dir_v = np.array([math.cos(_rad(ang)), -math.sin(_rad(ang))])
        fall = floor_y - launch[1]
        land = Wd * rng.uniform(0.35, 0.6)
        # y(x) = -x tan(a) + b x^2 chosen to land at (land, fall)
        b = (fall + land * math.tan(_rad(ang))) / land**2
        xs = np.linspace(0, land, 60)
        traj = [(launch[0] + x, launch[1] - x * math.tan(_rad(ang)) + b * x * x) for x in xs]
        rng_px = land
        if rng.random() < 0.85:
            hx = edge_x + rng.uniform(14, 26) * s
            mid = k.dimension((hx, top_y), (hx, floor_y))
            k.label(
                k.value(
                    "h",
                    f"{rng.uniform(1, 12):.1f}"
                    if rng.random() < 0.5
                    else str(rng.randrange(2, 40)),
                    "m",
                    word="uchchota",
                )
                if rng.random() < 0.6
                else [("h", "i")],
                mid,
                prefer=[(1, 0), (-1, 0)],
            )
        meta["height_labelled"] = True
    dash = st["dash"] if rng.random() < 0.8 else None
    traj_col = (
        st["ink"] if not st["colored"] else (40, 100, 190) if rng.random() < 0.6 else (130, 60, 170)
    )
    with k.cv.element("trajectory_arc") as e:
        e.line(traj[1:], traj_col, st["lw"] * 0.9, dash=dash)
    if variant == "ground" and rng.random() < 0.7:  # range R below the hatch
        yR = floor_y + rng.uniform(26, 36) * s
        mid = k.dimension((launch[0], yR), (launch[0] + rng_px, yR))
        k.label(
            [("R", "i")]
            if rng.random() < 0.6
            else (
                [("Range ", "r"), ("R", "i")] if not k.bn() else [(" ", "bn:palla"), (" R", "i")]
            ),
            mid,
            prefer=[(0, 1), (0, -1)],
        )
    if variant == "ground" and rng.random() < 0.45:  # maximum height
        i = int(np.argmin([p[1] for p in traj]))
        top = traj[i]
        mid = k.dimension((top[0], floor_y - 2), (top[0], top[1] + 6 * s), ends="arrows")
        k.label([("H", "i")], mid, prefer=[(1, 0), (-1, 0)])
    vlen = Wd * rng.uniform(0.12, 0.19)
    if ang == 0:
        vlen *= 0.8
    tip = launch + dir_v * (r + vlen)
    k.arrow(launch + dir_v * r * 1.05, tip, "arrow_velocity")
    if ang:
        ref_len = vlen * rng.uniform(0.55, 0.9)
        if rng.random() < 0.7:
            with k.cv.element("axis" if rng.random() < 0.2 else None) as e:
                e.line(
                    [launch, launch + np.array([ref_len, 0])],
                    st["ink"],
                    st["thin"],
                    dash=st["dash"],
                )
        anchor, out = k.angle(launch, ref_len * 0.55, 0, ang)
        k.label(
            k.deg(ang) if rng.random() < 0.8 else [("θ", "i")],
            anchor,
            prefer=[(1, 0), (1, -1), (1, 1)],
        )
    word = "prathomik_beg" if rng.random() < 0.5 else "beg"
    k.label(
        k.value(
            "u" if rng.random() < 0.7 else "v",
            str(u_val),
            "ms",
            word=word,
            sub="0" if rng.random() < 0.15 else None,
        ),
        tip,
        prefer=[(-1, -1), (0, -1), (1, -1), (-1, 0)],
        required=True,
    )
    k.bob(tuple(launch), r, cls="ball", kind=rng.choice(["sphere", "sphere", "flat"]))
    if variant == "ground" and rng.random() < 0.3:
        land_c = (launch[0] + rng_px, floor_y - r * 0.8)
        k.bob(land_c, r * 0.8, cls="ball", kind="flat")
    if rng.random() < 0.75:
        top = min(p[1] for p in traj)  # keep the g indicator beside the diagram
        k.gravity((x1 - rng.uniform(30, 90) * s, max(y0 + 5 * s, top - rng.uniform(20, 70) * s)))
    if rng.random() < 0.15:  # coordinate axes at the launch point
        ox, oy = launch
        k.axis((ox, oy), (ox, y0 + 20 * s), dashed=False, arrow=True)
        k.axis((ox, oy), (ox + Wd * 0.5, oy), dashed=False, arrow=True)
        k.label([("y", "i")], (ox, y0 + 20 * s), prefer=[(1, 0), (-1, 0)])
    return dict(archetype="projectile", variant=variant, angle_deg=ang, speed=u_val, **meta)


# ----------------------------------------------------------------- pendulum ----
def pendulum(k, area, variant):
    rng, s, st = k.rng, k.s, k.st
    x0, y0, x1, y1 = area
    Wd, Hd = x1 - x0, y1 - y0
    cx = x0 + Wd * rng.uniform(0.42, 0.58)
    half = Wd * rng.uniform(0.14, 0.26)
    L = Hd * (rng.uniform(0.6, 0.72) if variant == "double" else rng.uniform(0.62, 0.8))
    side = rng.choice([-1, 1])
    theta = rng.randrange(14, 36 if Hd > Wd * 1.1 else 41)
    r = rng.uniform(22, 38) * s
    # Keep the whole swing inside the page width, then centre the figure vertically.
    room = min(cx - x0, x1 - cx) - r - 30 * s
    L = min(L, room / math.sin(_rad(theta + 10)))
    if L < Hd * 0.3:
        raise ValueError("pendulum does not fit")
    used = L * 1.12 + r + 70 * s
    bar_y = y0 + 30 * s + max(0.0, Hd - used) * rng.uniform(0.2, 0.55)
    k.ceiling(cx, half, bar_y, hatch=rng.random() < 0.85)
    P = np.array([cx, bar_y + 2 * s])
    r = max(r, L * rng.uniform(0.06, 0.09))
    if variant == "positions":  # the centre string hides the vertical; only its stub shows
        k.axis(
            (P[0], P[1] + L + r + 4 * s),
            (P[0], P[1] + L + r + L * rng.uniform(0.1, 0.16)),
            dashed=True,
        )
    else:
        k.axis(P, (P[0], P[1] + L * rng.uniform(1.02, 1.12)), dashed=True)
    rope_col = st["ink"] if not st["colored"] or rng.random() < 0.6 else (40, 140, 210)

    def place(th, length, origin=P):
        return origin + np.array([math.sin(_rad(th)), math.cos(_rad(th))]) * length

    bobs = []
    if variant == "positions":
        for th, dash in ((-theta, True), (0, False), (theta, True)):
            B = place(th, L)
            k.rope(
                P,
                B - unit(B - P) * r,
                colour=rope_col,
                dash=(4 * s, 4 * s) if dash and rng.random() < 0.6 else None,
            )
            bobs.append(B)
    elif variant == "double":
        t1, t2 = side * theta, side * rng.randrange(-15, 30)
        B1 = place(t1, L * 0.55)
        B2 = place(t2, L * 0.45, B1)
        k.rope(P, B1 - unit(B1 - P) * r, colour=rope_col)
        k.rope(B1 + unit(B2 - B1) * r, B2 - unit(B2 - B1) * r, colour=rope_col)
        bobs = [B1, B2]
    else:
        B = place(side * theta, L)
        k.rope(P, B - unit(B - P) * r, colour=rope_col)
        bobs = [B]
    # swing path
    if variant != "double" and rng.random() < 0.75:
        span = theta + rng.randrange(4, 10)
        pts = arc_points(P, L, -90 - span, -90 + span)
        with k.cv.element("trajectory_arc") as e:
            e.line(pts, st["ink"], st["thin"], dash=st["dash"])
    # angle mark at the pivot between vertical and the (first) string
    th0 = theta if variant == "positions" else side * theta
    a_vert, a_rope = -90, -90 + th0
    anchor, _ = k.angle(P, L * rng.uniform(0.14, 0.22), min(a_vert, a_rope), max(a_vert, a_rope))
    k.pivot(P)
    kind = rng.choice(["sphere", "sphere", "sphere", "flat", "ring", "cylinder", "disk"])
    for B in bobs:
        k.bob(tuple(B), r if variant != "double" else r * 0.85, kind=kind)
    # labels
    k.label(
        [("θ", "i")] if rng.random() < 0.5 else (k.value("θ", str(theta), "deg", word="kon")),
        anchor,
        prefer=[(side, 1), (side, 0), (0, 1)],
    )
    B = bobs[-1] if variant != "positions" else bobs[2]
    mid = (P + (bobs[0] if variant != "positions" else bobs[2])) / 2
    n = perp(unit((bobs[0] if variant != "positions" else bobs[2]) - P))
    Lval = rng.choice([20, 25, 30, 40, 45, 50, 55, 60, 75, 80, 100])
    k.label(
        [("L", "i")]
        if rng.random() < 0.45
        else k.value("L", str(Lval), "cm", word="dolok_doirgho"),
        mid,
        prefer=[(-side, 0), (side, 0), (-side, -1)],
    )
    if variant == "double":
        k.label([("L", "i"), ("2", "sub")], (bobs[0] + bobs[1]) / 2, prefer=[(1, 0), (-1, 0)])
        k.label([("m", "i"), ("1", "sub")], bobs[0], prefer=[(side, 0), (side, -1)])
        k.label([("m", "i"), ("2", "sub")], bobs[1], prefer=[(1, 0), (-1, 0), (0, 1)])
    else:
        k.label(
            [("m", "i")]
            if rng.random() < 0.7
            else ([("Bob", "r")] if not k.bn() else [("Bob ", "r"), (" ", "bn:bhorok")]),
            B,
            prefer=[(0, 1), (side, 0), (side, 1)],
            leader=rng.random() < 0.2,
        )
    if variant == "positions" and rng.random() < 0.7:
        k.label([("−θ", "i")], (bobs[0] + P) / 2, prefer=[(-1, 0)])
        k.label([("+θ", "i")], (bobs[2] + P) / 2, prefer=[(1, 0)])
    if rng.random() < 0.35:
        k.label(
            [("Pivot", "r")]
            if not k.bn()
            else [("Pivot ", "r"), ("(", "r"), (" ", "bn:ghurnon_bindu"), (")", "r")]
            if rng.random() < 0.5
            else [(" ", "bn:pivot")],
            P,
            prefer=[(1, 0), (-1, 0)],
            leader=rng.random() < 0.6,
        )
    if rng.random() < 0.25 and variant == "simple":
        k.label(
            [("String", "r")] if not k.bn() else [(" ", "bn:suta")],
            mid + n * 10,
            prefer=[(side, 0), (-side, 0)],
            leader=True,
        )
    forces = variant == "forces" or variant == "simple" and rng.random() < 0.25
    if forces:
        Bf = bobs[0]
        up = unit(P - Bf)
        tl = L * rng.uniform(0.22, 0.32)
        k.arrow(Bf + up * r, Bf + up * (r + tl), "arrow_force", role="tension")
        k.label([("T", "i")], Bf + up * (r + tl * 0.6), prefer=[(-side, 0), (side, 0)])
        wl = L * rng.uniform(0.2, 0.3)
        k.arrow(Bf + np.array([0, r]), Bf + np.array([0, r + wl]), "arrow_force", role="weight")
        k.label(
            [("mg", "i")] if rng.random() < 0.8 else [(" ", "bn:ojon")],
            Bf + np.array([0, r + wl * 0.7]),
            prefer=[(1, 0), (-1, 0)],
        )
        if rng.random() < 0.3:
            tang = np.array([math.cos(_rad(side * theta)), -math.sin(_rad(side * theta))]) * -side
            k.arrow(Bf + tang * r * 1.2, Bf + tang * (r * 1.2 + wl * 0.8), "arrow_velocity")
            k.label([("v", "i")], Bf + tang * (r * 1.2 + wl * 0.8), prefer=[(0, -1), (0, 1)])
    return dict(archetype="pendulum", variant=variant, angle_deg=theta)


# ------------------------------------------------------------------ incline ----
def _wedge(k, area, ang, foot_frac=(0.06, 0.16), base_frac=(0.62, 0.82)):
    rng, s, st = k.rng, k.s, k.st
    x0, y0, x1, y1 = area
    Wd, Hd = x1 - x0, y1 - y0
    base_y = y1 - rng.uniform(25, 55) * s
    F = np.array([x0 + Wd * rng.uniform(*foot_frac), base_y])
    Lb = Wd * rng.uniform(*base_frac)
    if Lb * math.tan(_rad(ang)) > Hd * 0.72:
        Lb = Hd * 0.72 / math.tan(_rad(ang))
    C = F + np.array([Lb, 0])
    Tp = C + np.array([0, -Lb * math.tan(_rad(ang))])
    colours = [(222, 206, 190), (215, 222, 235), (226, 214, 226), (230, 228, 215), (210, 225, 210)]
    fill = rng.choice(colours) if st["colored"] or rng.random() < 0.4 else st["paper"]
    with k.cv.element("incline", background=True) as e:
        e.polygon([F, C, Tp], fill=fill, outline=st["ink"], width=st["lw"] * 1.1)
    with k.cv.element(None) as e:  # outline again so labels avoid the wedge edges
        e.line([F, C, Tp, F], st["ink"], st["lw"] * 1.1, joint="curve")
    if rng.random() < 0.45:
        k.floor(x0 + 2, x1 - 2, base_y)
    return F, C, Tp


def _on_slope(F, ang, dist, height):
    u = np.array([math.cos(_rad(ang)), -math.sin(_rad(ang))])
    n = np.array([-math.sin(_rad(ang)), -math.cos(_rad(ang))])  # outward normal
    return F + u * dist + n * height, u, n


def incline(k, area, variant):
    rng, s, st = k.rng, k.s, k.st
    ang = rng.randrange(15, 41)
    F, C, Tp = _wedge(k, area, ang)
    slope_len = np.hypot(*(Tp - F))
    anchor, _ = k.angle(F, slope_len * rng.uniform(0.09, 0.14), 0, ang, double=rng.random() < 0.15)
    w = slope_len * rng.uniform(0.15, 0.22)
    h = w * rng.uniform(0.55, 0.85)
    pos = slope_len * rng.uniform(0.4, 0.62)
    if variant == "roll":
        r = w * 0.45
        Cc, u, n = _on_slope(F, ang, pos, r)
        k.bob(tuple(Cc), r, cls="ball", kind=rng.choice(["sphere", "flat", "flat"]))
        if rng.random() < 0.5:
            with k.cv.element(None) as e:
                e.line([Cc, Cc + n * r * 0.9], st["ink"], st["thin"])
        extent = r
    else:
        Cc, u, n = _on_slope(F, ang, pos, h / 2)
        k.block(Cc, w, h, ang)
        extent = max(w, h) / 2
    k.label(
        k.deg(ang)
        if rng.random() < 0.55
        else ([("θ", "i")] if rng.random() < 0.5 else k.value("θ", str(ang), "deg", word="kon")),
        anchor,
        prefer=[(1, -1), (1, 0), (0, -1)],
    )
    # forces (reference images draw any subset of these)
    fl = slope_len * rng.uniform(0.16, 0.24)
    choice = rng.random()
    if choice < 0.85:
        k.arrow(
            Cc + n * (h / 2 if variant != "roll" else extent),
            Cc + n * (extent + fl),
            "arrow_force",
            role="normal",
        )
        k.label(
            [("N", "i")] if rng.random() < 0.85 else [("R", "i")],
            Cc + n * (extent + fl),
            prefer=[(0, -1), (-1, -1), (1, -1)],
        )
    if choice < 0.95:
        # never let mg run through the base of the wedge
        wl = max(extent + 20 * s, min(extent + fl, F[1] - 12 * s - Cc[1]))
        k.arrow(Cc, Cc + np.array([0, wl]), "arrow_force", role="weight")
        k.label(
            [("mg", "i")]
            if rng.random() < 0.75
            else ([("W", "i")] if not k.bn() else [(" ", "bn:ojon")]),
            Cc + np.array([0, wl]),
            prefer=[(1, 0), (-1, 0), (0, 1)],
        )
    if variant != "roll" and rng.random() < 0.55:
        up = rng.random() < 0.7
        start = Cc + (u if up else -u) * w / 2
        k.arrow(start, start + (u if up else -u) * fl * 0.8, "arrow_force", role="friction")
        k.label(
            [("f", "i")]
            if rng.random() < 0.6
            else ([("F", "i")] if not k.bn() else [(" ", "bn:ghorshon")]),
            start + (u if up else -u) * fl * 0.8,
            prefer=[(0, -1), (-1, -1), (1, -1)],
        )
    if rng.random() < 0.3:  # weight components
        k.arrow(Cc, Cc - u * fl * 0.85, "arrow_force", role="mg_sin")
        k.label(
            [("mg", "i"), (" sin", "r"), ("θ", "i")],
            Cc - u * fl * 0.85,
            prefer=[(-1, 0), (-1, -1), (0, -1)],
        )
        k.arrow(Cc, Cc - n * fl * 0.8, "arrow_force", role="mg_cos")
        k.label(
            [("mg", "i"), (" cos", "r"), ("θ", "i")],
            Cc - n * fl * 0.8,
            prefer=[(1, 0), (1, 1), (0, 1)],
        )
    if rng.random() < 0.4:
        off = n * (extent + 14 * s)
        a = Cc + off + (u if rng.random() < 0.5 else -u) * w * 0.2
        k.arrow(a, a - u * fl * 0.8 if rng.random() < 0.6 else a + u * fl * 0.8, "arrow_velocity")
        k.label(
            [("v", "i")] if rng.random() < 0.8 else [(" ", "bn:gotir_dik")],
            a,
            prefer=[(0, -1), (-1, -1)],
        )
    if rng.random() < 0.35:  # vertical height of the wedge (common in the reference set)
        hx = C[0] + rng.uniform(18, 30) * s
        mid = k.dimension((hx, Tp[1]), (hx, C[1]))
        k.label(
            [("h", "i")] if rng.random() < 0.6 else k.value("h", f"{rng.uniform(0.5, 4):.1f}", "m"),
            mid,
            prefer=[(1, 0)],
        )
    if rng.random() < 0.35:
        off = n * (extent * 2 + 26 * s)
        p0, p1 = F + off + u * slope_len * 0.15, Cc + off - u * w * 0.1
        if np.hypot(*(p1 - p0)) > 50 * s:
            mid = k.dimension(p0, p1)
            k.label(
                k.value("s", f"{rng.uniform(1, 5):.1f}", "m")
                if rng.random() < 0.5
                else [(f"{rng.randrange(1, 6)} m", "r")],
                mid,
                prefer=[(0, -1), (-1, -1)],
            )
    if rng.random() < 0.45:
        k.label(
            k.value("m", str(rng.randrange(1, 11)), "kg", word="bhor"),
            Cc + n * (extent + fl * 1.4),
            prefer=[(-1, -1), (0, -1), (1, -1)],
            boxed=rng.random() < 0.6,
        )
    elif choice >= 0.95 and rng.random() < 0.6:  # no arrow starts at the centre
        k.label([("m", "i")], Cc, inside=True, size=st["label_size"] * 0.9)
    if rng.random() < 0.35:
        words = [
            [("smooth surface", "r")],
            [("rough surface", "r")],
            [("μ", "i"), (f" = {rng.choice([0.1, 0.2, 0.25, 0.3, 0.4])}", "r")],
        ]
        if k.bn():
            words += [[(" ", "bn:mosrin_tol")], [(" ", "bn:omosrin_tol")], [(" ", "bn:dhalu_tol")]]
        k.label(
            rng.choice(words),
            F + (Tp - F) * rng.uniform(0.72, 0.85),
            prefer=[(0, -1), (1, -1), (-1, -1)],
            leader=rng.random() < 0.6,
        )
    if rng.random() < 0.2:
        k.gravity((area[2] - 60 * s, area[1] + 10 * s))
    return dict(archetype="incline_block", variant=variant, angle_deg=ang)


SCENES = {
    "projectile_ground": (lambda k, a: projectile(k, a, "ground")),
    "projectile_table": (lambda k, a: projectile(k, a, "table")),
    "projectile_cliff": (lambda k, a: projectile(k, a, "cliff")),
    "pendulum_simple": (lambda k, a: pendulum(k, a, "simple")),
    "pendulum_forces": (lambda k, a: pendulum(k, a, "forces")),
    "pendulum_positions": (lambda k, a: pendulum(k, a, "positions")),
    "pendulum_double": (lambda k, a: pendulum(k, a, "double")),
    "incline_block": (lambda k, a: incline(k, a, "block")),
    "incline_roll": (lambda k, a: incline(k, a, "roll")),
}

# 400-image plan: the three systems in scope (projectile, pendulum, inclined plane), ~1/3 each.
PLAN = {
    "projectile_ground": 66,
    "projectile_table": 34,
    "projectile_cliff": 34,
    "pendulum_simple": 50,
    "pendulum_forces": 40,
    "pendulum_positions": 22,
    "pendulum_double": 21,
    "incline_block": 100,
    "incline_roll": 33,
}
ARCHETYPE_OF = {
    **{k: "projectile" for k in PLAN if k.startswith("projectile")},
    **{k: "pendulum" for k in PLAN if k.startswith("pendulum")},
    "incline_block": "incline_block",
    "incline_roll": "incline_block",
}
# The detector keeps the app's full 21-class schema; these classes never occur in the
# three systems above, so they legitimately have zero boxes.
ABSENT_CLASSES = ("cart", "pulley", "rod", "spring")
