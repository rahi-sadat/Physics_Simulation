# SPDX-License-Identifier: AGPL-3.0-only
"""Always reach a simulation: complete a scene with visible, assumed parts.

The owner's rule for mechanics: every upload must end in a running simulation.
When recognition misses a component or a value, the closest supported template
is completed with *assumed* parts (an assumed pivot and rod, spring and support,
incline, floor, pulley, rope or second body) and assumed values. Nothing here
claims a measurement: every constructed object id starts with ``assumed_`` (or is
an ``assumed`` Value), every step adds a warning that the UI lists, and the
result stays ``partial``. A strict mode (``always_simulate: False``) keeps the
old unsupported results for evaluation.
"""

import copy
import math

from .associate import distance
from .defaults import assumed
from .validate import _assume_floor, _assume_pivot, incline_of, violations, warning

ROUND = {"ball", "bob"}
NEEDED = {
    "projectile": 1,
    "incline_block": 1,
    "pendulum": 1,
    "spring_mass": 1,
    "atwood": 2,
    "table_pulley": 2,
    "incline_pulley": 2,
    "collision_1d": 2,
}
ORDER = list(NEEDED)


def _prior(name):
    return assumed(name)


def _axis(scene, id_, point):
    scene["annotations"].append(dict(id=id_, type="axis", geometry=dict(points=[list(point)])))


def _unique(scene, prefix):
    ids = {
        o["id"]
        for group in ("bodies", "surfaces", "links", "pulleys", "forces", "annotations")
        for o in scene[group]
    }
    n = 1
    while f"{prefix}{n}" in ids:
        n += 1
    return f"{prefix}{n}"


def _size(body):
    return body["bbox"][2] - body["bbox"][0], body["bbox"][3] - body["bbox"][1]


def _link(id_, kind, a_ref, a_point, b_ref, b_point, polyline):
    return dict(
        id=id_,
        type=kind,
        a=dict(ref=a_ref, point=list(a_point)),
        b=dict(ref=b_ref, point=list(b_point)),
        polyline=[list(p) for p in polyline],
        length_m=None,
        k=_prior("spring_constant") if kind == "spring" else None,
        rest_length_m=_prior("spring_rest_length") if kind == "spring" else None,
        coils=10 if kind == "spring" else None,
        damping=_prior("damping") if kind == "spring" else None,
    )


def cues(scene):
    """Evidence for each template from everything measured, attached or not."""
    count = {}

    def add(key, n=1):
        count[key] = count.get(key, 0) + n

    for b in scene["bodies"]:
        add(b["type"])
    for link in scene["links"]:
        add(link["type"])
    for sf in scene["surfaces"]:
        add(sf["type"])
    add("pulley", len(scene["pulleys"]))
    for a in scene["annotations"]:
        if a["type"].startswith("unresolved_"):
            add(a["type"][len("unresolved_") :])
        if a["id"] == "pivot":
            add("pivot")
        if a["id"].startswith("trajectory"):
            add("trajectory")
        if a["id"].startswith("velocity"):
            add("velocity")
    n = len(scene["bodies"])
    c = count.get
    return {
        "pendulum": 3 * c("bob", 0) + 2 * (c("rod", 0) + c("rope", 0)) + 2 * c("pivot", 0),
        "spring_mass": 5 * c("spring", 0) + c("wall", 0),
        "projectile": 3 * c("ball", 0) + 3 * c("trajectory", 0) + 0.5 * c("velocity", 0),
        "incline_block": (3 * c("incline", 0) if n <= 1 else c("incline", 0)),
        "incline_pulley": 2 * c("incline", 0) + 2 * c("pulley", 0) if n >= 2 else 0,
        "atwood": 3 * c("pulley", 0) + c("rope", 0) - c("incline", 0),
        "table_pulley": 3 * c("pulley", 0) + c("rope", 0) + 0.5 * c("floor", 0) - c("incline", 0),
        "collision_1d": (2 + c("cart", 0) + 0.5 * c("velocity", 0)) if n >= 2 else 0,
    }


def candidates(scene, hypotheses):
    """Templates to try, best first: evidence cues minus failed requirements."""
    rows = {r["archetype"]: r for r in hypotheses}
    score = cues(scene)
    n = len(scene["bodies"])

    def rank(kind):
        row = rows.get(kind, {})
        penalty = 3 * len(row.get("conflicting", [])) + len(row.get("missing", []))
        body_fit = -2 * abs(NEEDED[kind] - n) if n else 0
        return -(2 * score[kind] - penalty + body_fit), ORDER.index(kind)

    order = sorted(NEEDED, key=rank)
    # A pulley above two masses, with one touching a measured incline, provides
    # stronger evidence than individual rope segments mislabelled as rods.
    if n == 2 and scene["pulleys"] and incline_of(scene):
        order.remove("incline_pulley")
        order.insert(0, "incline_pulley")
    if not n and not any(score.values()):
        # Nothing measured: the simplest honest motion is a body falling freely.
        order.remove("projectile")
        order.insert(0, "projectile")
    return order


def _keep_bodies(scene, needed):
    """Keep the largest bodies the template uses; add assumed ones if too few."""
    bodies = sorted(scene["bodies"], key=lambda b: -(_size(b)[0] * _size(b)[1]))
    keep, drop = bodies[:needed], bodies[needed:]
    dropped = {b["id"] for b in drop}
    if dropped:
        dropped.update(f["id"] for f in scene["forces"] if f["body"] in dropped)
        scene["bodies"] = [b for b in scene["bodies"] if b["id"] not in dropped]
        scene["links"] = [
            link
            for link in scene["links"]
            if link["a"]["ref"] not in dropped and link["b"]["ref"] not in dropped
        ]
        scene["forces"] = [f for f in scene["forces"] if f["body"] not in dropped]
        for b in drop:
            scene["annotations"].append(
                dict(
                    id=_unique(scene, "ignored_body_"), type="label", geometry=dict(bbox=b["bbox"])
                )
            )
        _prune(scene, dropped)
        warning(scene, "extra_body_ignored")
    width, height = scene["image"]["width"], scene["image"]["height"]
    while len(scene["bodies"]) < needed:
        if scene["bodies"]:
            ref = scene["bodies"][-1]
            w, h = _size(ref)
            cx = ref["anchor"][0] + 3 * w
            if cx + w / 2 > width - 5:
                cx = ref["anchor"][0] - 3 * w
            cy = ref["anchor"][1]
        else:
            w = h = max(24.0, min(width, height) * 0.08)
            cx, cy = width * 0.35, height * 0.45
        scene["bodies"].append(_new_body(scene, cx, cy, w, h))
        warning(scene, "body_assumed", scene["bodies"][-1]["id"])
    return scene["bodies"]


def _new_body(scene, cx, cy, w, h):
    zero = dict(number=0.0, unit="m", status="assumed", source="prior", confidence=0.0)
    still = dict(number=0.0, unit="m/s", status="assumed", source="prior", confidence=0.0)
    return dict(
        id=_unique(scene, "assumed_body_"),
        type="block",
        bbox=[cx - w / 2, cy - h / 2, cx + w / 2, cy + h / 2],
        mask=[
            [cx - w / 2, cy - h / 2],
            [cx + w / 2, cy - h / 2],
            [cx + w / 2, cy + h / 2],
            [cx - w / 2, cy + h / 2],
        ],
        anchor=[cx, cy],
        label_ids=[],
        mass=_prior("mass"),
        radius_m=None,
        on_surface=None,
        initial=dict(
            position=dict(x=dict(zero), y=dict(zero)),
            velocity=dict(x=dict(still), y=dict(still)),
        ),
    )


def _prune(scene, removed):
    """Drop every reference to objects set aside, so the scene stays consistent."""
    if not removed:
        return
    scene["warnings"] = [w for w in scene["warnings"] if w["ref"] not in removed]
    scene["repairs"] = [r for r in scene["repairs"] if r["surface_or_line_id"] not in removed]
    for a in scene["annotations"]:
        if (
            a.get("bound_to")
            and a["bound_to"].split(".")[1:2]
            and (a["bound_to"].split(".")[1] in removed)
        ):
            a["bound_to"] = None
    for c in scene["constraints"]:
        c["refs"] = [r for r in c["refs"] if r not in removed]
        c["values"] = {k: v for k, v in c["values"].items() if k not in removed}


def _only_pulley(scene, pulley):
    removed = {p["id"] for p in scene["pulleys"]} - {pulley["id"]}
    scene["pulleys"] = [pulley]
    _prune(scene, removed)


def _clear(scene, links=True, pulleys=True, keep_links=()):
    removed = set()
    if links and scene["links"]:
        kept = [link for link in scene["links"] if link["id"] in keep_links]
        if len(kept) != len(scene["links"]):
            warning(scene, "extra_link_ignored")
        removed |= {link["id"] for link in scene["links"]} - set(keep_links)
        scene["links"] = kept
    if pulleys and scene["pulleys"]:
        removed |= {p["id"] for p in scene["pulleys"]}
        scene["pulleys"] = []
        warning(scene, "extra_pulley_ignored")
    _prune(scene, removed)


def _pendulum(scene):
    (body,) = _keep_bodies(scene, 1)
    width = scene["image"]["width"]
    attached = [
        link
        for link in scene["links"]
        if link["type"] in {"rope", "rod"} and body["id"] in {link["a"]["ref"], link["b"]["ref"]}
    ]
    if attached and "pivot" in {attached[0]["a"]["ref"], attached[0]["b"]["ref"]}:
        _clear(scene, keep_links={attached[0]["id"]})
        return
    if attached:
        _clear(scene, keep_links={attached[0]["id"]})
        try:
            _assume_pivot(scene)
            return
        except (ValueError, StopIteration):
            scene["links"] = []
    _clear(scene)
    w, h = _size(body)
    ceiling = next((s for s in scene["surfaces"] if s["type"] == "ceiling"), None)
    drop = max(4 * h, 80.0)
    top = ceiling["polyline"][0][1] if ceiling else max(8.0, body["anchor"][1] - drop)
    rise = body["anchor"][1] - top
    if rise < 2 * h:  # no room above: hang the rod from the image top
        top = max(4.0, body["anchor"][1] - max(2 * h, 40.0))
        rise = body["anchor"][1] - top
    # A small offset so the assumed pendulum is released, not hanging still.
    px = min(max(4.0, body["anchor"][0] - 0.35 * rise), width - 4.0)
    if any(a["id"] == "pivot" for a in scene["annotations"]):
        pivot = next(a for a in scene["annotations"] if a["id"] == "pivot")
        point = pivot["geometry"]["points"][0]
    else:
        point = [px, top]
        _axis(scene, "pivot", point)
        warning(scene, "pivot_assumed", "pivot")
    link = _link(
        _unique(scene, "assumed_rod_"),
        "rod",
        "pivot",
        point,
        body["id"],
        body["anchor"],
        [point, body["anchor"]],
    )
    scene["links"].append(link)
    warning(scene, "link_assumed", link["id"])


def _spring(scene):
    (body,) = _keep_bodies(scene, 1)
    width = scene["image"]["width"]
    attached = [
        link
        for link in scene["links"]
        if link["type"] == "spring" and body["id"] in {link["a"]["ref"], link["b"]["ref"]}
    ]
    if attached:
        _clear(scene, keep_links={attached[0]["id"]})
        return
    _clear(scene)
    w, h = _size(body)
    x, y = body["anchor"]
    loose = next((a for a in scene["annotations"] if a["type"] == "unresolved_spring"), None)
    wall = min(
        (s for s in scene["surfaces"] if s["type"] == "wall"),
        key=lambda s: abs(s["polyline"][0][0] - x),
        default=None,
    )
    if loose and loose["geometry"].get("bbox"):
        a, b, c, d = loose["geometry"]["bbox"]
        support_x = a if abs(a - x) > abs(c - x) else c  # the far end of the drawn coil
    elif wall:
        support_x = wall["polyline"][0][0]
    else:
        side = -1 if x > width / 2 else 1  # support on the side with more room
        support_x = x + side * (w / 2 + max(2.5 * w, 100.0))
    support_x = min(max(4.0, support_x), width - 4.0)
    side = 1 if x >= support_x else -1
    if side * (x - support_x) - w / 2 < 20:  # no measurable room: use the other side
        side = -side
        support_x = min(max(4.0, x - side * (w / 2 + max(2.5 * w, 100.0))), width - 4.0)
    support = [support_x, y]
    edge = [x - side * w / 2, y]
    sid = _unique(scene, "assumed_support_")
    _axis(scene, sid, support)
    link = _link(
        _unique(scene, "assumed_spring_"), "spring", sid, support, body["id"], edge, [support, edge]
    )
    scene["links"].append(link)
    warning(scene, "link_assumed", link["id"])


def _projectile(scene):
    (body,) = _keep_bodies(scene, 1)
    track = next(
        (a for a in scene["annotations"] if a["id"].startswith("trajectory_printed_")), None
    )
    if track and body["id"].startswith("assumed_body_"):
        start = track["geometry"]["points"][0]
        r = max(3.0, 0.007 * scene["image"]["width"])
        body.update(
            type="ball",
            anchor=list(start),
            bbox=[start[0] - r, start[1] - r, start[0] + r, start[1] + r],
            mask=[
                [start[0] + r * math.cos(i * math.pi / 8), start[1] + r * math.sin(i * math.pi / 8)]
                for i in range(16)
            ],
        )
    _clear(scene)
    for body in scene["bodies"]:
        body["on_surface"] = None


def _incline(scene):
    (body,) = _keep_bodies(scene, 1)
    _clear(scene)
    sf = incline_of(scene)
    if sf is None:
        width, height = scene["image"]["width"], scene["image"]["height"]
        w, h = _size(body)
        theta = math.radians(30)
        ux, uy = math.cos(theta), -math.sin(theta)
        px, py = body["anchor"][0], body["bbox"][3]
        span = max(2.5 * max(w, h), 0.2 * width)
        # Keep both ends inside the image.
        span = min(span, px / ux - 4, (width - px) / ux - 4, (height - py) / -uy - 4, py / -uy - 4)
        span = max(span, max(w, h))
        foot = [px - span * ux, py - span * uy]
        tip = [px + span * ux, py + span * uy]
        sf = dict(
            id=_unique(scene, "assumed_incline_"),
            type="incline",
            polyline=[foot, tip],
            angle_deg=dict(
                number=30.0, unit="deg", status="assumed", source="prior", confidence=0.0
            ),
            length_m=None,
            mu_s=_prior("mu"),
            mu_k=_prior("mu"),
        )
        scene["surfaces"].append(sf)
        warning(scene, "incline_assumed", sf["id"])
    if body.get("on_surface") != sf["id"]:
        body["on_surface"] = sf["id"]
        warning(scene, "contact_assumed", body["id"])


def _collision(scene):
    bodies = _keep_bodies(scene, 2)
    _clear(scene)
    a, b = sorted(bodies, key=lambda x: x["anchor"][0])
    if a["bbox"][2] >= b["bbox"][0]:  # overlapping readings: move the assumed one apart
        shift = a["bbox"][2] - b["bbox"][0] + _size(b)[0]
        for p in b["mask"]:
            p[0] += shift
        b["bbox"] = [b["bbox"][0] + shift, b["bbox"][1], b["bbox"][2] + shift, b["bbox"][3]]
        b["anchor"] = [b["anchor"][0] + shift, b["anchor"][1]]
        warning(scene, "body_position_assumed", b["id"])
    floors = [s for s in scene["surfaces"] if s["type"] == "floor"]
    shared = None
    for sf in floors:
        if all(min(distance(p, sf["polyline"]) for p in x["mask"]) <= 48 for x in (a, b)):
            shared = sf
            break
    if shared:
        for x in (a, b):
            if x.get("on_surface") != shared["id"]:
                x["on_surface"] = shared["id"]
                warning(scene, "contact_assumed", x["id"])
    else:
        _assume_floor(scene)
    if all((x["initial"]["velocity"]["x"]["number"] or 0) == 0 for x in (a, b)):
        a["initial"]["velocity"]["x"] = {**_prior("arrow_speed")}
        warning(scene, "speed_assumed_from_arrow", a["id"])


def _atwood(scene):
    a, b = sorted(_keep_bodies(scene, 2), key=lambda x: x["anchor"][0])
    for x in (a, b):
        x["on_surface"] = None
    pulley = scene["pulleys"][0] if scene["pulleys"] else None
    top = min(a["bbox"][1], b["bbox"][1])
    if pulley is None:
        gap = max(b["anchor"][0] - a["anchor"][0], 40.0)
        r = max(12.0, min(gap / 2, 0.5 * max(_size(a)[0], _size(b)[0])))
        cx = (a["anchor"][0] + b["anchor"][0]) / 2
        cy = max(r + 6, top - max(2 * r, 60.0))
        pulley = dict(id=_unique(scene, "assumed_pulley_"), center=[cx, cy], radius_px=r, mass=None)
        _only_pulley(scene, pulley)
        warning(scene, "pulley_assumed", pulley["id"])
    else:
        _only_pulley(scene, pulley)
    cx, cy = pulley["center"]
    r = pulley["radius_px"]
    if min(a["bbox"][1], b["bbox"][1]) <= cy + r or not a["anchor"][0] <= cx <= b["anchor"][0]:
        raise ValueError("the bodies do not hang on either side below the pulley")
    rope = next(
        (
            link
            for link in scene["links"]
            if link["type"] == "rope" and {link["a"]["ref"], link["b"]["ref"]} == {a["id"], b["id"]}
        ),
        None,
    )
    if rope:
        _clear(scene, pulleys=False, keep_links={rope["id"]})
        return
    _clear(scene, pulleys=False)
    left = [cx - r, a["bbox"][1]] if a["anchor"][0] < cx else [a["anchor"][0], a["bbox"][1]]
    right = [cx + r, b["bbox"][1]] if b["anchor"][0] > cx else [b["anchor"][0], b["bbox"][1]]
    start = [a["anchor"][0], a["bbox"][1]]
    end = [b["anchor"][0], b["bbox"][1]]
    arc = [
        [cx + r * math.cos(t), cy + r * math.sin(t)]
        for t in [math.pi + i * math.pi / 32 for i in range(33)]
    ]
    route = [start, left, *arc, right, end]
    link = _link(_unique(scene, "assumed_rope_"), "rope", a["id"], start, b["id"], end, route)
    scene["links"].append(link)
    warning(scene, "link_assumed", link["id"])
    warning(scene, "rope_route_assumed", link["id"])


def _table(scene):
    a, b = sorted(_keep_bodies(scene, 2), key=lambda x: x["anchor"][1])  # a is on the table
    if b["bbox"][1] <= a["bbox"][3]:
        raise ValueError("no hanging body below the table")
    side = 1 if b["anchor"][0] >= a["anchor"][0] else -1
    wa, ha = _size(a)
    wb, _ = _size(b)
    table_y = a["bbox"][3]
    r = max(8.0, min(0.5 * ha, 0.4 * wb))
    cx = b["anchor"][0] - side * r
    cy = a["anchor"][1] + r
    if side * (cx - a["bbox"][0 if side < 0 else 2]) < 2 * r:
        raise ValueError("no room between the table body and the pulley")
    table = next(
        (
            s
            for s in scene["surfaces"]
            if s["type"] == "floor" and min(distance(p, s["polyline"]) for p in a["mask"]) <= 48
        ),
        None,
    )
    if table is None:
        far = a["anchor"][0] - side * max(3 * wa, 120.0)
        table = dict(
            id=_unique(scene, "assumed_table_"),
            type="floor",
            polyline=[[min(far, cx), table_y], [max(far, cx), table_y]],
            angle_deg=None,
            length_m=None,
            mu_s=_prior("mu"),
            mu_k=_prior("mu"),
        )
        scene["surfaces"].append(table)
        warning(scene, "floor_assumed", table["id"])
    a["on_surface"] = table["id"]
    b["on_surface"] = None
    _clear(scene, pulleys=False)
    pulley = dict(id=_unique(scene, "assumed_pulley_"), center=[cx, cy], radius_px=r, mass=None)
    _only_pulley(scene, pulley)
    warning(scene, "pulley_assumed", pulley["id"])
    start = [a["anchor"][0] + side * wa / 2, a["anchor"][1]]
    end = [b["anchor"][0], b["bbox"][1]]
    t0, t1 = -math.pi / 2, (0.0 if side > 0 else -math.pi)
    arc = [
        [cx + r * math.cos(t0 + (t1 - t0) * i / 16), cy + r * math.sin(t0 + (t1 - t0) * i / 16)]
        for i in range(17)
    ]
    link = _link(
        _unique(scene, "assumed_rope_"), "rope", a["id"], start, b["id"], end, [start, *arc, end]
    )
    scene["links"].append(link)
    warning(scene, "link_assumed", link["id"])


def _incline_pulley(scene):
    slope = incline_of(scene)
    if len(scene["bodies"]) != 2 or len(scene["pulleys"]) != 1 or not slope:
        raise ValueError("inclined pulley needs a measured slope, pulley and two bodies")
    pulley = scene["pulleys"][0]
    cx, cy = pulley["center"]
    radius = pulley["radius_px"]
    supported, hanging = sorted(
        scene["bodies"], key=lambda b: min(distance(p, slope["polyline"]) for p in b["mask"])
    )
    gap = min(distance(p, slope["polyline"]) for p in supported["mask"])
    if (
        gap > 0.3 * max(_size(supported))
        or hanging["anchor"][1] <= cy
        or abs(hanging["anchor"][0] - cx) > radius + 0.65 * _size(hanging)[0]
    ):
        raise ValueError("masses do not lie on an inclined and a vertical pulley run")
    observed = next(
        (
            link
            for link in scene["links"]
            if link["id"] == "routed_rope" and link["a"]["ref"] == supported["id"]
        ),
        None,
    )
    _clear(scene, pulleys=False, keep_links=[observed["id"]] if observed else [])
    scene["bodies"] = [supported, hanging]
    supported["on_surface"], hanging["on_surface"] = slope["id"], None
    if observed:
        return
    foot, tip = slope["polyline"][0], slope["polyline"][-1]
    angle = math.atan2(tip[1] - foot[1], abs(tip[0] - foot[0]))
    side = 1 if tip[0] > foot[0] else -1
    start_angle = angle - math.pi / 2
    arc = [
        [cx + side * radius * math.cos(t), cy + radius * math.sin(t)]
        for t in (start_angle * (1 - i / 40) for i in range(41))
    ]
    # Attach at the edge facing the wheel. Both endpoints retain their offsets
    # from their respective moving bodies throughout playback.
    start = min(supported["mask"], key=lambda p: math.dist(p, arc[0]))
    end = [hanging["anchor"][0], hanging["bbox"][1]]
    scene["links"].append(
        _link(
            _unique(scene, "assumed_rope_"),
            "rope",
            supported["id"],
            start,
            hanging["id"],
            end,
            [start, *arc, end],
        )
    )
    warning(scene, "rope_route_assumed", scene["links"][-1]["id"])


BUILDERS = {
    "incline_pulley": _incline_pulley,
    "pendulum": _pendulum,
    "spring_mass": _spring,
    "projectile": _projectile,
    "incline_block": _incline,
    "collision_1d": _collision,
    "atwood": _atwood,
    "table_pulley": _table,
}


KNOWN_ANNOTATIONS = {"dimension", "angle_arc", "label", "axis", "ground_hatch"}


def set_aside_unknown(scene):
    """Unknown or unattached readings stay visible as plain labels, not solver input."""
    unknown = set()
    for a in scene["annotations"]:
        if a["type"] not in KNOWN_ANNOTATIONS:
            unknown.add(a["id"])
            a["type"] = "label"
    if unknown:
        scene["warnings"] = [
            w
            for w in scene["warnings"]
            if not (w["code"] == "unknown_type" and w["ref"] in unknown)
        ]
        warning(scene, "unknown_object_ignored")


def build(scene, kind):
    """Complete `scene` into `kind` with assumed parts; raise if it cannot."""
    BUILDERS[kind](scene)
    set_aside_unknown(scene)
    scene["archetype"] = kind
    warning(scene, "forced_interpretation")
    for force in scene["forces"]:
        if force.get("magnitude") is None and force["label"] != "weight":
            force["magnitude"] = dict(
                number=0.0, unit="N", status="assumed", source="prior", confidence=0.0
            )
            warning(scene, "force_ignored", force["id"])
    return scene


def structural_errors(scene):
    """Violations that assumed *values* cannot fix (the topology itself is wrong)."""
    fixable = {
        "unresolved_parameter",
        "invalid_launch",
        "invalid_mass",
        "invalid_gravity",
        "unsupported_incline_orientation",
        "invalid_friction",
        "invalid_link_value",
        "invalid_restitution",
        "unsupported_applied_force",
    }
    return [e for e in violations(scene) if e[0] not in fixable]


def complete(scene, hypotheses):
    """Return (completed scene, archetype tried list). Always yields some archetype."""
    tried = []
    for kind in candidates(scene, hypotheses):
        if kind not in BUILDERS:
            continue
        trial = copy.deepcopy(scene)
        try:
            build(trial, kind)
        except (ValueError, StopIteration, ZeroDivisionError, IndexError):
            tried.append((kind, "construction_failed"))
            continue
        errors = structural_errors(trial)
        if errors:
            tried.append((kind, ",".join(sorted({e[0] for e in errors}))))
            continue
        return trial, tried
    # Last resort: one body falling/launched under gravity always simulates.
    trial = copy.deepcopy(scene)
    build(trial, "projectile")
    tried.append(("projectile", "last_resort"))
    return trial, tried


def repair_values(scene):
    """Replace every physically invalid or unresolved Value with its assumed prior."""
    fixed = False
    for code, ref in violations(scene):
        fixed = True
        if code == "invalid_mass":
            body = next(b for b in scene["bodies"] if b["id"] == ref)
            body["mass"] = _prior("mass")
        elif code == "invalid_gravity":
            scene["constants"]["g"] = _prior("g")
        elif code == "invalid_friction":
            sf = next(s for s in scene["surfaces"] if s["id"] == ref)
            mu_k = sf["mu_k"]["number"]
            if mu_k is None or mu_k < 0:
                sf["mu_k"] = _prior("mu")
            if sf["mu_s"]["number"] is None or sf["mu_s"]["number"] < sf["mu_k"]["number"]:
                sf["mu_s"] = {**sf["mu_k"], "status": "assumed", "source": "constraint"}
        elif code == "invalid_restitution":
            scene["params"]["restitution"] = _prior("restitution")
        elif code == "invalid_link_value":
            link = next(link for link in scene["links"] if link["id"] == ref)
            defaults = {
                "length_m": ("pendulum_length", None),
                "rest_length_m": ("spring_rest_length", None),
                "k": ("spring_constant", None),
            }
            for field, (name, _) in defaults.items():
                v = link.get(field)
                if v and (v["number"] is None or v["number"] <= 0):
                    link[field] = _prior(name)
            if link.get("damping") and (
                link["damping"]["number"] is None or link["damping"]["number"] < 0
            ):
                link["damping"] = {**link["damping"], "number": 0.0, "status": "assumed"}
        elif code == "invalid_launch":
            for key, low, high, name in (
                ("launch_speed", 0, None, "launch_speed"),
                ("launch_angle", 0, 90, "launch_angle"),
            ):
                v = scene["params"].get(key)
                if v and (
                    v["number"] is None or v["number"] < low or (high and v["number"] > high)
                ):
                    scene["params"][key] = _prior(name)
            h = scene["params"].get("launch_height")
            if h and (h["number"] is None or h["number"] < 0):
                scene["params"]["launch_height"] = dict(
                    number=0.0, unit="m", status="assumed", source="prior", confidence=0.0
                )
        elif code == "unsupported_incline_orientation":
            sf = next(s for s in scene["surfaces"] if s["id"] == ref)
            number = sf["angle_deg"]["number"]
            sf["angle_deg"] = dict(
                number=30.0 if number is None else min(85.0, max(5.0, abs(number))),
                unit="deg",
                status="assumed",
                source="prior",
                confidence=0.0,
            )
        elif code == "unsupported_applied_force":
            force = next(f for f in scene["forces"] if f["id"] == ref)
            force["magnitude"] = dict(
                number=0.0, unit="N", status="assumed", source="prior", confidence=0.0
            )
        elif code == "unresolved_parameter":
            for key, v in scene["params"].items():
                if key.startswith("unplaced_") or v["number"] is not None:
                    continue
                default = {"launch_speed": "launch_speed", "launch_angle": "launch_angle"}.get(key)
                scene["params"][key] = (
                    _prior(default)
                    if default
                    else {**v, "number": 0.0, "status": "assumed", "source": "prior"}
                )
        else:
            fixed = False
            continue
        warning(scene, "value_assumed", ref)
    return fixed
