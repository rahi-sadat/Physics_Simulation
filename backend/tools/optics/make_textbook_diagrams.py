# SPDX-License-Identifier: AGPL-3.0-only
"""Generate mathematically exact, textbook-style optics diagrams.

Every figure is drawn in native pixel coordinates (1 data unit = 1 output pixel),
so the ground-truth JSON written next to each PNG can be used directly by the
augmented simulator and by the tests.

Physics model (identical to what a textbook teaches):
  * thin lens and spherical mirror: paraxial Gaussian formula, rays bend at the
    principal plane, real-is-positive convention 1/u + 1/v = 1/f, m = -v/u;
  * plane boundaries and prisms: exact vector Snell's law with total internal
    reflection.

Usage:  python tools/make_textbook_diagrams.py [output_dir]
"""
from __future__ import annotations

import json
import math
import sys
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
from matplotlib.patches import Polygon  # noqa: E402

W, H = 1400, 820
AXIS_Y = 400.0
INK = "#111111"
plt.rcParams.update({
    "font.family": "serif",
    "font.serif": ["Times New Roman", "DejaVu Serif"],
    "mathtext.fontset": "stix",
})


# --------------------------------------------------------------------------- helpers
def norm(v):
    length = math.hypot(*v)
    return (v[0] / length, v[1] / length)


def refract(d, n, n1, n2):
    """Vector Snell's law. n is the unit normal on the incident side (dot(d, n) < 0)."""
    cos_i = -(d[0] * n[0] + d[1] * n[1])
    eta = n1 / n2
    k = 1 - eta * eta * (1 - cos_i * cos_i)
    if k < 0:
        return None
    a = eta * cos_i - math.sqrt(k)
    return norm((eta * d[0] + a * n[0], eta * d[1] + a * n[1]))


def reflect(d, n):
    c = d[0] * n[0] + d[1] * n[1]
    return (d[0] - 2 * c * n[0], d[1] - 2 * c * n[1])


class Figure:
    def __init__(self, number, title):
        self.number, self.title = number, title
        self.fig = plt.figure(figsize=(W / 100, H / 100), dpi=100)
        self.ax = self.fig.add_axes([0, 0, 1, 1])
        self.ax.set_xlim(0, W)
        self.ax.set_ylim(H, 0)
        self.ax.axis("off")
        self.fig.patch.set_facecolor("white")
        self.texts = []  # (artist, role, text)
        self.detections = []
        self.avoid = []  # points mid-ray arrowheads should keep clear of

    # 1 pt = 100/72 px at 100 dpi
    def line(self, pts, width=1.7, dashed=False, color=INK, z=3):
        xs, ys = zip(*pts)
        self.ax.plot(xs, ys, color=color, lw=width, ls=(0, (6, 4)) if dashed else "-",
                     solid_capstyle="round", zorder=z)

    def head(self, at, direction, size=16, color=INK, filled=True, z=4):
        d = norm(direction)
        p = (-d[1], d[0])
        tip = at
        base = (at[0] - d[0] * size, at[1] - d[1] * size)
        left = (base[0] + p[0] * size * .38, base[1] + p[1] * size * .38)
        right = (base[0] - p[0] * size * .38, base[1] - p[1] * size * .38)
        self.ax.add_patch(Polygon([tip, left, right], closed=True, fc=color if filled else "white",
                                  ec=color, lw=1.2, zorder=z))

    def ray(self, pts, dashed=False, arrows=True):
        self.line(pts, dashed=dashed)
        if arrows and not dashed:
            for a, b in zip(pts, pts[1:]):
                length = math.hypot(b[0] - a[0], b[1] - a[1])
                if length > 90:
                    clear = lambda t: min([math.hypot(a[0] + (b[0] - a[0]) * t - q[0], a[1] + (b[1] - a[1]) * t - q[1])
                                           for q in self.avoid] + [1e9])
                    t = max((.5, .42, .58, .34, .66), key=lambda t: (clear(t) > 45, -abs(t - .5)))
                    self.head((a[0] + (b[0] - a[0]) * t, a[1] + (b[1] - a[1]) * t),
                              (b[0] - a[0], b[1] - a[1]), size=17)

    def arrow(self, x, base_y, tip_y, dashed=False, role="object_arrow"):
        direction = (0, tip_y - base_y)
        head = 26 if abs(tip_y - base_y) > 40 else abs(tip_y - base_y) * .6
        shaft_end = tip_y - math.copysign(head * .8, tip_y - base_y)
        self.line([(x, base_y), (x, shaft_end)], width=3.6, dashed=dashed, z=5)
        self.head((x, tip_y), direction, size=head, filled=not dashed, z=6)
        half = head * .38 + 4
        self.detections.append({"kind": role, "bbox": [x - half, min(base_y, tip_y) - 3,
                                                       x + half, max(base_y, tip_y) + 3]})

    def dot(self, p, r=7):
        self.avoid.append(p)
        self.ax.add_patch(plt.Circle(p, r, color=INK, zorder=7))

    def text(self, p, s, role="static", size=27, italic=False, ha="center", va="center", **kw):
        t = self.ax.text(p[0], p[1], s, fontsize=size, ha=ha, va=va, color=INK,
                         style="italic" if italic else "normal", zorder=8, **kw)
        self.texts.append((t, role, s))
        return t

    def caption(self):
        self.text((W / 2, H - 45), rf"$\bf{{Fig.\ {self.number}}}$   {self.title}", role="caption")

    def save(self, folder, stem, scene, truth):
        self.caption()
        self.fig.canvas.draw()
        renderer = self.fig.canvas.get_renderer()
        readings = []
        for i, (artist, role, s) in enumerate(self.texts):
            box = artist.get_window_extent(renderer)
            readings.append({"id": f"t{i}", "text": s.replace("$", "").replace("\\", ""),
                             "role": role, "bbox": [box.x0, H - box.y1, box.x1, H - box.y0]})
        for i, d in enumerate(self.detections):
            d["id"] = f"d{i}"
        self.fig.savefig(folder / f"{stem}.png", dpi=100, facecolor="white")
        plt.close(self.fig)
        payload = {"source": f"{stem}.png", "title": f"Fig. {self.number}  {self.title}",
                   "generator": "tools/make_textbook_diagrams.py",
                   "scene": {"version": 1, "width": W, "height": H, "units": "diagram pixels",
                             "elements": [scene]},
                   "detections": self.detections, "readings": readings, "truth": truth}
        (folder / f"{stem}.json").write_text(json.dumps(payload, indent=1), encoding="utf-8")
        return payload


def axis(fig, x0=40, x1=W - 40):
    fig.line([(x0, AXIS_Y), (x1, AXIS_Y)], width=1.6)


# --------------------------------------------------------------------------- lens & mirror
def gaussian(u, f):
    """Real-is-positive: 1/u + 1/v = 1/f, m = -v/u. f = inf means a plane mirror."""
    if math.isinf(f):
        return -u, 1.0
    v = f * u / (u - f)
    return v, -v / u


def principal_rays(u, f, h, v, hp, extend):
    """Ray polylines in the local frame of a lens or mirror.

    X is measured from the optical centre/pole towards the outgoing side, so the
    object sits at X = -u for a lens; for a mirror the caller mirrors X.
    Returns [(points, dashed)].
    """
    tip = (-u, h)
    out = []
    plane = math.isinf(f)
    hits = [(0.0, h, (1.0, 0.0) if plane else norm((math.copysign(1, f) * f, -math.copysign(1, f) * h))),
            (0.0, 0.0, norm((u, -h)))]
    for x0, y0, d in hits:
        if v > 0:
            end_x = v + extend
        else:
            end_x = extend
        t = (end_x - x0) / d[0]
        out.append(([tip, (x0, y0), (x0 + d[0] * t, y0 + d[1] * t)], False))
        if v <= 0:
            out.append(([(x0, y0), (v, hp)], True))
    return out


def lens_figure(folder, number, stem, title, kind, f_cm, u_cm, h_cm, k, lens_x):
    f_signed = f_cm if kind == "convex_lens" else -f_cm
    v_cm, m = gaussian(u_cm, f_signed)
    u, h, f, v = u_cm * k, h_cm * k, f_signed * k, v_cm * k
    hp = m * h
    to_px = lambda p: (lens_x + p[0], AXIS_Y - p[1])
    fig = Figure(number, title)
    axis(fig)
    a = 225
    fig.line([(lens_x, AXIS_Y - a - 30), (lens_x, AXIS_Y + a + 30)], width=1.1, dashed=True, z=2)
    t = 26 if kind == "convex_lens" else 14
    ys = [AXIS_Y - a + 2 * a * i / 80 for i in range(81)]
    if kind == "convex_lens":
        r = (a * a + t * t) / (2 * t)
        bulge = lambda y: math.sqrt(r * r - (y - AXIS_Y) ** 2) - (r - t)
        outline = [(lens_x + bulge(y), y) for y in ys] + [(lens_x - bulge(y), y) for y in ys[::-1]]
    else:
        edge = 34
        r = (a * a + (edge - t) ** 2) / (2 * (edge - t))
        thick = lambda y: t + (r - math.sqrt(r * r - (y - AXIS_Y) ** 2))
        outline = [(lens_x + thick(y), y) for y in ys] + [(lens_x - thick(y), y) for y in ys[::-1]]
    fig.ax.add_patch(Polygon(outline, closed=True, fc="#e9e9e9", ec=INK, lw=2.0, zorder=2))
    fig.detections.append({"kind": kind, "bbox": [min(p[0] for p in outline) - 2, AXIS_Y - a - 4,
                                                  max(p[0] for p in outline) + 2, AXIS_Y + a + 4]})
    for pts, dashed in principal_rays(u, f, h, v, hp, extend=130 if v > 0 else 330):
        fig.ray([to_px(p) for p in pts], dashed=dashed)
    obj_x = lens_x - u
    fig.arrow(obj_x, AXIS_Y, AXIS_Y - h)
    fig.arrow(lens_x + v, AXIS_Y, AXIS_Y - hp, dashed=v < 0, role="image_arrow")
    fig.text((obj_x, AXIS_Y - h - 36), "Object", role="object_label")
    away = 1 if v > 0 else -1
    fig.text((lens_x + v + away * 20, AXIS_Y - hp + (32 if hp < 0 else 0)), "Image", role="image_label", ha="left" if away > 0 else "right")
    for mult, name in ((-2, "2F"), (-1, "F"), (1, "F"), (2, "2F")):
        p = (lens_x + mult * abs(f), AXIS_Y)
        if 30 < p[0] < W - 30:
            fig.dot(p)
            fig.text((p[0] - (22 if mult > 0 else 0), AXIS_Y + 42), "$2F$" if name == "2F" else "$F$",
                     role="marker", italic=True)
    fig.dot((lens_x, AXIS_Y), 5)
    fig.text((lens_x - 40, AXIS_Y + 40), "$O$", role="center_label")
    fig.text((1190, 680), f"$f = {f_cm:g}$ cm", role="physical_focal")
    scene = {"id": "d0", "kind": kind, "x": lens_x, "y": AXIS_Y, "slope": 0.0, "focal": abs(f),
             "aperture": 2 * a, "bbox": fig.detections[0]["bbox"],
             "object_arrow": {"x": obj_x, "height": -h}, "image_arrow": {"x": lens_x + v, "height": -hp},
             "physical_focal": {"value": f_cm, "unit": "cm"}, "px_per_cm": k}
    truth = {"model": "thin lens, real-is-positive", "f_cm": f_signed, "u_cm": u_cm, "v_cm": v_cm,
             "m": m, "h_cm": h_cm, "image_height_cm": m * h_cm,
             "nature": ("real, inverted" if v_cm > 0 else "virtual, upright")}
    return fig.save(folder, stem, scene, truth)


def mirror_figure(folder, number, stem, title, kind, f_cm, u_cm, h_cm, k, mirror_x):
    f_signed = math.inf if kind == "plane_mirror" else (f_cm if kind == "concave_mirror" else -f_cm)
    v_cm, m = gaussian(u_cm, f_signed)
    u, h, v = u_cm * k, h_cm * k, v_cm * k
    f = f_signed * k
    hp = m * h
    # local X points from the mirror towards the object (incident) side = -x in pixels
    to_px = lambda p: (mirror_x - p[0], AXIS_Y - p[1])
    fig = Figure(number, title)
    axis(fig)
    a = 230
    sag = 0 if kind == "plane_mirror" else 11 * (1 if kind == "concave_mirror" else -1)
    ys = [AXIS_Y - a + 2 * a * i / 80 for i in range(81)]
    curve = [(mirror_x - sag * ((y - AXIS_Y) / a) ** 2, y) for y in ys]
    fig.line(curve, width=4.0, z=4)
    for y in ys[::3]:  # hatching on the back
        x = mirror_x - sag * ((y - AXIS_Y) / a) ** 2
        fig.line([(x + 3, y), (x + 21, y + 15)], width=1.1, z=3)
    fig.detections.append({"kind": kind, "bbox": [mirror_x - max(sag, 0) - 6, AXIS_Y - a - 4,
                                                  mirror_x + 26 - min(sag, 0), AXIS_Y + a + 18]})
    # rays (reflect at the pole plane, paraxial model)
    tip = (u, h)
    if math.isinf(f):  # plane mirror: two oblique rays obeying i = r
        hits = [(1.5 * h, norm((u, .5 * h))), (0.0, norm((u, -h)))]
    else:
        hits = [(h, norm((math.copysign(1, f) * f, -math.copysign(1, f) * h))), (0.0, norm((u, -h)))]
    for y0, d in hits:
        end_x = (v + 110) if v > 0 else 300
        t = end_x / d[0]
        fig.ray([to_px(tip), to_px((0, y0)), to_px((d[0] * t, y0 + d[1] * t))])
        if v <= 0:
            fig.ray([to_px((0, y0)), to_px((v, hp))], dashed=True)
    obj_x = mirror_x - u
    fig.arrow(obj_x, AXIS_Y, AXIS_Y - h)
    img_x = mirror_x - v
    fig.arrow(img_x, AXIS_Y, AXIS_Y - hp, dashed=v < 0, role="image_arrow")
    fig.text((obj_x, AXIS_Y - h - 36), "Object", role="object_label")
    away = -1 if img_x < mirror_x else 1
    fig.text((img_x + away * 20, AXIS_Y - hp), "Image", role="image_label", ha="left" if away > 0 else "right")
    if not math.isinf(f):
        for mult, name in ((1, "F"), (2, "C")):
            p = to_px((mult * f, 0))
            if 30 < p[0] < W - 30:
                fig.dot(p)
                fig.text((p[0], AXIS_Y + 42), f"${name}$", role="marker", italic=True)
        fig.text((200, 680), f"$f = {f_cm:g}$ cm", role="physical_focal")
    fig.dot((mirror_x, AXIS_Y), 5)
    fig.text((mirror_x + 30, AXIS_Y + 38), "$P$", role="center_label")
    scene = {"id": "d0", "kind": kind, "x": mirror_x, "y": AXIS_Y, "slope": 0.0,
             "aperture": 2 * a, "bbox": fig.detections[0]["bbox"],
             "object_arrow": {"x": obj_x, "height": -h}, "image_arrow": {"x": img_x, "height": -hp},
             "px_per_cm": k}
    if not math.isinf(f):
        scene["focal"] = abs(f)
        scene["physical_focal"] = {"value": f_cm, "unit": "cm"}
    truth = {"model": "spherical mirror (paraxial), real-is-positive" if not math.isinf(f) else "plane mirror",
             "f_cm": None if math.isinf(f_signed) else f_signed, "u_cm": u_cm, "v_cm": v_cm, "m": m,
             "h_cm": h_cm, "image_height_cm": m * h_cm,
             "nature": ("real, inverted" if v_cm > 0 else "virtual, upright")}
    return fig.save(folder, stem, scene, truth)


# --------------------------------------------------------------------------- refraction
def angle_arc(fig, center, a0, a1, r, label, label_r=None):
    """Arc between two directions given in degrees (pixel frame, y down)."""
    a1 = a0 + ((a1 - a0 + 180) % 360) - 180  # shortest way round
    steps = 30
    pts = [(center[0] + r * math.cos(math.radians(a0 + (a1 - a0) * s / steps)),
            center[1] + r * math.sin(math.radians(a0 + (a1 - a0) * s / steps))) for s in range(steps + 1)]
    fig.line(pts, width=1.3)
    mid = math.radians((a0 + a1) / 2)
    lr = label_r or r + 24
    fig.text((center[0] + lr * math.cos(mid), center[1] + lr * math.sin(mid)), f"${label}$",
             role="angle_label", italic=True, size=25)


def medium(fig, y0, y1, name, color="#e4eef5"):
    fig.ax.add_patch(Polygon([(100, y0), (1300, y0), (1300, y1), (100, y1)], closed=True,
                             fc=color, ec="none", zorder=0))


def interface_figure(folder, number, stem, title, n1, n2, i_deg):
    fig = Figure(number, title)
    o = (700.0, AXIS_Y)
    top_glass = n1 > n2
    medium(fig, AXIS_Y if not top_glass else 150, AXIS_Y if top_glass else 690, "")
    fig.line([(100, AXIS_Y), (1300, AXIS_Y)], width=2.4)
    fig.line([(o[0], 160), (o[0], 640)], width=1.2, dashed=True, z=2)
    fig.text((o[0] + 8, 140), "Normal", role="static", size=22)
    i = math.radians(i_deg)
    d = (math.sin(i), math.cos(i))
    src = (o[0] - 330 * d[0], o[1] - 330 * d[1])
    t = refract(d, (0, -1), n1, n2)
    fig.ray([src, o])
    names = {1.0: "Air", 1.33: "Water", 1.5: "Glass"}
    fig.text((1080, AXIS_Y - 70), f"{names.get(n1, 'Medium 1')}  $n_1 = {n1:.2f}$", role="index_n1", size=25)
    fig.text((1080, AXIS_Y + 70), f"{names.get(n2, 'Medium 2')}  $n_2 = {n2:.2f}$", role="index_n2", size=25)
    angle_arc(fig, o, -90, -90 - i_deg, 85, "i")
    truth = {"model": "Snell's law n1 sin i = n2 sin r", "n1": n1, "n2": n2, "i_deg": i_deg}
    if t is None:
        refl = reflect(d, (0, -1))
        fig.ray([o, (o[0] + 360 * refl[0], o[1] + 360 * refl[1])])
        angle_arc(fig, o, -90, -90 + i_deg, 85, "i")
        c = math.degrees(math.asin(n2 / n1))
        fig.text((330, 640 if not top_glass else 600), f"$i > c = {c:.1f}°$ : total internal reflection",
                 role="tir_note", size=24)
        truth.update(tir=True, critical_deg=c, r_deg=None)
    else:
        r = math.degrees(math.asin(n1 * math.sin(i) / n2))
        fig.ray([o, (o[0] + 360 * t[0], o[1] + 360 * t[1])])
        angle_arc(fig, o, 90, 90 - r, 85, "r")
        truth.update(tir=False, r_deg=r, deviation_deg=abs(i_deg - r),
                     critical_deg=math.degrees(math.asin(n2 / n1)) if n1 > n2 else None)
    fig.dot(o, 5)
    fig.text((o[0] - 30, o[1] + 32), "$O$", role="center_label")
    scene = {"id": "interface", "kind": "interface", "slope": 0.0, "n1": n1, "n2": n2,
             "rayOrigin": {"x": src[0], "y": src[1]}, "rayTarget": {"x": o[0], "y": o[1]}}
    return fig.save(folder, stem, scene, truth)


def slab_figure(folder, number, stem, title, n, i_deg, thickness_px, k):
    fig = Figure(number, title)
    y0, y1 = 300.0, 300.0 + thickness_px
    medium(fig, y0, y1, "Glass")
    fig.line([(100, y0), (1300, y0)], width=2.4)
    fig.line([(100, y1), (1300, y1)], width=2.4)
    o1 = (520.0, y0)
    i = math.radians(i_deg)
    d = (math.sin(i), math.cos(i))
    src = (o1[0] - 260 * d[0], o1[1] - 260 * d[1])
    t = refract(d, (0, -1), 1.0, n)
    o2 = (o1[0] + t[0] * thickness_px / t[1], y1)
    e = refract(t, (0, -1), n, 1.0)
    out = (o2[0] + 300 * e[0], o2[1] + 300 * e[1])
    fig.ray([src, o1])
    fig.ray([o1, o2])
    fig.ray([o2, out])
    ext = (o1[0] + d[0] * (thickness_px / d[1] + 170), o1[1] + d[1] * (thickness_px / d[1] + 170))
    fig.line([o1, ext], width=1.2, dashed=True)
    for p in (o1, o2):
        fig.line([(p[0], p[1] - 120), (p[0], p[1] + 120)], width=1.1, dashed=True, z=2)
        fig.dot(p, 5)
    r = math.degrees(math.asin(math.sin(i) / n))
    angle_arc(fig, o1, -90, -90 - i_deg, 70, "i")
    angle_arc(fig, o1, 90, 90 - r, 70, "r")
    angle_arc(fig, o2, 90, 90 - i_deg, 70, "e")
    shift = thickness_px * math.sin(i - math.radians(r)) / math.cos(math.radians(r))
    # perpendicular from o2 to the extended incident ray: lateral shift d
    foot_t = (o2[0] - o1[0]) * d[0] + (o2[1] - o1[1]) * d[1]
    foot = (o1[0] + d[0] * foot_t, o1[1] + d[1] * foot_t)
    fig.line([o2, foot], width=1.3)
    fig.text(((o2[0] + foot[0]) / 2 + 22, (o2[1] + foot[1]) / 2 - 8), "$d$", role="angle_label", italic=True)
    fig.text((1060, (y0 + y1) / 2), f"Glass slab  $n = {n:.2f}$", role="index_n2", size=25)
    fig.text((1060, 240), "Air  $n_1 = 1.00$", role="index_n1", size=25)
    fig.text((1060, y1 + 60), f"$t = {thickness_px / k:g}$ cm", role="thickness", size=25)
    scene = {"id": "slab", "kind": "slab", "slope": 0.0, "n1": 1.0, "n2": n, "thickness": thickness_px,
             "rayOrigin": {"x": src[0], "y": src[1]}, "rayTarget": {"x": o1[0], "y": o1[1]}, "px_per_cm": k}
    truth = {"model": "parallel slab", "n": n, "i_deg": i_deg, "r_deg": r, "e_deg": i_deg,
             "lateral_shift_px": shift, "lateral_shift_cm": shift / k, "t_cm": thickness_px / k}
    return fig.save(folder, stem, scene, truth)


def prism_figure(folder, number, stem, title, n, apex_deg, i_deg):
    fig = Figure(number, title)
    side = 540.0
    half = math.radians(apex_deg / 2)
    apex = (700.0, 170.0)
    height = side * math.cos(half)
    b = (apex[0] - side * math.sin(half), apex[1] + height)
    c = (apex[0] + side * math.sin(half), apex[1] + height)
    fig.ax.add_patch(Polygon([apex, b, c], closed=True, fc="#e4eef5", ec=INK, lw=2.4, zorder=1))
    fig.detections.append({"kind": "prism_body", "bbox": [b[0] - 3, apex[1] - 3, c[0] + 3, b[1] + 3]})
    p = (apex[0] + (b[0] - apex[0]) * .5, apex[1] + (b[1] - apex[1]) * .5)
    out1 = norm((-(apex[1] - b[1]), apex[0] - b[0]))  # outward normal of left face
    if out1[0] > 0:
        out1 = (-out1[0], -out1[1])
    i = math.radians(i_deg)
    inward = (-out1[0], -out1[1])
    # incident direction: inward normal rotated by -i (towards the base side), so the
    # ray arrives from the lower left as in a textbook figure
    d = norm((inward[0] * math.cos(i) + inward[1] * math.sin(i), inward[1] * math.cos(i) - inward[0] * math.sin(i)))
    src = (p[0] - 330 * d[0], p[1] - 330 * d[1])
    t = refract(d, out1, 1.0, n)
    # intersect inside ray with right face
    ax_, ay_ = apex
    ex, ey = c[0] - ax_, c[1] - ay_
    den = t[0] * ey - t[1] * ex
    s = ((ax_ - p[0]) * ey - (ay_ - p[1]) * ex) / den
    q = (p[0] + t[0] * s, p[1] + t[1] * s)
    out2 = norm((c[1] - apex[1], -(c[0] - apex[0])))
    if out2[0] < 0:
        out2 = (-out2[0], -out2[1])
    e_dir = refract(t, (-out2[0], -out2[1]), n, 1.0)
    fig.ray([src, p])
    fig.ray([p, q])
    if e_dir:
        fig.ray([q, (q[0] + 360 * e_dir[0], q[1] + 360 * e_dir[1])])
        fig.line([p, (p[0] + d[0] * 520, p[1] + d[1] * 520)], width=1.1, dashed=True)
    for pt, nn in ((p, out1), (q, out2)):
        fig.line([(pt[0] - nn[0] * 110, pt[1] - nn[1] * 110), (pt[0] + nn[0] * 110, pt[1] + nn[1] * 110)],
                 width=1.1, dashed=True, z=2)
        fig.dot(pt, 5)
    r1 = math.degrees(math.asin(math.sin(i) / n))
    r2 = apex_deg - r1
    e = math.degrees(math.asin(n * math.sin(math.radians(r2)))) if n * math.sin(math.radians(r2)) <= 1 else None
    ang = lambda v: math.degrees(math.atan2(v[1], v[0]))
    angle_arc(fig, p, ang(out1), ang((-d[0], -d[1])), 60, "i")
    angle_arc(fig, q, ang(out2), ang(e_dir) if e_dir else ang(out2), 60, "e")
    fig.text((apex[0], apex[1] - 32), "$A$", role="static", italic=True)
    fig.text((apex[0], apex[1] + 90), f"${apex_deg:g}°$", role="static", size=23)
    fig.text((1120, 680), f"$n = {n:.2f}$", role="index_n2", size=27)
    scene = {"id": "d0", "kind": "prism_body", "slope": 0.0, "n1": 1.0, "n2": n,
             "vertices": [{"x": apex[0], "y": apex[1]}, {"x": b[0], "y": b[1]}, {"x": c[0], "y": c[1]}],
             "rayOrigin": {"x": src[0], "y": src[1]}, "rayTarget": {"x": p[0], "y": p[1]},
             "bbox": fig.detections[0]["bbox"]}
    truth = {"model": "triangular prism", "n": n, "A_deg": apex_deg, "i_deg": i_deg, "r1_deg": r1, "r2_deg": r2,
             "e_deg": e, "deviation_deg": (i_deg + e - apex_deg) if e is not None else None,
             "min_deviation_deg": 2 * math.degrees(math.asin(n * math.sin(math.radians(apex_deg / 2)))) - apex_deg}
    return fig.save(folder, stem, scene, truth)


def main(out):
    out.mkdir(parents=True, exist_ok=True)
    made = [
        lens_figure(out, 1, "01_convex_lens_beyond_2F", "Convex lens: object beyond 2F", "convex_lens", 10, 30, 6, 20, 740),
        lens_figure(out, 2, "02_convex_lens_at_2F", "Convex lens: object at 2F", "convex_lens", 10, 20, 6, 22, 700),
        lens_figure(out, 3, "03_convex_lens_between_F_2F", "Convex lens: object between F and 2F", "convex_lens", 10, 15, 5.5, 18, 600),
        lens_figure(out, 4, "04_convex_lens_magnifier", "Convex lens as a magnifier: object inside F", "convex_lens", 15, 10, 5, 14, 900),
        lens_figure(out, 5, "05_concave_lens", "Image formation by a concave lens", "concave_lens", 15, 30, 9.5, 16, 820),
        mirror_figure(out, 6, "06_concave_mirror_beyond_C", "Concave mirror: object beyond C", "concave_mirror", 10, 25, 6, 20, 1060),
        mirror_figure(out, 7, "07_concave_mirror_inside_F", "Concave mirror: object between P and F", "concave_mirror", 15, 10, 4.5, 14, 800),
        mirror_figure(out, 8, "08_convex_mirror", "Image formation by a convex mirror", "convex_mirror", 15, 30, 9.5, 16, 760),
        mirror_figure(out, 9, "09_plane_mirror", "Image formation by a plane mirror", "plane_mirror", 0, 20, 6, 20, 700),
        interface_figure(out, 10, "10_refraction_air_glass", "Refraction of light from air into glass", 1.0, 1.5, 45),
        slab_figure(out, 11, "11_glass_slab", "Lateral shift through a parallel glass slab", 1.5, 40, 230, 46),
        prism_figure(out, 12, "12_prism_min_deviation", "Refraction through a prism (minimum deviation)", 1.5, 60, 48.59),
        interface_figure(out, 13, "13_total_internal_reflection", "Total internal reflection: glass to air", 1.5, 1.0, 50),
    ]
    index = [{"file": m["source"], "json": m["source"].replace(".png", ".json"), "title": m["title"],
              "kind": m["scene"]["elements"][0]["kind"]} for m in made]
    (out / "index.json").write_text(json.dumps(index, indent=1), encoding="utf-8")
    print(f"wrote {len(made)} figures to {out}")


if __name__ == "__main__":
    main(Path(sys.argv[1]) if len(sys.argv) > 1 else Path(__file__).resolve().parents[1] / "textbook_diagrams")
