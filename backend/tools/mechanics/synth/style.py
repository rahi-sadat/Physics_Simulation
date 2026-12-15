# SPDX-License-Identifier: AGPL-3.0-only
"""Page looks seen in the reference set, and pixel/geometry post-processing.

Photometric effects never move pixels. The photo look applies one homography to
the page; every annotation box is recomputed by mapping the convex hull of that
element's exact supersampled ink through the same homography.
"""

import io
import math

import cv2
import numpy as np
from PIL import Image, ImageFilter

from .text import available_families

LOOKS = ("clean", "textbook", "aged", "scan", "photo")
LOOK_WEIGHTS = (0.34, 0.20, 0.14, 0.12, 0.20)
SIZES = ((1216, 832), (1280, 896), (1448, 1086), (1536, 1024), (1344, 1008), (1200, 1200))

BODY_COLOURS = [
    (226, 140, 60),
    (90, 150, 220),
    (200, 80, 70),
    (120, 170, 90),
    (170, 120, 200),
    (205, 170, 110),
    (80, 110, 160),
    (230, 190, 70),
    (150, 150, 150),
    (110, 190, 200),
]
ARROW_COLOURS = [
    (200, 30, 30),
    (30, 90, 200),
    (20, 140, 60),
    (120, 40, 170),
    (230, 120, 20),
    (20, 20, 20),
]
PAPERS = {
    "clean": [(255, 255, 255), (252, 251, 247), (248, 249, 252), (255, 253, 244)],
    "textbook": [
        (246, 249, 253),
        (253, 251, 244),
        (244, 250, 246),
        (250, 246, 252),
        (255, 255, 255),
    ],
    "aged": [(236, 214, 172), (229, 205, 160), (240, 224, 190), (222, 196, 150)],
}


def choose(rng, archetype):
    look = rng.choices(LOOKS, LOOK_WEIGHTS)[0]
    w, h = rng.choice(SIZES)
    if archetype == "pendulum" and rng.random() < 0.35:
        w, h = min(w, h), max(w, h)  # portrait pendulums, as in the reference set
    colored = (
        look in ("textbook", "photo")
        and rng.random() < 0.8
        or look == "clean"
        and rng.random() < 0.45
    )
    paper_key = (
        "aged" if look == "aged" else "textbook" if look in ("textbook", "photo") else "clean"
    )
    ink = (20, 20, 20) if look != "aged" else rng.choice([(40, 28, 18), (25, 20, 15), (60, 40, 25)])
    scale = (w * h / (1300 * 950)) ** 0.5
    return dict(
        look=look,
        width=w,
        height=h,
        mirror=rng.random() < 0.3,
        colored=colored,
        paper=rng.choice(PAPERS[paper_key]),
        ink=ink,
        lw=rng.uniform(2.0, 4.6) * scale,
        thin=rng.uniform(1.3, 2.4) * scale,
        font=rng.choice(available_families()),
        bangla_face=rng.choice(("noto", "nirmala", "siyam")),
        label_size=rng.uniform(30, 48) * scale,
        bangla=rng.random() < 0.22,
        boxed_labels=rng.random() < 0.3,
        label_colour=ink
        if not colored or rng.random() < 0.6
        else rng.choice([(150, 30, 30), (30, 60, 140)]),
        body=rng.choice(BODY_COLOURS) if colored else None,
        arrow_force=rng.choice(ARROW_COLOURS) if colored else ink,
        arrow_velocity=rng.choice(ARROW_COLOURS) if colored else ink,
        dash=(rng.uniform(6, 11) * scale, rng.uniform(4, 7) * scale),
        head="filled" if rng.random() < 0.75 else "open",
        scale=scale,
    )


def _jpeg(image, rng):
    buf = io.BytesIO()
    q = rng.randrange(72, 95)
    image.save(buf, "JPEG", quality=q)
    buf.seek(0)
    with Image.open(buf) as decoded:
        return decoded.convert("RGB"), q


def paper_texture(w, h, rng, strength):
    """Multiplicative low-frequency paper mottling + stains (values ~0.75..1.0)."""
    g = np.random.default_rng(rng.randrange(1 << 30))
    small = g.normal(0, 1, (max(2, h // 64), max(2, w // 64)))
    low = cv2.resize(small, (w, h), interpolation=cv2.INTER_CUBIC)
    fine = g.normal(0, 1, (h, w)) * 0.25
    tex = 1 - strength * (0.5 + 0.18 * low + 0.04 * fine).clip(0, 1)
    for _ in range(rng.randrange(0, 4)):  # coffee/foxing stains
        cx, cy, r = rng.uniform(0, w), rng.uniform(0, h), rng.uniform(20, 120)
        yy, xx = np.ogrid[:h, :w]
        d = np.sqrt((xx - cx) ** 2 + (yy - cy) ** 2) / r
        tex *= 1 - 0.10 * np.exp(-((d - 1) ** 2) * 6)
    yy, xx = np.ogrid[:h, :w]
    edge = np.minimum(np.minimum(xx, w - xx), np.minimum(yy, h - yy)) / (0.12 * min(w, h))
    tex *= 0.86 + 0.14 * np.clip(edge, 0, 1)
    return tex[..., None]


def photometric(image, look, rng):
    """Pixel-only degradations (no geometry change)."""
    info = {}
    arr = np.asarray(image, np.float32)
    h, w = arr.shape[:2]
    if look == "aged":
        arr *= paper_texture(w, h, rng, rng.uniform(0.12, 0.22))
        info["paper_texture"] = True
    if look in ("scan", "aged", "photo"):
        blur = rng.uniform(0.2, 0.9)
        arr = cv2.GaussianBlur(arr, (0, 0), blur)
        arr += np.random.default_rng(rng.randrange(1 << 30)).normal(
            0, rng.uniform(1.5, 5), arr.shape[:2]
        )[..., None]
        contrast = rng.uniform(0.82, 1.0)
        arr = 255 - (255 - arr) * contrast
        illum = rng.uniform(0, 18) * np.linspace(0, 1, w)[None, :, None]
        arr -= illum if rng.random() < 0.5 else illum[:, ::-1]
        info.update(blur=blur, contrast=contrast)
    image = Image.fromarray(np.uint8(np.clip(arr, 0, 255)))
    if look in ("scan", "aged", "photo") or rng.random() < 0.3:
        image, info["jpeg_quality"] = _jpeg(image, rng)
    return image, info


def photo_homography(w, h, rng):
    """Page -> photo frame. Output frame keeps the page fully visible."""
    margin = rng.uniform(0.03, 0.10)
    jitter = rng.uniform(0.02, 0.07)
    W, H = w, h
    src = np.float32([[0, 0], [w, 0], [w, h], [0, h]])
    cx, cy = W / 2, H / 2
    angle = math.radians(rng.uniform(-6, 6))
    s = 1 - 2 * margin - jitter
    dst = []
    for x, y in src:
        x, y = (x - w / 2) * s, (y - h / 2) * s
        x, y = x * math.cos(angle) - y * math.sin(angle), x * math.sin(angle) + y * math.cos(angle)
        dst.append(
            [cx + x + rng.uniform(-jitter, jitter) * W, cy + y + rng.uniform(-jitter, jitter) * H]
        )
    dst = np.float32(dst)
    dst[:, 0] = dst[:, 0].clip(4, W - 4)
    dst[:, 1] = dst[:, 1].clip(4, H - 4)
    return cv2.getPerspectiveTransform(src, dst), (W, H)


def photo_background(W, H, rng):
    g = np.random.default_rng(rng.randrange(1 << 30))
    kind = rng.choice(["desk", "dark", "book"])
    if kind == "desk":
        base = np.array(rng.choice([(150, 110, 75), (120, 90, 60), (180, 150, 115)]), np.float32)
        grain = cv2.resize(g.normal(0, 1, (H // 8 + 1, 3)), (W, H), interpolation=cv2.INTER_CUBIC)
        bg = base[None, None] * (1 + 0.08 * grain[..., None])
    elif kind == "dark":
        bg = np.full((H, W, 3), rng.uniform(40, 80), np.float32)
    else:  # neighbouring pages of an open book
        bg = np.full((H, W, 3), 0, np.float32) + np.array([235, 232, 225], np.float32)
        gutter = np.exp(-(((np.arange(W) - rng.uniform(0, W)) / (0.04 * W)) ** 2))[None, :, None]
        bg *= 1 - 0.35 * gutter
    bg += g.normal(0, 2, (H, W, 1))
    return np.clip(bg, 0, 255)


def apply_photo(page, rng):
    w, h = page.size
    M, (W, H) = photo_homography(w, h, rng)
    bg = photo_background(W, H, rng)
    warped = cv2.warpPerspective(np.asarray(page, np.float32), M, (W, H), flags=cv2.INTER_LINEAR)
    cover = cv2.warpPerspective(np.ones((h, w), np.float32), M, (W, H), flags=cv2.INTER_LINEAR)[
        ..., None
    ]
    out = warped * cover + bg * (1 - cover)
    # Soft page shadow and uneven lighting.
    yy, xx = np.mgrid[:H, :W].astype(np.float32)
    lx, ly = rng.uniform(0, W), rng.uniform(0, H)
    light = 1 - rng.uniform(0.05, 0.25) * (np.hypot(xx - lx, yy - ly) / np.hypot(W, H))
    out *= light[..., None]
    return Image.fromarray(np.uint8(np.clip(out, 0, 255))), M


def warp_box(points_xy, M):
    """Bounding box of points after a homography."""
    pts = np.asarray(points_xy, np.float64).reshape(-1, 1, 2)
    out = cv2.perspectiveTransform(pts, M).reshape(-1, 2)
    return [
        float(out[:, 0].min()),
        float(out[:, 1].min()),
        float(out[:, 0].max()),
        float(out[:, 1].max()),
    ]


def hull_points(mask_ss, box_ss, ss):
    """1x-space corners of the convex hull of an element's supersampled ink pixels."""
    ys, xs = np.nonzero(mask_ss)
    pts = np.column_stack([xs + box_ss[0], ys + box_ss[1]]).astype(np.int32)
    hull = cv2.convexHull(pts).reshape(-1, 2).astype(np.float64)
    corners = np.concatenate([hull + [dx, dy] for dx in (0, 1) for dy in (0, 1)])
    return corners / ss


def soften(image, rng):
    if rng.random() < 0.15:
        image = image.filter(ImageFilter.GaussianBlur(rng.uniform(0.3, 0.6)))
    return image
