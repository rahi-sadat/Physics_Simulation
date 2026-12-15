# SPDX-License-Identifier: AGPL-3.0-only
"""Build editable scene objects from measurements, then calibrate browser inputs."""

import copy
import math
import re

import numpy as np

from . import geometry, sprites, outlines, segment
from .defaults import assumed
from .validate import warning, is_assumed_surface, incline_of
from .parameters import compile_parameters, pendulum_speed
from .relationships import body_endpoints, pulley_runs



# Swing amplitude assumed for a pendulum printed at rest (degrees).
AT_REST_RELEASE_DEG = 15.0

def value(n, unit, confidence=0.8, source="geometry", status="given"):
    return dict(
        number=float(n) if n is not None else None,
        unit=unit,
        status=status,
        source=source,
        confidence=float(confidence),
    )


def zero(unit):
    return value(0.0, unit, 0.0, "prior", "assumed")


def blank(image, lang="en", style="unknown"):
    h, w = image.shape[:2]
    return dict(
        version=1,
        domain="mechanics",
        image=dict(path="", width=w, height=h),
        archetype="unsupported",
        frame=dict(
            gravity=[0.0, 1.0],
            px_per_m=value(100.0, "px/m", 0.0, "prior", "assumed"),
            **geometry.measure_style(image),
        ),
        bodies=[],
        surfaces=[],
        links=[],
        pulleys=[],
        forces=[],
        annotations=[],
        repairs=[],
        constants=dict(g=assumed("g")),
        params={},
        bindings=[],
        constraints=[],
        warnings=[],
        meta=dict(language=lang, style=style, provenance="unsupported", region=None),
    )


def classical_cutout(image, d, lines, incline, style):
    """The ink-based cut-out: (fit, whole) where whole is (bbox, polygon) or None."""
    # A pendulum weight can be a cylinder or ring with a round feature
    # *inside* its silhouette. Its complete connected outline takes priority.
    whole = sprites.round_body(image, d.bbox, lines, style=style) if d.type == "bob" else None
    if whole is None:
        whole = outlines.outline(image, d.bbox, d.type, incline)
    if whole is None and d.type in {"ball", "bob"}:
        whole = sprites.round_body(image, d.bbox, lines, style=style)
    if whole:
        return {"polygon": whole[1], "confidence": 0.85, "warning": None}, whole
    return sprites.body_mask(image, d.bbox, lines, style=style), None


def body_cutout(image, d, lines, incline, style, sam=None):
    """What moves for one body detection: SAM's cleaned outline when it has one,
    else the classical cut-out. Updates d.bbox to the body's own outline."""
    if sam:
        fit = {"polygon": sam["polygon"], "confidence": 0.9, "warning": None, "segmenter": "sam2"}
        whole = (sam["bbox"], sam["polygon"])
    else:
        fit, whole = classical_cutout(image, d, lines, incline, style)
    if whole:
        # The body's own outline, not the detector's possibly clipped box, is
        # what moves: the whole ring/disk, with nothing left printed behind.
        d.bbox = whole[0]
    return fit, whole


def measure(image, detections, lang, style, check, *, trace_min_pixels=8):
    scene = blank(image, lang, style)
    evidence = {}
    link_choices = {}
    counts = {}

    def id_(prefix):
        counts[prefix] = counts.get(prefix, 0) + 1
        return prefix + str(counts[prefix])

    texts = [d.bbox for d in detections if d.type == "text_label"]
    bodies = [d.bbox for d in detections if d.type in {"block", "ball", "bob", "cart"}]
    identity = {}

    def unknown(d, code):
        ref = id_("U")
        scene["annotations"].append(
            dict(id=ref, type="unresolved_" + d.type, geometry=dict(bbox=d.bbox))
        )
        warning(scene, code, ref)
        identity[d.id] = ref

    # Floors first: an incline is measured relative to the floor it stands on.
    structural = sorted(
        (d for d in detections if d.type in {"floor", "incline", "wall", "ceiling", "pulley"}),
        key=lambda d: d.type != "floor",
    )
    floor_deg = None
    for d in structural:
        check()
        try:
            if d.type == "pulley":
                fit = geometry.fit_circle(image, d.bbox, style=style)
                ref = id_("P")
                scene["pulleys"].append(
                    dict(id=ref, center=fit["center"], radius_px=fit["radius_px"], mass=None)
                )
            else:
                fit = geometry.fit_line(
                    image,
                    d.bbox,
                    [*texts, *bodies],
                    orientation=d.type,
                    style=style,
                    reference_deg=floor_deg if d.type == "incline" else None,
                )
                if d.type == "floor" and floor_deg is None:
                    floor_deg = fit["angle_deg"] % 180.0
                if d.type == "incline":
                    a, b, angle = geometry.extend_along_ink(
                        image, *fit["points"], gaps=bodies, style=style
                    )
                    fit = {**fit, "points": [a, b], "angle_deg": angle}
                ref = id_("S")
                scene["surfaces"].append(
                    dict(
                        id=ref,
                        type=d.type,
                        polyline=fit["points"],
                        angle_deg=value(fit["angle_deg"], "deg", fit["confidence"])
                        if d.type == "incline"
                        else None,
                        length_m=None,
                        mu_s=assumed("mu"),
                        mu_k=assumed("mu"),
                    )
                )
            identity[d.id] = ref
            evidence[ref] = fit
        except ValueError as error:
            unknown(d, str(error))
    lines = [(sf["polyline"][0], sf["polyline"][-1]) for sf in scene["surfaces"]]
    floor = next((evidence[s["id"]] for s in scene["surfaces"] if s["type"] == "floor"), None)
    if floor:
        for surface in scene["surfaces"]:
            if surface["type"] == "incline":
                surface["angle_deg"]["number"] -= floor["angle_deg"]
    # Store every incline foot-first (its lower end) with a positive rise angle.
    # A slope rising to the left is the same physics mirrored, not a different one.
    for surface in scene["surfaces"]:
        if surface["type"] == "incline" and surface["angle_deg"]["number"] < 0:
            surface["polyline"] = surface["polyline"][::-1]
            surface["angle_deg"]["number"] = -surface["angle_deg"]["number"]
    incline = next((s["polyline"] for s in scene["surfaces"] if s["type"] == "incline"), None)
    # SAM 2 cut-outs for every body in one call; bodies it misses use classical ones.
    sam = segment.body_outlines(image, detections, lines)
    for d in detections:
        check()
        if d.type not in {"block", "ball", "bob", "cart"}:
            continue
        fit, whole = body_cutout(image, d, lines, incline, style, sam.get(d.id))
        # An uncertain body inside a detected label is retained as rejected
        # evidence, not silently counted as a second physical mass.
        a, b, c, e = d.bbox

        def text_overlap(box):
            return (
                max(0.0, min(c, box[2]) - max(a, box[0]))
                * max(0.0, min(e, box[3]) - max(b, box[1]))
                / max(1.0, (c - a) * (e - b))
            )

        if (
            d.confidence < 0.6
            and fit["confidence"] == 0
            and any(text_overlap(t) > 0.7 for t in texts)
        ):
            ref = id_("rejected_")
            scene["annotations"].append(dict(id=ref, type="label", geometry=dict(bbox=d.bbox)))
            identity[d.id] = ref
            warning(scene, "detector_candidate_rejected", ref)
            continue
        ref = id_("B")
        polygon = fit["polygon"]
        anchor = np.mean(polygon, axis=0).tolist()
        if d.type in {"ball", "bob"}:
            try:
                anchor = geometry.fit_circle(image, d.bbox, style=style)["center"]
            except ValueError:
                pass
        # Use a polygon centroid for uneven contour sampling.
        import cv2

        moments = cv2.moments(np.array(polygon, np.float32))
        if (whole or d.type not in {"ball", "bob"}) and moments["m00"]:
            anchor = [moments["m10"] / moments["m00"], moments["m01"] / moments["m00"]]
        scene["bodies"].append(
            dict(
                id=ref,
                type=d.type,
                bbox=list(map(float, d.bbox)),
                mask=polygon,
                anchor=anchor,
                label_ids=[],
                mass=assumed("mass"),
                radius_m=None,
                on_surface=None,
                initial=dict(
                    position=dict(x=zero("m"), y=zero("m")),
                    velocity=dict(x=zero("m/s"), y=zero("m/s")),
                ),
            )
        )
        if fit["warning"]:
            warning(scene, fit["warning"], ref)
        identity[d.id] = ref
        evidence[ref] = fit
    for d in detections:
        if d.type == "pivot":
            ref = (
                "pivot"
                if not any(a["id"] == "pivot" for a in scene["annotations"])
                else id_("pivot_")
            )
            scene["annotations"].append(
                dict(
                    id=ref,
                    type="axis",
                    geometry=dict(
                        points=[[(d.bbox[0] + d.bbox[2]) / 2, (d.bbox[1] + d.bbox[3]) / 2]],
                        bbox=d.bbox,
                    ),
                )
            )
            identity[d.id] = ref
    exclusions = [
        *texts,
        *bodies,
        *[
            [
                p["center"][0] - p["radius_px"] - 2,
                p["center"][1] - p["radius_px"] - 2,
                p["center"][0] + p["radius_px"] + 2,
                p["center"][1] + p["radius_px"] + 2,
            ]
            for p in scene["pulleys"]
        ],
    ]
    for d in detections:
        check()
        if d.type not in {"rope", "rod", "spring"}:
            continue
        try:
            fit = (
                geometry.spring(image, d.bbox, exclusions, style=style)
                if d.type == "spring"
                else geometry.trace(
                    image,
                    d.bbox,
                    exclusions,
                    style=style,
                    min_segment_pixels=trace_min_pixels,
                    anchors=[
                        a["geometry"]["points"][0]
                        for a in scene["annotations"]
                        if a["id"] == "pivot"
                    ],
                )
            )
            points = np.array(fit["endpoints"] if d.type == "spring" else fit["points"])
            ref = id_("L")
            nearest = sorted(
                scene["bodies"],
                key=lambda b: float(np.linalg.norm(points - np.array(b["anchor"]), axis=1).min()),
            )
            if not nearest:
                raise ValueError("attachment_unreached")
            observed_ends = body_endpoints(points, scene["bodies"])
            if not observed_ends:
                raise ValueError("attachment_unreached")
            if scene["pulleys"] and len(nearest) >= 2 and d.type == "rope":
                if len(observed_ends) < 2:
                    raise ValueError("attachment_unreached")
                selected = sorted(
                    [r["body"] for r in observed_ends[:2]], key=lambda b: b["anchor"][0]
                )
                start, end = [
                    points[
                        np.argmin(np.linalg.norm(points - np.array(b["anchor"]), axis=1))
                    ].tolist()
                    for b in selected
                ]
                a, b = [o["id"] for o in selected]
                p = scene["pulleys"][0]
                cx, cy = p["center"]
                r = p["radius_px"]
                arc = [
                    [cx + r * math.cos(t), cy + r * math.sin(t)]
                    for t in np.linspace(math.pi, 2 * math.pi, 33)
                ]
                route = [start, *arc, end]
                link_choices[ref] = [
                    (a, b, 0.0),
                    (
                        b,
                        a,
                        math.dist(start, selected[1]["anchor"])
                        + math.dist(end, selected[0]["anchor"]),
                    ),
                ]
                warning(scene, "rope_route_assumed", ref)
            else:
                body = nearest[0]
                anchor = np.array(body["anchor"])
                end = points[np.argmin(np.linalg.norm(points - anchor, axis=1))].tolist()
                piv = next((a for a in scene["annotations"] if a["id"] == "pivot"), None)
                if piv and d.type in {"rope", "rod"}:
                    if (
                        float(
                            np.linalg.norm(
                                points - np.array(piv["geometry"]["points"][0]), axis=1
                            ).min()
                        )
                        > 20
                    ):
                        raise ValueError("attachment_unreached")
                    start = piv["geometry"]["points"][0]
                    end = body["anchor"]
                    a, b = "pivot", body["id"]
                else:
                    start = points[np.argmax(np.linalg.norm(points - anchor, axis=1))].tolist()
                    a, b = id_("support_"), body["id"]
                    scene["annotations"].append(
                        dict(id=a, type="axis", geometry=dict(points=[start]))
                    )
                    warning(scene, "support_anchor_assumed", ref)
                route = [start, end] if d.type == "spring" or piv else max(fit["segments"], key=len)
                if math.dist(route[0], start) > math.dist(route[-1], start):
                    route = route[::-1]
                route[0], route[-1] = start, end
                # A string ends on the bob's edge, not its centre. Route through the
                # observed contact so the drawn ink is followed (and fully lifted
                # when the page's own string swings); the length still ends at the
                # centre, the kink adds well under a pixel.
                touch = next((r["point"] for r in observed_ends if r["body"] is body), None)
                if (
                    piv
                    and d.type in {"rope", "rod"}
                    and touch
                    and math.dist(touch, start) > 3
                    and math.dist(touch, end) > 3
                ):
                    route = [start, touch, end]
            link = dict(
                id=ref,
                type=d.type,
                a=dict(ref=a, point=start),
                b=dict(ref=b, point=end),
                polyline=route,
                length_m=None,
                k=assumed("spring_constant") if d.type == "spring" else None,
                rest_length_m=assumed("spring_rest_length") if d.type == "spring" else None,
                coils=fit.get("coils"),
                damping=assumed("damping") if d.type == "spring" else None,
            )
            scene["links"].append(link)
            identity[d.id] = ref
            evidence[ref] = fit
        except ValueError as error:
            unknown(d, str(error))
    for d in detections:
        check()
        if d.id in identity:
            continue
        ref = id_("T")
        try:
            if d.type in {"arrow_force", "arrow_velocity", "axis", "dimension_line"}:
                fit = geometry.fit_line(image, d.bbox, texts, style=style)
                points = fit["points"]
                # Arrowhead has more ink than its tail in a small endpoint neighbourhood.
                ink = geometry.foreground(image)

                def density(p):
                    x, y = map(round, p)
                    return np.count_nonzero(ink[max(0, y - 8) : y + 9, max(0, x - 8) : x + 9])

                if density(points[0]) > density(points[-1]):
                    points = points[::-1]
                if d.type in {"arrow_force", "arrow_velocity"} and scene["bodies"]:

                    def nearest(p):
                        return min(math.dist(p, b["anchor"]) for b in scene["bodies"])

                    if nearest(points[0]) > nearest(points[-1]):
                        points = points[::-1]
                if d.type == "arrow_force" and scene["bodies"]:
                    body = min(scene["bodies"], key=lambda b: math.dist(b["anchor"], points[0]))
                    scene["forces"].append(
                        dict(
                            id=ref,
                            body=body["id"],
                            tail=points[0],
                            head=points[-1],
                            magnitude=None,
                            label="force",
                        )
                    )
                else:
                    ref = (
                        "velocity_"
                        if d.type == "arrow_velocity"
                        else "dimension_"
                        if d.type == "dimension_line"
                        else "axis_"
                    ) + ref
                    scene["annotations"].append(
                        dict(
                            id=ref,
                            type="dimension" if d.type == "dimension_line" else "axis",
                            geometry=dict(points=points, bbox=d.bbox),
                        )
                    )
                evidence[ref] = fit
            elif d.type == "trajectory_arc":
                fit = geometry.trajectory_arc(
                    image, d.bbox, scene["bodies"][0]["anchor"] if scene["bodies"] else None, texts
                )
                ref = "trajectory_" + ref
                scene["annotations"].append(
                    dict(id=ref, type="axis", geometry=dict(points=fit["points"], bbox=d.bbox))
                )
                evidence[ref] = fit
            else:
                kind = {
                    "text_label": "label",
                    "angle_mark": "angle_arc",
                    "ground_hatch": "ground_hatch",
                }.get(d.type, d.type)
                scene["annotations"].append(dict(id=ref, type=kind, geometry=dict(bbox=d.bbox)))
                if d.type not in {"text_label", "angle_mark", "ground_hatch"}:
                    warning(scene, "unknown_type", ref)
            identity[d.id] = ref
        except ValueError as error:
            unknown(d, str(error))
    for detection_id, ref in identity.items():
        evidence.setdefault(ref, {})["detection_id"] = detection_id
    rope = pulley_runs(image, scene, detections)
    if rope:
        # The short rod on the wheel is its fixed mounting bracket. Only the
        # continuous two-legged rope constrains these moving masses.
        removed = {link["id"] for link in scene["links"]}
        scene["links"] = [rope]
        scene["warnings"] = [w for w in scene["warnings"] if w["ref"] not in removed]
        link_choices.clear()
    if not scene["pulleys"] and not any(
        d.type in {"pivot", "rope", "rod", "spring"} for d in detections
    ):
        from .flight_path import register_flight, recover_flight

        if not any(a["id"].startswith("trajectory_") for a in scene["annotations"]):
            recover_flight(image, scene, evidence, texts)
        register_flight(scene, evidence)
        for ref, fit in evidence.items():
            if ref.startswith("trajectory_printed_") and "detection_id" in fit:
                identity[fit["detection_id"]] = ref
    confidences = {identity[d.id]: d.confidence for d in detections if d.id in identity}
    return scene, evidence, link_choices, confidences


def arrow_of(scene, body, reach=120.0):
    """The velocity arrow whose tail is nearest this body (and nearer it than any other)."""
    best = None
    for a in scene["annotations"]:
        points = a.get("geometry", {}).get("points", [])
        if not a["id"].startswith("velocity") or len(points) < 2:
            continue
        owner = min(scene["bodies"], key=lambda b: math.dist(points[0], b["anchor"]))
        gap = math.dist(points[0], body["anchor"])
        if owner["id"] == body["id"] and gap <= reach and (best is None or gap < best[0]):
            best = (gap, points)
    return best[1] if best else None


def extend_incline_to_body(scene):
    """A body resting on a slope proves the slope continues under it.

    A measured slope line can stop short (the block hides its upper part, or the
    detector box was partial); the block would then start clamped at the end of the
    measured line, far from where it is drawn. Extend the line along itself so the
    body's half-length fits, and say so.
    """
    sf = incline_of(scene)
    if not sf:
        return
    body = next((b for b in scene["bodies"] if b.get("on_surface") == sf["id"]), None)
    if not body:
        return
    a, b = np.array(sf["polyline"][0], float), np.array(sf["polyline"][-1], float)
    length = float(np.linalg.norm(b - a))
    if length < 1:
        return
    u = (b - a) / length
    half = 0.5 * max(body["bbox"][2] - body["bbox"][0], body["bbox"][3] - body["bbox"][1])
    t = float((np.array(body["anchor"]) - a) @ u)
    if t + half > length:
        sf["polyline"][-1] = (a + u * (t + half)).tolist()
        warning(scene, "incline_extended", sf["id"])


def printed_launch_height(scene, assignments):
    """(reading, drop in px) for a printed launch height such as "h = 10 m".

    A length named h/H, or one placed on a mostly vertical dimension line, read in a
    projectile figure with a floor below the ball. The reading is moved from the
    unplaced list to the launch height.
    """
    bodies = scene["bodies"]
    floors = [s["polyline"][0][1] for s in scene["surfaces"] if s["type"] == "floor"]
    if not bodies or not floors:
        return None
    ball = bodies[0]
    drop = max(floors) - ball["anchor"][1] - (ball["bbox"][3] - ball["bbox"][1]) / 2
    if drop <= 0:
        return None
    dimensions = {
        a["id"]: a["geometry"]["points"]
        for a in scene["annotations"]
        if a["type"] == "dimension" and len(a["geometry"].get("points", [])) >= 2
    }
    for row in assignments:
        if row["kind"] != "length" or not row["number"] or row["number"] <= 0:
            continue
        points = dimensions.get(row.get("ref"))
        vertical = bool(points) and abs(points[-1][1] - points[0][1]) > 2 * abs(
            points[-1][0] - points[0][0]
        )
        if (row.get("name") or "") in {"h", "H"} or (row["accepted"] and vertical):
            path = row.pop("unplaced_path", None)
            if path:
                scene["params"].pop(path.split(".")[-1], None)
            row.update(accepted=True, path="params.launch_height", reason="launch_height_label")
            for a in scene["annotations"]:
                if a["id"].startswith("OCR") and a["geometry"].get("bbox") == row["bbox"]:
                    a["bound_to"] = "params.launch_height"
            return row, drop
    return None


def slope_dimension(scene, points, label_box):
    """The slope's own ends when a printed dimension measures the whole slope.

    A dimension drawn alongside a slope is usually broken by its label ("50 m" in
    a gap), and detection often finds only the piece on one side. Measuring that
    piece as the printed length would shrink the scale. When the piece runs
    parallel to the slope, one of its ends lines up with an end of the slope and
    the label sits beyond its other end (in the gap), the dimension spans the slope.
    Returns the slope's ends, or None to keep the measured piece.
    """
    sf = incline_of(scene)
    if not sf or len(points) < 2 or not label_box:
        return None
    foot, tip = np.array(sf["polyline"][0], float), np.array(sf["polyline"][-1], float)
    span = float(np.linalg.norm(tip - foot))
    if span < 1:
        return None
    u = (tip - foot) / span
    a, b = np.array(points[0], float), np.array(points[-1], float)
    piece = b - a
    if np.linalg.norm(piece) < 0.15 * span:
        return None
    if abs(piece @ u) < math.cos(math.radians(6)) * np.linalg.norm(piece):
        return None
    ta, tb = sorted([float((a - foot) @ u), float((b - foot) @ u)])
    if tb - ta > 0.9 * span:
        return None  # the piece already spans the slope
    label = float((np.array(centre_of(label_box)) - foot) @ u)
    tolerance = 0.08 * span
    if not 0 < label < span:
        return None
    from_foot = abs(ta) <= tolerance and label > tb
    from_tip = abs(tb - span) <= tolerance and label < ta
    return [foot.tolist(), tip.tolist()] if from_foot or from_tip else None


def orphaned_slope_dimension(scene, label_box):
    """The slope's ends for a length label whose own target no longer exists.

    Returns them when a dimension annotation alongside the slope has the label in
    its gap (see slope_dimension); the label is then bound to the slope's length.
    """
    for a in scene["annotations"]:
        if a["type"] != "dimension":
            continue
        span = slope_dimension(scene, a["geometry"]["points"], label_box)
        if span:
            slope = incline_of(scene)
            for label in scene["annotations"]:
                box = label["geometry"].get("bbox")
                if (
                    label["type"] == "label"
                    and not label.get("bound_to")
                    and box
                    and np.allclose(box, label_box, atol=1.0)
                ):
                    label["bound_to"] = f"surfaces.{slope['id']}.length_m"
            return span
    return None


def centre_of(box):
    return [(box[0] + box[2]) / 2, (box[1] + box[3]) / 2]


def calibrate(scene, assignments, evidence):
    """Calibrate geometry and explicit priors, never overwrite a user/observed Value."""
    kind = scene["archetype"]
    bodies = scene["bodies"]
    links = scene["links"]
    params = scene["params"]
    compile_parameters(scene, assignments)
    if kind in {"incline_block", "incline_pulley"}:
        extend_incline_to_body(scene)
    S = 100.0
    measured = False
    height = printed_launch_height(scene, assignments) if kind == "projectile" else None
    if height:
        # A printed launch height is the drop from the launch point to the floor:
        # it sets the drawing scale so the simulated ball starts on the drawn one.
        row, drop_px = height
        S = drop_px / row["number"]
        measured = True
    for row in assignments if not measured else ():
        if not row["accepted"] or row["kind"] != "length":
            continue
        length = row["number"]
        if length is None or length <= 0:
            continue
        obj = next(
            (a for a in scene["annotations"] if a["id"] == row["ref"] and a["type"] == "dimension"),
            None,
        )
        link = next((link for link in links if link["id"] == row["ref"]), None)
        slope = next(
            (s for s in scene["surfaces"] if s["id"] == row["ref"] and s["type"] == "incline"),
            None,
        )
        points = (
            obj["geometry"]["points"]
            if obj
            else link["polyline"]
            if link
            else [slope["polyline"][0], slope["polyline"][-1]]
            if slope
            else None
        )
        if obj and kind in {"incline_block", "incline_pulley"}:
            points = slope_dimension(scene, points, row.get("bbox")) or points
        if not points and kind in {"incline_block", "incline_pulley"}:
            # The value's target was set aside (a split dimension piece read as a
            # rope, then dropped because the slope has no rope): the label still
            # measures the slope when it sits in the gap of a dimension beside it.
            points = orphaned_slope_dimension(scene, row.get("bbox"))
        if points:
            S = sum(math.dist(a, b) for a, b in zip(points, points[1:])) / length
            measured = True
            break
    if not measured:
        if kind == "pendulum" and links:
            S = math.dist(links[0]["a"]["point"], bodies[0]["anchor"])
        elif kind in {"incline_block", "incline_pulley"}:
            sf = incline_of(scene)
            S = math.dist(sf["polyline"][0], sf["polyline"][-1]) / 3
        elif kind == "projectile":
            S = scene["image"]["width"] * 0.75 / (20**2 / 9.81)
        elif kind == "spring_mass" and links:
            # Unprinted scale: the drawn spring is taken as 0.75 m against its
            # assumed 0.5 m rest length, so it starts stretched and never
            # over-compressed. Assumed like every other default scale.
            spring_link = next((x for x in links if x["type"] == "spring"), links[0])
            S = max(10.0, math.dist(spring_link["a"]["point"], spring_link["b"]["point"]) / 0.75)
    scene["frame"]["px_per_m"] = value(
        max(1e-6, S),
        "px/m",
        0.8 if measured else 0.0,
        "geometry" if measured else "prior",
        "given" if measured else "assumed",
    )

    def physical(n, u):
        return value(
            n,
            u,
            0.8 if measured else 0.0,
            "geometry" if measured else "prior",
            "given" if measured else "assumed",
        )

    for body in bodies:
        body["initial"]["position"] = {
            "x": physical(body["anchor"][0] / S, "m"),
            "y": physical(body["anchor"][1] / S, "m"),
        }
        if body["type"] in {"ball", "bob"}:
            body["radius_m"] = physical((body["bbox"][2] - body["bbox"][0]) / 2 / S, "m")
    for sf in scene["surfaces"]:
        if sf["type"] == "incline":
            sf["length_m"] = physical(math.dist(sf["polyline"][0], sf["polyline"][-1]) / S, "m")

    def param(key, v):
        old = params.get(key)
        if not old or old["status"] == "assumed" and old["source"] == "prior":
            params[key] = copy.deepcopy(v)

    def mirrored(sign, confidence=0.8):
        # Solvers use a right-facing convention; a measured left-facing system
        # records direction -1 and keeps every other parameter in that convention.
        if sign < 0:
            params["direction"] = value(-1.0, "1", confidence)

    if kind == "pendulum" and links:
        link = links[0]
        if link["b"]["ref"] == "pivot":
            link["a"], link["b"] = link["b"], link["a"]
            link["polyline"] = link["polyline"][::-1]
        pivot = link["a"]["point"]
        b = bodies[0]
        dx, dy = np.array(b["anchor"]) - np.array(pivot)
        link["length_m"] = link["length_m"] or physical(math.hypot(dx, dy) / S, "m")
        link["damping"] = link.get("damping") or value(0.0, "1/s", 0.0, "prior", "assumed")
        measured_angle = math.degrees(math.atan2(dx, dy))
        printed_angle = params.get("release_angle")
        if (
            printed_angle
            and printed_angle["source"] == "ocr"
            and (printed_angle["number"] or 0) > 0
            and measured_angle < -3
        ):
            # Textbooks label the unsigned opening from the vertical. The side
            # of the measured string supplies its sign in the solver frame.
            printed_angle["number"] *= -1
        if (
            printed_angle
            and printed_angle["number"] is not None
            and printed_angle["source"] in {"ocr", "vlm"}
            and abs(printed_angle["number"] - measured_angle) > 5
        ):
            warning(scene, "angle_mismatch", "pivot")
        param("release_angle", value(measured_angle, "deg"))
        param("angular_speed", zero("rad/s"))
        pendulum_speed(scene, assignments, link)
        release, speed = params["release_angle"], params["angular_speed"]
        if (
            release["source"] == "geometry"
            and abs(release["number"] or 0.0) < 3.0
            and not (speed["number"] or 0.0)
        ):
            # A bob printed at equilibrium with no printed angle or speed would never
            # move. Keep it where it is printed (frame zero reproduces the page) and
            # give it the speed it has there when swinging to an assumed amplitude.
            g = scene["constants"]["g"]["number"] or 9.81
            length = link["length_m"]["number"] or 1.0
            omega = math.sqrt(
                2 * g * (1 - math.cos(math.radians(AT_REST_RELEASE_DEG))) / length
            )
            params["angular_speed"] = value(omega, "rad/s", 0.0, "prior", "assumed")
            warning(scene, "release_angle_assumed", b["id"])
        angle, length = params["release_angle"]["number"], link["length_m"]["number"]
        initial_x, initial_y = dx / S, dy / S
        if angle is not None and length is not None:
            initial_x, initial_y = (
                length * math.sin(math.radians(angle)),
                length * math.cos(math.radians(angle)),
            )
        b["initial"]["position"] = {"x": physical(initial_x, "m"), "y": physical(initial_y, "m")}
    if kind in {"incline_block", "incline_pulley"}:
        sf = incline_of(scene)
        supported = next((b for b in bodies if b["on_surface"] == sf["id"]), bodies[0])
        bodies.sort(key=lambda b: b["id"] != supported["id"])
        origin = np.array(sf["polyline"][0])
        u = np.array(sf["polyline"][-1]) - origin
        u /= np.linalg.norm(u)
        mirrored(u[0])
        param(
            "start_position", physical(float((np.array(supported["anchor"]) - origin) @ u) / S, "m")
        )
        param("initial_speed", assumed("initial_speed"))
        arrow = arrow_of(
            scene,
            supported,
            reach=1.5 * max(np.subtract(supported["bbox"][2:], supported["bbox"][:2])),
        )
        if arrow and params["initial_speed"]["source"] == "prior":
            axis = np.subtract(arrow[-1], arrow[0])
            along = axis @ u
            if abs(along) > 0.85 * np.linalg.norm(axis):
                params["initial_speed"] = {
                    **assumed("arrow_speed"),
                    "number": math.copysign(assumed("arrow_speed")["number"], along),
                }
                warning(scene,"speed_assumed_from_arrow",supported["id"])
        param("applied_force", zero("N"))
        if kind == "incline_block" and supported["type"] == "ball":
            # A drawn ball or cylinder on a slope rolls (textbook convention).
            param("inertia_factor", assumed("inertia_factor"))
            warning(scene, "rolling_assumed", supported["id"])
    if kind == "spring_mass" and links:
        link = links[0]
        b = bodies[0]
        if link["a"]["ref"] == b["id"]:
            link["a"], link["b"] = link["b"], link["a"]
            link["polyline"] = link["polyline"][::-1]
        vertical = abs(link["b"]["point"][1] - link["a"]["point"][1]) > abs(
            link["b"]["point"][0] - link["a"]["point"][0]
        )
        param("vertical", value(int(vertical), "1"))
        half = (b["bbox"][3] - b["bbox"][1]) / 2 if vertical else (b["bbox"][2] - b["bbox"][0]) / 2
        side = 1.0
        if not vertical:
            side = 1.0 if b["anchor"][0] >= link["a"]["point"][0] else -1.0
            mirrored(side)
        gap = (
            b["anchor"][1] - link["a"]["point"][1]
            if vertical
            else side * (b["anchor"][0] - link["a"]["point"][0])
        ) - half
        if gap <= 0:
            warning(scene, "unsupported_spring_orientation", link["id"])
            scene["archetype"] = "unsupported"
        param("initial_stretch", physical(gap / S - link["rest_length_m"]["number"], "m"))
        param("initial_speed", assumed("initial_speed"))
        # The v1 spring solver models an ideal frictionless guide, not a contact.
        for body in bodies:
            body["on_surface"] = None
    if kind == "projectile":
        bodies[0]["on_surface"] = None  # the launch surface is not a continuing constraint
        speed = next((r for r in assignments if r["accepted"] and r["kind"] == "speed"), None)
        # "uₓ = 6 m/s" / "vx = ..." names the horizontal component: the launch is
        # horizontal unless an angle is printed (a printed angle is kept by param()).
        horizontal = bool(
            speed and re.fullmatch(r"[uv]_?[xX]", str(speed.get("name") or "").replace("ₓ", "x"))
        )
        if horizontal:
            param("launch_angle", value(0.0, "deg", speed["confidence"], "ocr"))
        arrow = next((a for a in scene["annotations"] if a["id"].startswith("velocity")), None)
        printed = next(
            (a for a in scene["annotations"] if a["id"].startswith("trajectory_printed_")), None
        )
        if printed:
            points = printed["geometry"]["points"]
            dx = points[-1][0] - points[0][0]
            mirrored(dx)
            marks = [
                a["geometry"]["bbox"]
                for a in scene["annotations"]
                if a["type"] == "angle_arc" and a["geometry"].get("bbox")
            ]
            # A bare number next to a launch angle mark can lose its degree glyph
            # during OCR. Require a unique adjacent number and an actual angle mark.
            angles = []
            for a in scene["annotations"]:
                g = a["geometry"]
                raw = str(g.get("text") or "").strip()
                box = g.get("bbox")
                if not box or not a["id"].startswith("OCR"):
                    continue
                center = np.mean(np.reshape(box, (2, 2)), axis=0)
                if math.dist(center, points[0]) > 0.35 * abs(dx):
                    continue
                if (
                    re.fullmatch(r"\d{1,2}(?:\.\d+)?", raw)
                    and float(raw) <= 90
                    and any(
                        math.dist(center, np.mean(np.reshape(m, (2, 2)), axis=0))
                        < 2 * max(m[2] - m[0], m[3] - m[1])
                        for m in marks
                    )
                ):
                    angles.append(float(raw))
                # Preserve the printed magnitude when the OCR dropped the
                # superscript on a named speed. Its inferred unit remains marked.
                match = re.fullmatch(
                    r"[uv](?:_?[xₓ])?\s*=\s*(\d+(?:\.\d+)?)\s*m\s*s\W*[a-z¹1-]{0,2}", raw, re.I
                )
                if match and not speed:
                    param(
                        "launch_speed", value(float(match[1]), "m/s", 0.55, "constraint", "assumed")
                    )
            if len(angles) == 1:
                param("launch_angle", value(angles[0], "deg", 0.6, "constraint", "assumed"))
            tangent = evidence[printed["id"]]["angle_deg"] * (1 if dx > 0 else -1)
            if arrow:
                tail, head = arrow["geometry"]["points"]
                ax, ay = np.subtract(head, tail)
                if ax * dx > 0 and math.dist(tail, points[0]) < 0.15 * abs(dx):
                    tangent = math.degrees(math.atan2(-ay, abs(ax)))
            param("launch_angle", value(max(0.0, tangent) if tangent > 3 else 0.0, "deg"))
        elif arrow:
            points = arrow["geometry"]["points"]
            dx, dy = np.array(points[-1]) - np.array(points[0])
            mirrored(dx)
            angle = math.degrees(math.atan2(-dy, abs(dx)))
            # A launch arrow drawn level is horizontal: a fraction of a pixel of
            # drop over its length (-0.1 deg) is drawing noise, not a downward
            # throw, and must not fail the 0-90 deg check and fall back to 45 deg.
            if abs(angle) < 3.0:
                angle = 0.0
            param("launch_angle", value(angle, "deg"))
        else:
            fit = next((v for k, v in evidence.items() if k.startswith("trajectory")), None)
            if fit:
                # The arc lies on the side the ball travels; its tangent sign flips with it.
                xs = [p[0] for p in fit["points"]]
                side = 1.0 if sum(xs) / len(xs) >= bodies[0]["anchor"][0] else -1.0
                mirrored(side, fit["confidence"])
                param("launch_angle", value(side * fit["angle_deg"], "deg", fit["confidence"]))
            else:
                # No launch vector or arc was measured: a declared prior, never a measurement.
                param("launch_angle", assumed("launch_angle"))
                warning(scene, "launch_angle_assumed")
        param(
            "launch_speed",
            value(speed["number"], "m/s", speed["confidence"], "ocr")
            if speed
            else assumed("launch_speed"),
        )
        floors = [s["polyline"][0][1] for s in scene["surfaces"] if s["type"] == "floor"]
        radius = (bodies[0]["bbox"][3] - bodies[0]["bbox"][1]) / 2
        if height:
            row = height[0]
            params["launch_height"] = value(row["number"], "m", row["confidence"], "ocr", "given")
        elif printed and points[-1][1] - points[0][1] > max(radius, 0.03 * abs(dx)):
            param("launch_height", physical((points[-1][1] - points[0][1])/S, "m"))
        elif floors:
            param(
                "launch_height",
                physical(max(0.0, max(floors) - bodies[0]["anchor"][1] - radius) / S, "m"),
            )
        else:
            param("launch_height", value(0.0, "m", 0.0, "prior", "assumed"))
            warning(scene, "launch_height_assumed")
        bodies[0]["initial"]["position"]["y"] = physical(-params["launch_height"]["number"], "m")
        bodies[0]["initial"]["position"]["x"] = physical(0.0, "m")
    if kind in {"atwood", "table_pulley", "incline_pulley"}:
        param("initial_speed", assumed("initial_speed"))
        param("initial_displacement", zero("m"))
    if (
        kind == "atwood"
        and len(bodies) == 2
        and all(b["mass"]["status"] == "assumed" for b in bodies)
        and bodies[0]["mass"]["number"] == bodies[1]["mass"]["number"]
    ):
        # Two unread default masses balance exactly; the larger drawn body is
        # assumed heavier so the machine moves. Flagged like any assumption.
        heavier = max(
            bodies,
            key=lambda b: (
                (b["bbox"][2] - b["bbox"][0]) * (b["bbox"][3] - b["bbox"][1]),
                b["anchor"][0],
            ),
        )
        heavier["mass"] = {**assumed("mass"), "number": 2.0}
        warning(scene, "mass_assumed_unequal", heavier["id"])
    if kind == "table_pulley":
        bodies.sort(key=lambda b: not bool(b["on_surface"]))
        if scene["pulleys"]:
            mirrored(scene["pulleys"][0]["center"][0] - bodies[0]["anchor"][0])
    if kind == "collision_1d":
        param("restitution", assumed("restitution"))
        bodies.sort(key=lambda b: b["anchor"][0])
        # A drawn velocity arrow without a readable speed gives the direction only;
        # its magnitude is a declared prior, flagged like every other assumption.
        for body in bodies:
            v = body["initial"]["velocity"]["x"]
            if v["status"] != "assumed" or v["source"] != "prior":
                continue
            arrow = arrow_of(scene, body)
            if arrow:
                dx = arrow[-1][0] - arrow[0][0]
                body["initial"]["velocity"]["x"] = {
                    **assumed("arrow_speed"),
                    "number": math.copysign(assumed("arrow_speed")["number"], dx),
                }
                warning(scene, "speed_assumed_from_arrow", body["id"])
    bindings = []

    def bind(id_, path, category, low, high, unit, handle=None):
        bindings.append(
            dict(
                id=id_,
                path=path,
                **{"class": category},
                control=dict(
                    min=float(low),
                    max=float(high),
                    step=0.01,
                    unit=unit,
                    locked=category == "geometry",
                ),
                labels=[a["id"] for a in scene["annotations"] if a.get("bound_to") == path],
                handle=handle,
            )
        )

    for b in bodies:
        bind(
            "mass_" + b["id"],
            f"bodies.{b['id']}.mass",
            "physics",
            0.01,
            max(100, (b["mass"]["number"] or 0) * 2),
            "kg",
        )
    bind("g", "constants.g", "physics", 0.1, 30, "m/s^2")
    for key, v in params.items():
        if key.startswith("unplaced_") or key in {"vertical", "direction"}:
            continue
        lo, hi = {
            "release_angle": (-80, 80),
            "angular_speed": (-10, 10),
            "launch_angle": (0, 85),
            "restitution": (0, 1),
            "initial_speed": (-30, 30),
            "applied_force": (-100, 100),
            "inertia_factor": (0, 1),
        }.get(key, (-10, 50))
        if key == "start_position":
            # Distance up the slope from its foot: the whole drawn slope, so the
            # body can be dragged anywhere on it, never past its ends.
            slope = incline_of(scene)
            if slope and slope.get("length_m") and slope["length_m"]["number"]:
                lo, hi = 0.0, float(slope["length_m"]["number"])
        if v["number"] is not None:
            lo = min(lo, v["number"])
            hi = max(hi, v["number"])
        bind(
            key,
            "params." + key,
            "initial"
            if key not in {"restitution", "applied_force", "inertia_factor"}
            else "physics",
            lo,
            hi,
            v["unit"],
            {
                "release_angle": "bob",
                "start_position": "block",
                "initial_stretch": "spring_end",
                "launch_angle": "launch",
                "launch_speed": "launch",
                "initial_displacement": "pulley_0",
            }.get(key),
        )
    for sf in scene["surfaces"]:
        if sf["type"] == "incline":
            bind(
                "theta_" + sf["id"],
                f"surfaces.{sf['id']}.angle_deg",
                "geometry",
                1,
                89,
                "deg",
                "incline_tip",
            )
            bind(
                "length_" + sf["id"],
                f"surfaces.{sf['id']}.length_m",
                "geometry",
                0.1,
                max(10, sf["length_m"]["number"] * 2),
                "m",
            )
        if any(b["on_surface"] == sf["id"] for b in bodies):
            for name in ("mu_s", "mu_k"):
                bind(name + "_" + sf["id"], f"surfaces.{sf['id']}.{name}", "physics", 0, 2, "1")
    for link in links:
        if kind == "pendulum":
            bind(
                "pendulum_length",
                f"links.{link['id']}.length_m",
                "initial",
                0.1,
                max(3, link["length_m"]["number"] * 2),
                "m",
            )
        if link["type"] == "spring":
            bind("k_" + link["id"], f"links.{link['id']}.k", "physics", 1, 1000, "N/m")
        if link["damping"]:
            bind(
                "damping_" + link["id"],
                f"links.{link['id']}.damping",
                "physics",
                0,
                30,
                link["damping"]["unit"],
            )
    if kind == "collision_1d":
        for b in bodies:
            bind("v_" + b["id"], f"bodies.{b['id']}.initial.velocity.x", "initial", -30, 30, "m/s")
            bind(
                "x_" + b["id"],
                f"bodies.{b['id']}.initial.position.x",
                "initial",
                0,
                scene["image"]["width"] / S,
                "m",
                "collision_" + b["id"],
            )
    scene["bindings"] = bindings
    # An assumed surface has no source ink; repairing lines under it would invent one.
    scene["repairs"] = sprites.repairs(
        bodies, [s for s in scene["surfaces"] if not is_assumed_surface(s)]
    )
    return scene
