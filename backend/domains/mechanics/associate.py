# SPDX-License-Identifier: AGPL-3.0-only
"""Typed, global label assignment. Rejections stay visible as unplaced Values."""

import math
import re
import numpy as np
from scipy.optimize import linear_sum_assignment


def centre(box):
    return [(box[0] + box[2]) / 2, (box[1] + box[3]) / 2]


def distance(point, points):
    best = float("inf")
    if len(points) == 1:
        return math.dist(point, points[0])
    for a, b in zip(points, points[1:]):
        a, b, p = np.array(a), np.array(b), np.array(point)
        d = b - a
        t = float(np.clip((p - a) @ d / max(1e-9, d @ d), 0, 1))
        best = min(best, float(np.linalg.norm(p - (a + t * d))))
    return best


# Label reaches were tuned on 800x520 figures; a larger page spreads labels out
# proportionally, so every pixel reach scales with the page diagonal.
REFERENCE_DIAGONAL = math.hypot(800, 520)


def page_scale(scene):
    image = scene.get("image") or {}
    w, h = image.get("width") or 0, image.get("height") or 0
    return max(1.0, math.hypot(w, h) / REFERENCE_DIAGONAL) if w and h else 1.0


def arc_points(scene, near, reach):
    """Centres of drawn angle arcs within reach of a point (a vertex or a body)."""
    result = []
    for a in scene["annotations"]:
        if a["type"] != "angle_arc":
            continue
        box = a["geometry"].get("bbox")
        point = centre(box) if box else (a["geometry"].get("points") or [None])[0]
        if point and math.dist(point, near) <= reach:
            result.append(list(point))
    return result


def incline_angle(surface, token, measured):
    """The incline's rise angle for a printed angle label.

    A label at the foot is the rise angle. A label at the top vertex measures the
    slope against the vertical drop there (90° minus the rise) or, by alternate
    angles, against a horizontal top edge (the rise itself). The drawn slope
    decides which: the reading closer to the measured angle is used.
    """
    number = token.number
    line = surface.get("polyline") or []
    if surface.get("type") != "incline" or len(line) < 2 or not 0 < number < 90:
        return number
    at = centre(token.bbox)
    if math.dist(at, line[-1]) >= math.dist(at, line[0]):
        return number
    if not measured or measured.get("number") is None or measured.get("source") != "geometry":
        return number
    drawn = measured["number"]
    return 90.0 - number if abs(90.0 - number - drawn) < abs(number - drawn) else number


def val(token, confidence):
    return dict(
        number=token.number,
        unit=token.unit,
        status="given",
        source=token.source if token.source in {"ocr", "vlm"} else "ocr",
        confidence=float(confidence),
    )


def put(scene, path, value):
    target = scene
    bits = path.split(".")
    for bit in bits[:-1]:
        target = (
            next(x for x in target if x["id"] == bit) if isinstance(target, list) else target[bit]
        )
    old = target.get(bits[-1])
    if old and (old.get("source") == "user" or old.get("status") == "user"):
        return False
    target[bits[-1]] = value
    return True


def targets(scene):
    result = []
    k = page_scale(scene)

    def add(kind, path, ref, points, confidence=0.9):
        result.append(dict(kind=kind, path=path, ref=ref, points=points, confidence=confidence))

    for body in scene["bodies"]:
        for kind, field in [("mass", "mass"), ("speed", "initial.velocity.x"), ("name", None)]:
            points = [body["anchor"]]
            if kind == "speed":
                for arrow in scene["annotations"]:
                    route = arrow.get("geometry", {}).get("points", [])
                    if not arrow["id"].startswith("velocity") or len(route) < 2:
                        continue
                    owners = sorted(scene["bodies"], key=lambda b: math.dist(route[0], b["anchor"]))
                    if (
                        owners[0]["id"] == body["id"]
                        and math.dist(route[0], body["anchor"]) <= 120 * k
                        and (
                            len(owners) == 1
                            or math.dist(route[0], owners[1]["anchor"])
                            - math.dist(route[0], owners[0]["anchor"])
                            > 12
                        )
                    ):
                        points.extend(route)
            add(
                kind,
                f"bodies.{body['id']}.{field}" if field else None,
                body["id"],
                points,
            )
    for surface in scene["surfaces"]:
        for kind, field in [("friction_static", "mu_s"), ("friction_kinetic", "mu_k")]:
            add(kind, f"surfaces.{surface['id']}.{field}", surface["id"], surface["polyline"])
        if surface["type"] == "incline":
            # A printed slope length ("2 m" on a dimension line along the slope).
            add("length", f"surfaces.{surface['id']}.length_m", surface["id"], surface["polyline"])
            foot = surface["polyline"][0]
            reach = 0.45 * math.dist(foot, surface["polyline"][-1])
            add(
                "angle",
                f"surfaces.{surface['id']}.angle_deg",
                surface["id"],
                [foot, *arc_points(scene, foot, reach)],
            )
    for link in scene["links"]:
        routes = list(link["polyline"])
        for annotation in scene["annotations"]:
            geometry = annotation["geometry"]
            if annotation["id"].startswith(f"alternate_state_{link['id']}_"):
                routes.extend(geometry["points"])
        add("length", f"links.{link['id']}.length_m", link["id"], routes)
        if link["type"] == "spring":
            add("spring_constant", f"links.{link['id']}.k", link["id"], link["polyline"])
            add("damping", f"links.{link['id']}.damping", link["id"], link["polyline"])
    pivot = next((a for a in scene["annotations"] if a["id"] == "pivot"), None)
    if pivot:
        add("angle", "params.release_angle", "pivot", pivot["geometry"]["points"])
        for link in scene["links"]:
            if link["type"] in {"rope", "rod"}:
                add("damping", f"links.{link['id']}.damping", link["id"], link["polyline"])
    # A launch angle belongs to a free ball; a projectile figure often draws the
    # ball twice (launch and landing), so every free ball is a candidate owner.
    if not scene["links"] and not any(s["type"] == "incline" for s in scene["surfaces"]):
        if not scene["bodies"]:
            # A stream can have a labelled launch point without a drawn particle.
            for track in scene["annotations"]:
                if track["id"].startswith("trajectory_printed_"):
                    launch = track["geometry"]["points"][0]
                    add(
                        "angle",
                        "params.launch_angle",
                        track["id"],
                        [launch, *arc_points(scene, launch, 200 * k)],
                    )
                    add("speed", "params.launch_speed", track["id"], [launch])
        for ball in (b for b in scene["bodies"] if b["type"] == "ball"):
            add(
                "angle",
                "params.launch_angle",
                ball["id"],
                [ball["anchor"], *arc_points(scene, ball["anchor"], 200 * k)],
            )
    for annotation in scene["annotations"]:
        if annotation["type"] == "dimension":
            add("length", None, annotation["id"], annotation["geometry"]["points"])
    for force in scene["forces"]:
        add("force", f"forces.{force['id']}.magnitude", force["id"], [force["tail"], force["head"]])
    add("gravity", "constants.g", None, [])
    add("restitution", "params.restitution", None, [])
    add("angular_speed", "params.angular_speed", None, [])
    return result


# A reading outside its quantity's physical range is an OCR error, not a value.
PHYSICAL_RANGE = {
    "mass": (0.0, None),
    "length": (0.0, None),
    "spring_constant": (0.0, None),
    "restitution": (0.0, 1.0),
    "friction_static": (0.0, None),
    "friction_kinetic": (0.0, None),
}


def physically_possible(token):
    bounds = PHYSICAL_RANGE.get(token.kind)
    if bounds is None or token.number is None:
        return True
    low, high = bounds
    strict = token.kind in {"mass", "length", "spring_constant"}
    if (token.number <= low) if strict else (token.number < low):
        return False
    return high is None or token.number <= high


SUBSCRIPTS = str.maketrans("₀₁₂₃₄₅₆₇₈₉", "0123456789")


def indexed_owner(scene, token):
    """(body, path) for an m1/m2/v1/v2-style reading by left-to-right body order."""
    if token.kind not in {"mass", "speed"} or not token.name:
        return None
    name = token.name.translate(SUBSCRIPTS)
    if not re.fullmatch(r"[A-Za-z]+_?[1-9]", name):
        return None
    index = int(name[-1]) - 1
    bodies = sorted(scene["bodies"], key=lambda b: b["anchor"][0])
    if len(bodies) < 2 or index >= len(bodies):
        return None
    body = bodies[index]
    field = "mass" if token.kind == "mass" else "initial.velocity.x"
    current = body["mass"] if token.kind == "mass" else body["initial"]["velocity"]["x"]
    if current["status"] != "assumed" or current["source"] != "prior":
        return None
    return body, f"bodies.{body['id']}.{field}"


SOLE_OWNER_KINDS = {"mass", "speed", "angle", "length"}


def sole_length_path(scene, path):
    """Only a pendulum string/rod or a slope can own a far printed length; a
    printed length beside a spring is usually its stretch, never guessed."""
    parts = path.split(".")
    if parts[0] == "links":
        link = next((x for x in scene["links"] if x["id"] == parts[1]), None)
        return bool(link) and link["type"] in {"rope", "rod"}
    if parts[0] == "surfaces":
        surface = next((x for x in scene["surfaces"] if x["id"] == parts[1]), None)
        return bool(surface) and surface["type"] == "incline"
    return False


def sole_owner(scene, possible, token, row, report):
    """A far printed value whose quantity has exactly one possible owner takes it.

    "m = 2 kg" printed in a corner of a one-body figure, or "θ = 30°" beside a single
    incline, can only mean that body or that slope. The owner must be unique, still
    unread (no printed value placed there already) and the reading physically possible.
    """
    if token.kind not in SOLE_OWNER_KINDS or token.conflict or not physically_possible(token):
        return
    candidates = {t["path"]: t for t in possible if t["kind"] == token.kind and t["path"]}
    if token.kind == "length":
        if not token.unit or token.unit == "1":
            return
        candidates = {p: t for p, t in candidates.items() if sole_length_path(scene, p)}
    if token.kind == "speed" and len(scene["bodies"]) != 1:
        return
    if len(candidates) != 1:
        return
    ((path, target),) = candidates.items()
    if any(r["accepted"] and r.get("path") == path for r in report):
        return
    confidence = token.confidence * 0.8
    value = val(token, confidence)
    if token.kind == "angle":
        surface = next((s for s in scene["surfaces"] if s["id"] == target["ref"]), {})
        value["number"] = incline_angle(surface, token, surface.get("angle_deg"))
    if not put(scene, path, value):
        return
    row.update(
        ref=target["ref"], path=path, accepted=True, reason="sole_owner", confidence=confidence
    )
    if not any(
        w["code"] == "sole_owner_label" and w["ref"] == target["ref"] for w in scene["warnings"]
    ):
        scene["warnings"].append(
            dict(code="sole_owner_label", ref=target["ref"], message_key="mech.sole_owner_label")
        )


def associate(scene, tokens, detection_confidences=None):
    possible = targets(scene)
    k = page_scale(scene)
    pivot = any(a["id"] == "pivot" for a in scene["annotations"])
    # A nearby bare m/M/g is a body name. A numeric label still needs its unit;
    # numeric strings without one remain unplaced rather than guessing metres.
    names = [t for t in tokens if t.kind == "name"]
    named_owners = {}
    for token in names:
        if scene["bodies"]:
            body = min(scene["bodies"], key=lambda b: math.dist(centre(token.bbox), b["anchor"]))
            if math.dist(centre(token.bbox), body["anchor"]) <= 120 * k:
                named_owners[token.name.lower()] = body["id"]
    matrix = np.full((len(tokens), len(possible) + len(tokens)), 1e6)
    for i, token in enumerate(tokens):
        matrix[i, len(possible) + i] = 1.1
        if token.conflict or not physically_possible(token):
            continue
        for j, target in enumerate(possible):
            if token.kind != target["kind"]:
                continue
            if token.kind == "damping" and token.unit != ("1/s" if pivot else "kg/s"):
                continue
            dist = distance(centre(token.bbox), target["points"]) if target["points"] else 0.0
            reach = 120.0 * k
            if (
                pivot
                and len(scene["links"]) == 1
                and (
                    token.kind == "angle"
                    and target["path"] == "params.release_angle"
                    or token.kind == "length"
                    and target["ref"] == scene["links"][0]["id"]
                )
            ):
                link = scene["links"][0]
                reach = max(
                    reach, min(300.0 * k, math.dist(link["a"]["point"], link["b"]["point"]) * 0.5)
                )
            if dist > reach:
                continue
            named = named_owners.get((token.name or "").lower())
            if named and token.kind in {"mass", "speed"} and named != target["ref"]:
                continue
            matrix[i, j] = dist / reach + (1 - token.confidence) * 0.2
    report = []
    if not tokens:
        return report
    rows, cols = linear_sum_assignment(matrix)
    for i, j in zip(rows, cols):
        token = tokens[i]
        row = {
            **token.as_dict(),
            "ref": None,
            "path": None,
            "accepted": False,
            "reason": "conflicting_readings"
            if token.conflict
            else "no_plausible_owner"
            if physically_possible(token)
            else "outside_physical_range",
        }
        plausible = sorted(v for v in matrix[i, : len(possible)] if v < 1.1)
        ambiguous = (
            token.kind in {"mass", "speed"}
            and not named_owners.get((token.name or "").lower())
            and len(plausible) > 1
            and plausible[1] - plausible[0] < 0.1
        )
        if ambiguous:
            row["reason"] = "ambiguous_owner"
        if not ambiguous and j < len(possible) and matrix[i, j] < 1.1:
            target = possible[j]
            confidence = min(
                token.confidence, float((detection_confidences or {}).get(target["ref"], 0.9))
            ) * (1 - 0.4 * matrix[i, j])
            row.update(
                ref=target["ref"],
                path=target["path"],
                accepted=True,
                reason="typed_assignment",
                confidence=confidence,
            )
            if token.kind == "name":
                scene["annotations"].append(
                    dict(
                        id="name_" + target["ref"],
                        type="label",
                        geometry=dict(text=token.name),
                        bound_to=None,
                    )
                )
            elif target["path"]:
                old = None
                value = val(token, confidence)
                if token.kind == "angle":
                    surface = next((s for s in scene["surfaces"] if s["id"] == target["ref"]), {})
                    old = surface.get("angle_deg")
                    value["number"] = incline_angle(surface, token, old)
                if not put(scene, target["path"], value):
                    row.update(accepted=False, reason="user_value_preserved")
                elif old and old["number"] is not None and abs(old["number"] - value["number"]) > 5:
                    scene["warnings"].append(
                        dict(
                            code="angle_mismatch",
                            ref=target["ref"],
                            message_key="mech.angle_mismatch",
                        )
                    )
                if token.kind == "friction_kinetic" and token.name not in {"μ", "mu"}:
                    # Only kinetic friction was read: static friction cannot be lower,
                    # so a lower default prior is raised to it as a visible assumption.
                    static = target["path"].replace("mu_k", "mu_s")
                    surface = next(x for x in scene["surfaces"] if x["id"] == target["ref"])
                    prior = surface["mu_s"]
                    if prior["status"] == "assumed" and (prior["number"] or 0) < token.number:
                        put(
                            scene,
                            static,
                            {
                                **val(token, confidence * 0.7),
                                "status": "assumed",
                                "source": "constraint",
                            },
                        )
                        scene["warnings"].append(
                            dict(
                                code="static_friction_assumed",
                                ref=target["ref"],
                                message_key="mech.static_friction_assumed",
                            )
                        )
                if token.kind == "friction_kinetic" and token.name in {"μ", "mu"}:
                    interpreted = {**val(token, confidence * 0.7), "status": "assumed"}
                    put(scene, target["path"], interpreted.copy())
                    put(scene, target["path"].replace("mu_k", "mu_s"), interpreted.copy())
                    scene["warnings"].append(
                        dict(
                            code="friction_interpretation_assumed",
                            ref=target["ref"],
                            message_key="mech.friction_interpretation_assumed",
                        )
                    )
        if (
            not row["accepted"]
            and row["reason"] == "no_plausible_owner"
            and indexed_owner(scene, token)
        ):
            # A far-away "m1 = 2 kg" or "v2 = -1 m/s" (often a legend) names the
            # first/second body by convention; the left-to-right mapping is assumed.
            body, path = indexed_owner(scene, token)
            value = {**val(token, token.confidence * 0.7), "status": "assumed"}
            if put(scene, path, value):
                row.update(ref=body["id"], path=path, accepted=True, reason="indexed_label_assumed")
                if not any(
                    w["code"] == "indexed_label_assumed" and w["ref"] == body["id"]
                    for w in scene["warnings"]
                ):
                    scene["warnings"].append(
                        dict(
                            code="indexed_label_assumed",
                            ref=body["id"],
                            message_key="mech.indexed_label_assumed",
                        )
                    )
        report.append(row)
    # Second pass, after every typed assignment is known.
    for token, row in zip((tokens[i] for i in rows), report):
        if not row["accepted"] and row["reason"] == "no_plausible_owner":
            sole_owner(scene, possible, token, row, report)
        if not row["accepted"] and token.number is not None:
            key = f"unplaced_{len(scene['params']) + 1}"
            scene["params"][key] = val(token, token.confidence)
            row["unplaced_path"] = "params." + key
    return report
