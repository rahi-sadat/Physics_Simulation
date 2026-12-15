# SPDX-License-Identifier: AGPL-3.0-only
"""SAM 2 body cut-outs: the object that moves, without the lines drawn onto it.

A detector box gives where a body is; SAM 2 gives its outline from the picture
itself (fills, photographed paper, soft rims), where the classical cut-outs in
sprites.py and outlines.py only see dark ink. SAM's raw candidates on line art
often take the string, a force or velocity arrow, or the support line along with
the body. Those must stay printed on the page while the body moves, so every
candidate is cleaned before it is chosen:

* An opening sized to the body removes everything thinner than it: strings,
  arrow shafts, support and hatching lines. Only the piece under the detection's
  centre is kept, so a detached arrowhead goes too.
* A support line (an incline or floor the body rests on) and everything beyond
  it stay on the page: SAM often takes the stretch of line under a body, and
  closing the body would then fill the strip between its wheels and the line.
* A block keeps its own rectangle (its corners, which an opening rounds), plus
  solid parts joined to it along an edge (a cart's bumper or cab). A ball or bob
  keeps its disc.

The candidate that agrees best with the detection and is solid is used. When SAM
is unavailable, switched off (MECHANICS_SAM=0) or offers no acceptable body, the
caller falls back to the classical cut-outs: everything still works without it.

The SAM 2 worker process is shared with optics (one model in memory).
"""

import base64
from collections import OrderedDict
import hashlib
import os
import threading

import cv2
import numpy as np

ROUND = {"ball", "bob"}
BODIES = {"ball", "bob", "block", "cart"}
# Thresholds a cleaned candidate must pass to replace the classical cut-out.
MIN_BOX_IOU = 0.5
MIN_SOLIDITY = 0.85
MIN_EDGE_SUPPORT = 0.75
# Box sizes of surroundings SAM sees on each side of a body.
CONTEXT = 0.5

_cache = OrderedDict()
_cache_lock = threading.Lock()


def enabled():
    return os.environ.get("MECHANICS_SAM", "1") != "0"


def _client():
    from ..optics.segmentation import SAM

    return SAM


def _decode(item, shape):
    crop = cv2.imdecode(np.frombuffer(base64.b64decode(item["png"]), np.uint8), cv2.IMREAD_GRAYSCALE)
    if crop is None:
        return None
    x0, y0, x1, y1 = item["bbox"]
    full = np.zeros(shape, bool)
    h, w = shape
    crop = crop[: max(0, min(h, y1 + 1) - y0), : max(0, min(w, x1 + 1) - x0)] > 0
    full[y0 : y0 + crop.shape[0], x0 : x0 + crop.shape[1]] = crop
    return full


def _expand(bbox, shape, fraction):
    x0, y0, x1, y1 = bbox
    h, w = shape
    dx, dy = fraction * (x1 - x0), fraction * (y1 - y0)
    return [max(0.0, x0 - dx), max(0.0, y0 - dy), min(w - 1.0, x1 + dx), min(h - 1.0, y1 + dy)]


def _fill_holes(mask):
    contours, _ = cv2.findContours(mask.astype(np.uint8), cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_NONE)
    out = np.zeros(mask.shape, np.uint8)
    cv2.drawContours(out, contours, -1, 1, -1)
    return out > 0


def _supports(mask, bbox, lines):
    """Where each support line runs, and everything beyond it, in a local window.

    The line's stroke width is measured where the raw SAM mask took it. The
    region is removed from the cleaned body only, after its outline is closed, so
    a wheel resting on the line keeps its rim. `lines` are ((x0, y0), (x1, y1))
    in the mask's own coordinates. A line that runs through the body (a block
    sunk into its slope) is left alone.
    """
    drop = np.zeros(mask.shape, bool)
    x0, y0, x1, y1 = bbox
    side = min(x1 - x0, y1 - y0)
    c = np.array([(x0 + x1) / 2, (y0 + y1) / 2])
    h, w = mask.shape
    yy, xx = np.mgrid[0:h, 0:w]
    for a, b in lines:
        a, b = np.asarray(a, float), np.asarray(b, float)
        length = float(np.linalg.norm(b - a))
        if length < 4:
            continue
        u = (b - a) / length
        n = np.array([-u[1], u[0]])
        t = (xx - a[0]) * u[0] + (yy - a[1]) * u[1]
        d = (xx - a[0]) * n[0] + (yy - a[1]) * n[1]
        sign = 1.0 if float((c - a) @ n) >= 0 else -1.0
        clearance = sign * float((c - a) @ n)
        along = (t >= -2) & (t <= length + 2)
        near = mask & along & (np.abs(d) <= 8)
        if not near.any():
            continue
        # Stroke thickness of the line where the mask has taken it.
        thickness = near.sum() / max(1, len(np.unique(np.rint(t[near]))))
        band = min(0.25 * side, 0.5 * thickness + 2.5)
        if clearance <= band + 0.15 * side:
            continue
        drop |= along & (sign * d <= band)
    return drop


def _attachments(mask, main, radius, r):
    """Solid parts of the filled mask outside the body's rectangle that join it
    along an edge: a cart's bumper or cab. Strokes vanish under a small opening;
    an arrowhead that only touches the body with its tip has no edge contact."""
    r2 = max(2, int(round(0.15 * radius)))
    if r2 >= r:
        return main
    disc = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (2 * r2 + 1, 2 * r2 + 1))
    fine = cv2.morphologyEx(mask.astype(np.uint8), cv2.MORPH_OPEN, disc) > 0
    rest = (fine & ~main).astype(np.uint8)
    count, labels, stats, _ = cv2.connectedComponentsWithStats(rest, connectivity=8)
    if count <= 1:
        return main
    rim = cv2.dilate(main.astype(np.uint8), np.ones((3, 3), np.uint8)) > 0
    limit = 0.5 * main.sum()
    out = main.copy()
    for i in range(1, count):
        if stats[i, cv2.CC_STAT_AREA] > limit:
            continue
        x, y, w, h = stats[i, :4]
        part = labels[y : y + h, x : x + w] == i
        contact = int((part & rim[y : y + h, x : x + w]).sum())
        if not contact:
            continue
        width = 2.0 * float(cv2.distanceTransform(np.pad(part, 1).astype(np.uint8), cv2.DIST_L2, 3).max())
        # A real part survived the opening, so it is at least the disc wide; a
        # sliver of the body just outside its rectangle is not one.
        if width < 2 * r2 or contact < 0.6 * width:
            continue
        piece = np.zeros(mask.shape, np.uint8)
        piece[y : y + h, x : x + w] = part
        out |= (cv2.dilate(piece, disc) > 0) & mask
    return out


def clean(mask, bbox, kind, lines=()):
    """The compact body inside one SAM candidate, or None.

    Strokes (strings, arrow shafts, support lines) are thinner than the body and
    vanish under an opening with a disc of about a third of the body's inscribed
    radius; the piece under the detection is the body. Lines drawn across the body
    (a wheel's spokes, arrows from its centre) can split SAM's mask into pieces; a
    stroke-sized closing joins them first.
    """
    x0, y0, x1, y1 = bbox
    c = max(2, int(round(0.04 * min(x1 - x0, y1 - y0))))
    # Work in the region of the candidate and the detection, not the whole page.
    ys, xs = np.nonzero(mask)
    if len(xs) < 12:
        return None
    h, w = mask.shape
    X = int(max(0, min(xs.min(), np.floor(x0)) - c - 3))
    Y = int(max(0, min(ys.min(), np.floor(y0)) - c - 3))
    Z = int(min(w, max(xs.max() + 1, np.ceil(x1) + 1) + c + 3))
    V = int(min(h, max(ys.max() + 1, np.ceil(y1) + 1) + c + 3))
    box = [x0 - X, y0 - Y, x1 - X, y1 - Y]
    local = _clean(mask[Y:V, X:Z], box, kind, c)
    if local is not None and lines:
        shifted = [((a[0] - X, a[1] - Y), (b[0] - X, b[1] - Y)) for a, b in lines]
        local = local & ~_supports(mask[Y:V, X:Z], box, shifted)
        if local.sum() < 12:
            return None
    if local is None:
        return None
    full = np.zeros(mask.shape, bool)
    full[Y:V, X:Z] = local
    return full


def _clean(mask, bbox, kind, c):
    joint = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (2 * c + 1, 2 * c + 1))
    mask = _fill_holes(cv2.morphologyEx(mask.astype(np.uint8), cv2.MORPH_CLOSE, joint) > 0)
    if mask.sum() < 12:
        return None
    radius = float(cv2.distanceTransform(mask.astype(np.uint8), cv2.DIST_L2, 5).max())
    r = max(2, int(round(0.35 * radius)))
    disc = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (2 * r + 1, 2 * r + 1))
    core = cv2.morphologyEx(mask.astype(np.uint8), cv2.MORPH_OPEN, disc)
    count, labels, stats, _ = cv2.connectedComponentsWithStats(core, connectivity=8)
    if count <= 1:
        return None
    x0, y0, x1, y1 = (int(round(v)) for v in bbox)
    inside = labels[max(0, y0) : y1 + 1, max(0, x0) : x1 + 1]
    counts = np.bincount(inside.ravel(), minlength=count)
    counts[0] = 0
    if not counts.any():
        return None
    # The body is the piece that fills the detection, preferring its centre.
    cx, cy = (x0 + x1) // 2, (y0 + y1) // 2
    centre = labels[min(max(cy, 0), labels.shape[0] - 1), min(max(cx, 0), labels.shape[1] - 1)]
    best = int(centre) if centre and counts[centre] >= 0.5 * counts.max() else int(np.argmax(counts))
    body = labels == best
    if kind in ROUND:
        return body
    # A block or cart: its own rectangle, measured from the stroke-free core,
    # restores the corners the opening rounded; nothing outside it is kept.
    contours, _ = cv2.findContours(body.astype(np.uint8), cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_NONE)
    (rx, ry), (rw, rh), angle = cv2.minAreaRect(max(contours, key=cv2.contourArea))
    rect = np.zeros(mask.shape, np.uint8)
    corners = cv2.boxPoints(((rx, ry), (rw + 2, rh + 2), angle))
    cv2.fillPoly(rect, [np.rint(corners).astype(np.int32)], 1)
    return _attachments(mask, mask & (rect > 0), radius, r)


def quality(body, bbox):
    """How well a cleaned candidate matches the detection: (box IoU, solidity)."""
    ys, xs = np.nonzero(body)
    if not len(xs):
        return 0.0, 0.0
    a = [xs.min(), ys.min(), xs.max() + 1, ys.max() + 1]
    b = bbox
    iw = max(0.0, min(a[2], b[2]) - max(a[0], b[0]))
    ih = max(0.0, min(a[3], b[3]) - max(a[1], b[1]))
    inter = iw * ih
    union = (a[2] - a[0]) * (a[3] - a[1]) + (b[2] - b[0]) * (b[3] - b[1]) - inter
    contours, _ = cv2.findContours(body.astype(np.uint8), cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_NONE)
    hull = cv2.contourArea(cv2.convexHull(np.vstack(contours)))
    solidity = float(body.sum()) / max(1.0, hull)
    return inter / max(1.0, union), min(1.0, solidity)


def edges(image, bbox):
    """Image edges (ink outlines, fill boundaries) around a body, 2 px tolerant.

    Returns (edge mask over the body's crop window, window)."""
    X, Y, Z, V = window(bbox, image.shape[:2])
    gray = cv2.cvtColor(image[Y:V, X:Z], cv2.COLOR_BGR2GRAY) if image.ndim == 3 else image[Y:V, X:Z]
    gray = cv2.GaussianBlur(gray, (3, 3), 0)
    median = float(np.median(gray))
    found = cv2.Canny(gray, max(8.0, 0.33 * median), max(24.0, min(255.0, 0.66 * median + 20)))
    return cv2.dilate(found, np.ones((5, 5), np.uint8)) > 0, (X, Y, Z, V)


def edge_support(body, edge_map):
    """Share of a body mask's outline that lies on an image edge.

    A body's outline is its printed outline or the edge of its fill; a candidate
    that strays into blank paper (SAM taking the paper around a body in a loose
    box) has an outline with nothing drawn under it.
    """
    found, (X, Y, Z, V) = edge_map
    local = body[Y:V, X:Z].astype(np.uint8)
    contours, _ = cv2.findContours(local, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_NONE)
    if not contours or body.sum() != local.sum():
        return 0.0  # empty, or running out of the window SAM saw
    points = np.vstack(contours).reshape(-1, 2)
    return float(found[points[:, 1], points[:, 0]].mean())


def pick(candidates, bbox, kind, edge_map=None, lines=()):
    """The best cleaned candidate as (mask, box IoU, solidity, edge support), or None."""
    best = None
    for mask, score in candidates:
        body = clean(mask, bbox, kind, lines)
        if body is None:
            continue
        iou, solidity = quality(body, bbox)
        support = edge_support(body, edge_map) if edge_map is not None else 1.0
        if iou < MIN_BOX_IOU or solidity < MIN_SOLIDITY or support < MIN_EDGE_SUPPORT:
            continue
        rank = support * solidity * (0.5 + 0.5 * iou) + 0.05 * score
        if best is None or rank > best[0]:
            best = (rank, body, iou, solidity, support)
    return None if best is None else best[1:]


def outline(body, shape, rim=1):
    """(bbox, polygon) of a body mask, grown by `rim` px to keep its soft edge."""
    if rim:
        body = cv2.dilate(body.astype(np.uint8), np.ones((3, 3), np.uint8), iterations=rim) > 0
    contours, _ = cv2.findContours(body.astype(np.uint8), cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_NONE)
    if not contours:
        return None
    polygon = cv2.approxPolyDP(max(contours, key=cv2.contourArea), 0.8, True).reshape(-1, 2).astype(float)
    if len(polygon) < 3:
        return None
    h, w = shape
    box = [
        float(max(0, polygon[:, 0].min())),
        float(max(0, polygon[:, 1].min())),
        float(min(w, polygon[:, 0].max() + 1)),
        float(min(h, polygon[:, 1].max() + 1)),
    ]
    return box, polygon.tolist()


def _key(image, detections, lines=()):
    digest = hashlib.sha1(np.ascontiguousarray(image).tobytes()).hexdigest()
    return (
        digest,
        tuple((d.type, tuple(round(v, 1) for v in d.bbox)) for d in detections),
        tuple(tuple(round(float(v), 1) for p in line for v in p) for line in lines),
    )


def window(bbox, shape, context=CONTEXT):
    """The crop SAM sees for one body: its box plus `context` box sizes around it."""
    x0, y0, x1, y1 = bbox
    side = max(x1 - x0, y1 - y0, 16.0)
    h, w = shape
    return (
        int(max(0, np.floor(x0 - context * side))),
        int(max(0, np.floor(y0 - context * side))),
        int(min(w, np.ceil(x1 + context * side))),
        int(min(h, np.ceil(y1 + context * side))),
    )


def candidates(image, detections):
    """{detection id: [(mask, score), ...]}, or None when SAM is unavailable.

    SAM predicts a mask on a 256-cell grid over its whole input. Over a full page a
    small ball spans a few cells, its edge is coarse and an arrow joining it bulges
    into it, so each body is segmented in its own crop (the body and its
    surroundings), which SAM enlarges to its input size.
    """
    shape = image.shape[:2]
    out = {}
    for d in detections:
        X, Y, Z, V = window(d.bbox, shape)
        box = _expand(d.bbox, shape, 0.1)
        prompt = {"id": d.id, "box": [box[0] - X, box[1] - Y, box[2] - X, box[3] - Y], "all": True}
        reply = _client().masks(np.ascontiguousarray(image[Y:V, X:Z]), [prompt])
        if reply is None:
            return None
        masks = []
        for item in (reply.get(d.id) or {}).get("candidates") or []:
            local = _decode(item, (V - Y, Z - X))
            if local is not None:
                full = np.zeros(shape, bool)
                full[Y:V, X:Z] = local
                masks.append((full, float(item["score"])))
        out[d.id] = masks
    return out


def body_outlines(image, detections, lines=()):
    """{detection id: {"bbox", "polygon", "box_iou", "solidity"}} for the bodies SAM cut
    out cleanly. Empty when SAM is off or unavailable; bodies it misses are absent.
    `lines` are the support lines ((x0, y0), (x1, y1)) that stay on the page."""
    bodies = [d for d in detections if d.type in BODIES]
    if not bodies or not enabled():
        return {}
    lines = tuple(lines)
    key = _key(image, bodies, lines)
    with _cache_lock:
        if key in _cache:
            _cache.move_to_end(key)
            return _cache[key]
    found = candidates(image, bodies)
    result = {}
    for d in bodies if found else ():
        picked = pick(found.get(d.id, []), d.bbox, d.type, edges(image, d.bbox), lines)
        if picked is None:
            continue
        body, iou, solidity, support = picked
        shape = outline(body, image.shape[:2])
        if shape:
            result[d.id] = dict(bbox=shape[0], polygon=shape[1], box_iou=iou,
                                solidity=solidity, edge_support=support)
    if found is not None:  # an unavailable worker is not cached: it may start later
        with _cache_lock:
            _cache[key] = result
            while len(_cache) > 8:
                _cache.popitem(last=False)
    return result
