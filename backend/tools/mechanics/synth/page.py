# SPDX-License-Identifier: AGPL-3.0-only
"""One synthetic page: layout + scene + post-processing -> image and exact boxes."""

import random

import numpy as np

from ..common import NAMES
from . import style as S
from . import text as T
from .canvas import Canvas, box_from_ss
from .kit import Kit
from .scenes import ARCHETYPE_OF, SCENES

MIN_VISIBLE = 0.35  # an object hidden more than this is regenerated, never mislabelled
PAD = 2  # px around exact ink, like a careful human box
MIN_SIDE = 6
ATTEMPTS = 24

TITLES = {
    "projectile": [
        "Projectile Motion",
        "Oblique Projection",
        "Horizontal Projection",
        "Projection from a Height",
        "Path of a Projectile",
        "Motion Under Gravity",
    ],
    "pendulum": [
        "Simple Pendulum",
        "Forces on a Pendulum",
        "Pendulum Oscillation",
        "Oscillating Pendulum",
        "Two-Stage Pendulum",
    ],
    "incline_block": [
        "Block on an Inclined Plane",
        "Forces on an Inclined Plane",
        "Object Sliding Down a Slope",
        "Weight Components on an Incline",
        "Rolling Motion on an Incline",
    ],
}
BN_CAPTIONS = {
    "projectile": ["cap_prokkhepon", "cap_anubhumik"],
    "pendulum": ["cap_sorol_dolok"],
    "incline_block": ["cap_dhalu_bostu", "cap_dhalu_ghorshon"],
}
EN_PARAS = [
    "A body is projected with an initial velocity and moves under gravity alone.",
    "The block rests on a rough plane; find the friction and the normal reaction.",
    "A block slides down a rough inclined plane from rest.",
    "Neglect air resistance and take g = 9.8 m/s² for all calculations.",
    "Find the tension in the string at the lowest point of the swing.",
    "The period of the pendulum depends on its length and on g.",
]


class Reject(Exception):
    pass


def _deco_text(kit, runs, centre_img, size, colour, bold=False, family=None):
    """Unlabeled text (title/caption/paragraph) centred at an image-space point."""
    cv, st = kit.cv, kit.st
    rgba = T.render(runs, size, colour, family or st["font"], st["bangla_face"], ss=cv.ss)
    w, h = rgba.width / cv.ss, rgba.height / cv.ss
    x, y = centre_img[0] - w / 2, centre_img[1] - h / 2
    if x < 4 or x + w > cv.W - 4:
        return None
    with cv.element(None) as e:
        e.image(rgba, (x, y))
    box = (x - 4, y - 4, x + w + 4, y + h + 4)
    cv.text_boxes.append(box)
    return box


def layout(kit, archetype, rng):
    """Draw unlabeled page furniture; return the free diagram area (scene coords)."""
    cv, st = kit.cv, kit.st
    W, H = cv.W, cv.H
    top, bottom = 18.0, H - 18.0
    left, right = 24.0, W - 24.0
    bn = st["bangla"]
    title_size = st["label_size"] * rng.uniform(1.05, 1.4)
    if st["look"] in ("textbook", "photo") and rng.random() < 0.45:  # coloured banner
        bh = title_size * 2.0
        col = rng.choice([(30, 70, 140), (40, 110, 160), (120, 60, 140), (200, 120, 40)])
        y0 = top if rng.random() < 0.6 else bottom - bh
        corners = [(left, y0), (right, y0), (right, y0 + bh), (left, y0 + bh)]
        with cv.element(None, background=True) as e:
            e.polygon([cv.T(p) for p in corners], fill=col)
        runs = (
            [(" ", f"bn:{rng.choice(BN_CAPTIONS[archetype])}")]
            if bn and rng.random() < 0.5
            else [(rng.choice(TITLES[archetype]), "b")]
        )
        _deco_text(kit, runs, (W / 2, y0 + bh / 2), title_size, (255, 255, 255))
        if y0 == top:
            top += bh + 16
        else:
            bottom -= bh + 16
    elif rng.random() < 0.55:
        runs = (
            [(" ", f"bn:{rng.choice(BN_CAPTIONS[archetype])}")]
            if bn and rng.random() < 0.5
            else [(rng.choice(TITLES[archetype]), "b")]
        )
        b = _deco_text(
            kit,
            runs,
            (W / 2, top + title_size),
            title_size,
            st["ink"] if rng.random() < 0.7 else (30, 60, 120),
        )
        if b:
            top = b[3] + 14
    if rng.random() < 0.65:  # figure caption
        n = rng.randrange(1, 40)
        if bn and rng.random() < 0.6:
            runs = [
                (" ", "bn:cap_chitro"),
                (f" {n}  ", "r"),
                (" ", f"bn:{rng.choice(BN_CAPTIONS[archetype])}"),
            ]
        else:
            runs = [(f"Fig. {n}", "b"), ("  " + rng.choice(TITLES[archetype]), "r")]
        b = _deco_text(
            kit,
            runs,
            (W / 2, bottom - st["label_size"]),
            st["label_size"] * rng.uniform(0.85, 1.05),
            st["ink"],
        )
        if b:
            bottom = b[1] - 12
    if st["look"] in ("textbook", "photo", "aged") and rng.random() < 0.35:  # book paragraph
        lines = rng.randrange(1, 4)
        size = st["label_size"] * 0.75
        for i in range(lines):
            if bn and rng.random() < 0.6:
                runs = [(" ", f"bn:para_{rng.randrange(1, 7)}")]
            else:
                runs = [(rng.choice(EN_PARAS), "r")]
            b = _deco_text(kit, runs, (W / 2, top + size * 1.2), size, (50, 50, 50))
            if b:
                top = b[3] + 4
        top += 14
    if bottom - top < H * 0.45:
        raise Reject("not enough room for the diagram")
    # Scene coordinates are pre-mirror; the area is symmetric in x so it maps to itself.
    return (left, top, right, bottom)


def render_page(index, scene_key, seed, salt=0):
    archetype = ARCHETYPE_OF[scene_key]
    reasons = []
    for attempt in range(ATTEMPTS):
        rng = random.Random(f"{seed}:{index}:{attempt}" + (f":{salt}" if salt else ""))
        st = S.choose(rng, archetype)
        cv = Canvas(st["width"], st["height"], st["paper"], ss=2, mirror=st["mirror"])
        kit = Kit(cv, st, rng)
        try:
            area = layout(kit, archetype, rng)
            info = SCENES[scene_key](kit, area)
            info["labels_placed"] = kit.flush()
            image, records = cv.finish()
            labelled = [r for r in records if r["cls"] is not None]
            hidden = [r["cls"] for r in labelled if r["visible_fraction"] < MIN_VISIBLE]
            if hidden:
                raise Reject(f"occluded: {hidden}")
            edge = 2 * cv.ss
            cut = [
                r["cls"]
                for r in labelled
                if r["box_ss"][0] < edge
                or r["box_ss"][1] < edge
                or r["box_ss"][2] > cv.W * cv.ss - edge
                or r["box_ss"][3] > cv.H * cv.ss - edge
            ]
            if cut:
                raise Reject(f"touches page edge: {cut}")
            if len(labelled) < 4:
                raise Reject("too few objects")
        except (Reject, ValueError) as exc:
            reasons.append(str(exc))
            continue
        image, post = (
            S.photometric(image, "clean" if st["look"] == "clean" else st["look"], rng)
            if st["look"] != "photo"
            else (image, {})
        )
        M = None
        if st["look"] == "photo":
            image, M = S.apply_photo(image, rng)
            image, post = S.photometric(image, "photo", rng)
        W, H = image.size
        boxes = []
        for r in labelled:
            if M is None:
                box = box_from_ss(r["box_ss"], cv.ss, W, H)
            else:
                box = S.warp_box(S.hull_points(r["mask_ss"], r["box_ss"], cv.ss), M)
            box = finalise(box, W, H, r["cls"])
            boxes.append(
                dict(
                    cls=r["cls"],
                    class_id=NAMES.index(r["cls"]),
                    bbox_xyxy=box,
                    visible_fraction=round(r["visible_fraction"], 3),
                    **{k: v for k, v in r["meta"].items()},
                )
            )
        return (
            image,
            boxes,
            dict(
                scene=scene_key,
                attempt=attempt,
                style={k: v for k, v in st.items() if k not in ("paper",)},
                paper=list(st["paper"]),
                post=post,
                homography=M.tolist() if M is not None else None,
                **info,
            ),
        )
    raise RuntimeError(
        f"Could not render {scene_key} #{index} after {ATTEMPTS} attempts: {reasons}"
    )


# Minimum box thickness as a fraction of the image side, measured from the 60 reference
# CVAT annotations (their annotators box thin strokes generously). Matching their
# convention matters: on thin objects a few pixels decide IoU >= 0.5.
MIN_FRACTION = {
    "floor": 0.012,
    "ceiling": 0.024,
    "ground_hatch": 0.028,
    "axis": 0.016,
    "dimension_line": 0.028,
    "angle_mark": 0.024,
    "pivot": 0.024,
    "rope": 0.012,
    "arrow_force": 0.02,
    "arrow_velocity": 0.02,
    "trajectory_arc": 0.02,
}
CLASS_PAD = {"text_label": 5, "pivot": 4}


def finalise(box, W, H, cls=None):
    x0, y0, x1, y1 = box
    pad = CLASS_PAD.get(cls, PAD)
    x0, y0, x1, y1 = x0 - pad, y0 - pad, x1 + pad, y1 + pad
    frac = MIN_FRACTION.get(cls, 0)
    if x1 - x0 < frac * W:
        c = (x0 + x1) / 2
        x0, x1 = c - frac * W / 2, c + frac * W / 2
    if y1 - y0 < frac * H:
        c = (y0 + y1) / 2
        y0, y1 = c - frac * H / 2, c + frac * H / 2
    if x1 - x0 < MIN_SIDE:
        c = (x0 + x1) / 2
        x0, x1 = c - MIN_SIDE / 2, c + MIN_SIDE / 2
    if y1 - y0 < MIN_SIDE:
        c = (y0 + y1) / 2
        y0, y1 = c - MIN_SIDE / 2, c + MIN_SIDE / 2
    x0, y0 = max(0.0, x0), max(0.0, y0)
    x1, y1 = min(float(W), x1), min(float(H), y1)
    return [round(x0, 2), round(y0, 2), round(x1, 2), round(y1, 2)]
