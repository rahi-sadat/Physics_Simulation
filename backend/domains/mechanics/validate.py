# SPDX-License-Identifier: AGPL-3.0-only
"""Physics plausibility, alternative scoring and provenance; never numerical simulation."""

import copy
import itertools
import math

import numpy as np

from .associate import distance
from .archetypes import match, weight_arrow
from .defaults import assumed

TENTATIVE_COST = 25.0
ASSUMED_SURFACE_PREFIX = "assumed_"


def warning(scene, code, ref=None):
    if not any(w["code"] == code and w["ref"] == ref for w in scene["warnings"]):
        scene["warnings"].append(dict(code=code, ref=ref, message_key="mech." + code))


def surface_options(body, surfaces):
    # A measured contact within the 12px gate outranks an unattached reading.
    # This also keeps a partly masked incline body from becoming an Atwood bob.
    options = [(None, 12.5)]
    for sf in surfaces:
        if sf["type"] not in {"floor", "incline"}:
            continue
        error = min(distance(p, sf["polyline"]) for p in body["mask"])
        if error <= 12:
            options.append((sf["id"], error))
    return sorted(options, key=lambda x: x[1])[:3]


def _nearest_surface(body, scene, kind):
    best = None
    for sf in scene["surfaces"]:
        if sf["type"] != kind:
            continue
        gap = min(distance(p, sf["polyline"]) for p in body["mask"])
        if best is None or gap < best[1]:
            best = (sf, gap)
    return best[0] if best else None


def _assume_pivot(scene):
    """Promote the measured far end of the single hanging link to the pivot."""
    body = scene["bodies"][0]
    link = next(
        item
        for item in scene["links"]
        if item["type"] in {"rope", "rod"} and body["id"] in {item["a"]["ref"], item["b"]["ref"]}
    )
    far = "a" if link["b"]["ref"] == body["id"] else "b"
    old = link[far]["ref"]
    annotation = next((a for a in scene["annotations"] if a["id"] == old), None)
    if annotation is None or any(a["id"] == "pivot" for a in scene["annotations"]):
        raise ValueError("pivot_assumption_unavailable")
    annotation["id"] = "pivot"
    annotation["type"] = "axis"
    annotation["geometry"]["points"] = [list(link[far]["point"])]
    link[far]["ref"] = "pivot"
    for w in scene["warnings"]:
        if w["ref"] == old:
            w["ref"] = "pivot"
    warning(scene, "pivot_assumed", "pivot")
    return "pivot"


def _assume_contact(kind):
    def apply(scene):
        refs = []
        for body in scene["bodies"]:
            if body.get("on_surface"):
                continue
            sf = _nearest_surface(body, scene, kind)
            if sf is None:
                continue
            gap = min(distance(p, sf["polyline"]) for p in body["mask"])
            if gap <= 48:
                body["on_surface"] = sf["id"]
                warning(scene, "contact_assumed", body["id"])
                refs.append(body["id"])
        if not refs:
            raise ValueError("contact_assumption_unavailable")
        return refs[0]

    return apply


def _assume_floor(scene):
    bodies = scene["bodies"]
    y = max(b["bbox"][3] for b in bodies)
    x0 = min(b["bbox"][0] for b in bodies) - 40
    x1 = max(b["bbox"][2] for b in bodies) + 40
    ref = ASSUMED_SURFACE_PREFIX + "floor"
    scene["surfaces"].append(
        dict(
            id=ref,
            type="floor",
            polyline=[[float(x0), float(y)], [float(x1), float(y)]],
            angle_deg=None,
            length_m=None,
            mu_s=assumed("mu"),
            mu_k=assumed("mu"),
        )
    )
    for body in bodies:
        body["on_surface"] = ref
    warning(scene, "floor_assumed", ref)
    return ref


def _assume_body_class(kind):
    def apply(scene):
        body = scene["bodies"][0]
        warning(scene, "body_class_assumed", body["id"])
        return body["id"]

    return apply


def _assume_param(code):
    def apply(scene):
        # The Value itself is created by calibrate(); the warning records the gap.
        warning(scene, code, None)
        return None

    return apply


ASSUMPTIONS = {
    "pivot_at_link_end": _assume_pivot,
    "contact_nearest_incline": _assume_contact("incline"),
    "contact_nearest_floor": _assume_contact("floor"),
    "floor_under_bodies": _assume_floor,
    "body_class_bob": _assume_body_class("bob"),
    "body_class_ball": _assume_body_class("ball"),
    "launch_angle_prior": _assume_param("launch_angle_assumed"),
    "ground_under_body": _assume_param("launch_height_assumed"),
}


def apply_assumptions(scene, assumptions):
    """Materialise each declared assumption visibly; fail loudly if one cannot apply."""
    applied = []
    for item in assumptions:
        ref = ASSUMPTIONS[item["key"]](scene)
        applied.append(dict(key=item["key"], description=item["description"], ref=ref))
    warning(scene, "tentative_interpretation", None)
    return applied


def assume_force_roles(scene):
    """An unlabelled gravity-aligned arrow from a body is treated as its weight."""
    for force in scene["forces"]:
        if force["label"] == "force" and weight_arrow(scene, force):
            force["label"] = "weight"
            warning(scene, "force_role_assumed", force["id"])


def incline_of(scene):
    """The incline a body rests on; a parallel incline-like line never defines the slope."""
    inclines = [s for s in scene["surfaces"] if s["type"] == "incline"]
    supported = {b.get("on_surface") for b in scene["bodies"]}
    return next((s for s in inclines if s["id"] in supported), inclines[0] if inclines else None)


def is_assumed_surface(surface):
    return surface["id"].startswith(ASSUMED_SURFACE_PREFIX)


def violations(scene):
    errors = []
    for name, v in scene["params"].items():
        if not name.startswith("unplaced_") and v["number"] is None:
            errors.append(("unresolved_parameter", None))
    if scene["archetype"] == "projectile":
        for name, minimum, maximum in [
            ("launch_speed", 0, float("inf")),
            ("launch_height", 0, float("inf")),
            ("launch_angle", 0, 90),
        ]:
            v = scene["params"].get(name)
            if v and (v["number"] is None or not minimum <= v["number"] <= maximum):
                errors.append(("invalid_launch", None))
    for b in scene["bodies"]:
        if b["mass"]["number"] is None or b["mass"]["number"] <= 0:
            errors.append(("invalid_mass", b["id"]))
    if scene["constants"]["g"]["number"] is None or scene["constants"]["g"]["number"] <= 0:
        errors.append(("invalid_gravity", None))
    for sf in scene["surfaces"]:
        if (
            sf["type"] == "incline"
            and sf.get("angle_deg")
            and (sf["angle_deg"]["number"] is None or not 0 < sf["angle_deg"]["number"] < 90)
        ):
            errors.append(("unsupported_incline_orientation", sf["id"]))
        if (
            any(sf[k]["number"] is None for k in ("mu_s", "mu_k"))
            or sf["mu_k"]["number"] < 0
            or sf["mu_s"]["number"] < sf["mu_k"]["number"]
        ):
            errors.append(("invalid_friction", sf["id"]))
    objects = {
        o["id"]: o
        for group in (scene["bodies"], scene["pulleys"], scene["annotations"], scene["surfaces"])
        for o in group
    }
    for link in scene["links"]:
        for field in ("length_m", "rest_length_m", "k"):
            value = link.get(field)
            if value and (value["number"] is None or value["number"] <= 0):
                errors.append(("invalid_link_value", link["id"]))
        damping = link.get("damping")
        if damping and (damping["number"] is None or damping["number"] < 0):
            errors.append(("invalid_link_value", link["id"]))
        if link["a"]["ref"] == link["b"]["ref"]:
            errors.append(("attachment_invalid", link["id"]))
        for end in ("a", "b"):
            endpoint = link[end]
            obj = objects.get(endpoint["ref"])
            if obj is None:
                errors.append(("attachment_invalid", link["id"]))
                continue
            if "anchor" in obj:
                reach = max(
                    12.0,
                    math.hypot(obj["bbox"][2] - obj["bbox"][0], obj["bbox"][3] - obj["bbox"][1])
                    * 0.65,
                )
                if math.dist(endpoint["point"], obj["anchor"]) > reach:
                    errors.append(("attachment_unreached", link["id"]))
        if link["type"] == "rope":
            for pulley in scene["pulleys"]:
                pts = np.array(link["polyline"])
                delta = np.abs(
                    np.linalg.norm(pts - np.array(pulley["center"]), axis=1) - pulley["radius_px"]
                )
                if float(delta.min()) > max(8, pulley["radius_px"] * 0.25):
                    errors.append(("rope_route_invalid", link["id"]))
    if scene["archetype"] == "collision_1d" and len(scene["bodies"]) == 2:
        # Same rule as the browser solver: two bodies cannot start overlapped.
        a, b = sorted(scene["bodies"], key=lambda body: body["anchor"][0])
        if a["bbox"][2] > b["bbox"][0]:
            errors.append(("initial_body_overlap", b["id"]))
    restitution = scene["params"].get("restitution")
    if restitution and (restitution["number"] is None or not 0 <= restitution["number"] <= 1):
        errors.append(("invalid_restitution", None))
    for force in scene["forces"]:
        # Current archetypes have scalar solvers for specific force arrangements.
        # A drawn weight arrow is already part of every solver; any other drawn
        # force is preserved but requires editing before simulation.
        if force["label"] == "weight" and not force.get("magnitude"):
            continue
        if not force.get("magnitude") or force["magnitude"]["number"] != 0:
            errors.append(("unsupported_applied_force", force["id"]))
    return errors


def interpretations(scene, link_choices):
    surface_choices = [surface_options(b, scene["surfaces"]) for b in scene["bodies"]]
    alternatives = []
    choices = [[(ref, error) for ref, error in entries] for entries in surface_choices]
    combinations = itertools.product(*choices) if choices else [()]
    best = None
    for selection in itertools.islice(combinations, 64):
        base = copy.deepcopy(scene)
        for b, (ref, _) in zip(base["bodies"], selection):
            b["on_surface"] = ref
        assignments = [
            link_choices.get(link["id"], [(link["a"]["ref"], link["b"]["ref"], 0.0)])
            for link in base["links"]
        ]
        for endpoints in itertools.islice(itertools.product(*assignments), 16):
            candidate = copy.deepcopy(base)
            for link, (a, b, _) in zip(candidate["links"], endpoints):
                link["a"]["ref"], link["b"]["ref"] = a, b
            assume_force_roles(candidate)
            found = match(candidate)
            candidate["archetype"] = found.archetype
            applied = []
            if found.tentative:
                try:
                    applied = apply_assumptions(candidate, found.assumptions)
                except ValueError:
                    candidate["archetype"] = "unsupported"
                    found = found._replace(archetype="unsupported", tentative=False, assumptions=[])
            errors = violations(candidate)
            cost = (
                100 * len(errors)
                + (50 if found.archetype == "unsupported" else 0)
                + (TENTATIVE_COST if found.tentative else 0)
                + sum(err for _, err in selection)
                + sum(v[2] for v in endpoints)
            )
            record = dict(
                archetype=found.archetype,
                score=float(cost),
                violations=[e[0] for e in errors],
                surfaces={b["id"]: b["on_surface"] for b in candidate["bodies"]},
                attachments={
                    link["id"]: [link["a"]["ref"], link["b"]["ref"]] for link in candidate["links"]
                },
                tentative=found.tentative,
                assumptions=applied,
            )
            alternatives.append(record)
            if best is None or cost < best[0]:
                best = (cost, candidate, found.reason, found.confidence, found.tentative, applied)
    ranked = sorted(alternatives, key=lambda r: r["score"])[:16]
    if best and any(
        r["archetype"] != best[1]["archetype"]
        and r["archetype"] != "unsupported"
        and not r["violations"]
        and r["score"] - best[0] <= 3
        for r in ranked
    ):
        warning(best[1], "ambiguous_interpretation")
    if best:
        return (best[1], best[2], best[3]), ranked, dict(tentative=best[4], assumptions=best[5])
    return (scene, "No objects available", 0.0), ranked, dict(tentative=False, assumptions=[])


def finalize(scene, reason=None):
    errors = violations(scene)
    for code, ref in errors:
        warning(scene, code, ref)
    if errors:
        # Retain the recognized arrangement (including its unit conventions) so
        # editing a bad mass/attachment can repair it without rebuilding objects.
        scene["meta"]["provenance"] = "unsupported"
        return "Measured scene violates a required physical or attachment constraint."
    if scene["archetype"] == "incline_block":
        sf = incline_of(scene)
        if any(sf[k]["status"] == "assumed" for k in ("mu_s", "mu_k")):
            warning(scene, "assumed_regime", sf["id"])
        ratio = math.tan(math.radians(sf["angle_deg"]["number"]))
        warning(scene, "regime_slide" if ratio > sf["mu_s"]["number"] else "regime_stick", sf["id"])
    if scene["archetype"] in {"atwood", "table_pulley", "incline_pulley"} and any(
        b["mass"]["status"] == "assumed" for b in scene["bodies"]
    ):
        warning(scene, "assumed_regime")
    if scene["archetype"] == "unsupported":
        scene["meta"]["provenance"] = "unsupported"
        return reason or "No supported physical interpretation was established."

    def assumed(v):
        if isinstance(v, dict):
            if "number" in v and (v.get("status") == "assumed" or v["number"] is None):
                return True
            return any(assumed(x) for x in v.values())
        return isinstance(v, list) and any(assumed(x) for x in v)

    incomplete = assumed(scene) or any(
        w["code"] not in {"regime_stick", "regime_slide"} for w in scene["warnings"]
    )
    scene["meta"]["provenance"] = "partial" if incomplete else "extracted"
    tentative = any(w["code"] == "tentative_interpretation" for w in scene["warnings"])
    return reason if tentative else None
