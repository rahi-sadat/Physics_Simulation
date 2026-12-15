# SPDX-License-Identifier: AGPL-3.0-only
"""Rank solver capabilities using measured topology and explicit contradictions.

Every failed requirement is classified in code:

* ``MISSING``: evidence a detector or measurement could have missed (a pivot at a
  rod end, a floor under two carts, a launch vector). The remaining evidence is
  still consistent with the template, and the named ``assumption`` says exactly
  what would be assumed to simulate anyway.
* ``CONFLICTING``: evidence that contradicts the template (an extra body, a second
  rope, a body resting on the wrong surface). No assumption reconciles it.

A template whose failures are all ``MISSING`` *with* a declared assumption can be
simulated tentatively; the result is flagged, never upgraded to extracted. A
``MISSING`` failure without an assumption (no spring at all, no second mass) stays
unsupported: nothing here invents bodies or links.
"""

from collections import namedtuple
import math

from .associate import distance

MISSING = "missing"
CONFLICTING = "conflicting"
NEAR_SURFACE_PX = 48.0
MAX_ASSUMPTIONS = 2

Match = namedtuple("Match", "archetype confidence reason tentative assumptions")


def _near(body, surfaces, kind, reach=NEAR_SURFACE_PX):
    """Nearest surface of ``kind`` within ``reach`` of the body mask, or None."""
    best = None
    for sf in surfaces.values():
        if sf["type"] != kind:
            continue
        gap = min(distance(p, sf["polyline"]) for p in body["mask"])
        if gap <= reach and (best is None or gap < best[1]):
            best = (sf["id"], gap)
    return best


def hypotheses(scene):
    bodies, links, pulleys = (scene[k] for k in ("bodies", "links", "pulleys"))
    surfaces = {s["id"]: s for s in scene["surfaces"]}
    ids = {b["id"] for b in bodies}
    supported = [b for b in bodies if b.get("on_surface") in surfaces]
    ropes = [
        link
        for link in links
        if link["type"] == "rope" and {link["a"]["ref"], link["b"]["ref"]} == ids
    ]
    active = [link for link in links if link["a"]["ref"] in ids or link["b"]["ref"] in ids]
    springs = [link for link in active if link["type"] == "spring"]
    rows = []

    def requirement(passed, description, kind=CONFLICTING, assumption=None):
        return (bool(passed), description, kind, assumption if not passed else None)

    def candidate(kind, requirements):
        good = [r[1] for r in requirements if r[0]]
        bad = [r for r in requirements if not r[0]]
        missing = [r[1] for r in bad if r[2] == MISSING]
        conflicting = [r[1] for r in bad if r[2] == CONFLICTING]
        assumptions = [(r[1], r[3]) for r in bad if r[2] == MISSING and r[3]]
        assumable = (
            bool(bad)
            and not conflicting
            and len(assumptions) == len(missing)
            and len(assumptions) <= MAX_ASSUMPTIONS
        )
        rows.append(
            dict(
                archetype=kind,
                confidence=0.9 if not bad else max(0.0, 0.5 - 0.15 * len(bad)),
                supporting=good,
                contradictions=[r[1] for r in bad],
                missing=missing,
                conflicting=conflicting,
                assumptions=[dict(description=d, key=k) for d, k in assumptions],
                tentative_possible=assumable,
                score=float(10 * len(bad) - len(good)),
            )
        )

    known = all(b["type"] in {"block", "ball", "bob", "cart"} for b in bodies)

    def count(expected):
        description = (
            "solver supports one moving body"
            if expected == 1
            else "solver supports two moving bodies"
        )
        if len(bodies) == expected:
            return requirement(True, description)
        # A missed mass cannot be assumed; an extra mass contradicts the template.
        return requirement(False, description, MISSING if len(bodies) < expected else CONFLICTING)

    types = requirement(known, "moving body types are supported")
    single = [count(1), types]
    pair = [count(2), types]
    body = bodies[0] if len(bodies) == 1 else None
    pendulum_links = [
        link
        for link in active
        if link["type"] in {"rope", "rod"} and "pivot" in {link["a"]["ref"], link["b"]["ref"]}
    ]
    hanging = [link for link in active if link["type"] in {"rope", "rod"}]
    pivot_text = "one measured link connects bob and fixed pivot"
    if len(pendulum_links) == 1:
        pivot_link = requirement(True, pivot_text)
    elif len(hanging) == 1 and len(active) == 1 and not pulleys:
        pivot_link = requirement(False, pivot_text, MISSING, "pivot_at_link_end")
    elif not hanging:
        pivot_link = requirement(False, pivot_text, MISSING)
    else:
        pivot_link = requirement(False, pivot_text)
    round_ball = body is not None and body["type"] == "ball"
    candidate(
        "pendulum",
        single
        + [
            requirement(
                any(b["type"] == "bob" for b in bodies),
                "a pendulum bob was measured",
                MISSING if round_ball else CONFLICTING,
                "body_class_bob" if round_ball else None,
            ),
            pivot_link,
            # Zero links is missing evidence (counted above), not an extra device.
            requirement(
                len(active) <= 1 and not pulleys, "no additional device constrains the bob"
            ),
        ],
    )
    candidate(
        "spring_mass",
        single
        + [
            requirement(
                len(springs) == 1,
                "one spring connects the moving body",
                MISSING if not springs else CONFLICTING,
            ),
            requirement(
                len(active) <= 1 and not pulleys,
                "no additional device constrains the spring mass",
            ),
        ],
    )
    pulley_common = pair + [
        requirement(
            len(pulleys) == 1,
            "one fixed pulley was measured",
            MISSING if not pulleys else CONFLICTING,
        ),
        requirement(
            len(ropes) == 1, "one rope connects both bodies", MISSING if not ropes else CONFLICTING
        ),
        requirement(len(active) == 1, "both bodies share one mechanical link"),
    ]

    def legs():
        """Measured rope-leg directions next to each body: 'vertical' or 'sloped'."""
        result = []
        for rope in ropes:
            route = rope["polyline"]
            if len(route) < 2:
                continue
            for a, b in ((route[0], route[1]), (route[-1], route[-2])):
                dx, dy = b[0] - a[0], b[1] - a[1]
                result.append("vertical" if abs(dx) <= abs(dy) * 0.35 else "sloped")
        return result

    rope_legs = legs()
    candidate(
        "atwood",
        pulley_common
        + [
            requirement(not supported, "both rope-connected masses are hanging"),
            # A missed table or incline must not turn its system into an Atwood machine.
            requirement(
                not rope_legs or all(leg == "vertical" for leg in rope_legs),
                "both measured rope legs hang vertically",
            ),
        ],
    )

    def one_contact(kind, description, assumption):
        if len(supported) == 1 and surfaces[supported[0]["on_surface"]]["type"] == kind:
            return requirement(True, description)
        if len(bodies) == 2 and not supported:
            near = [_near(b, surfaces, kind) for b in bodies]
            if sum(1 for n in near if n) == 1:
                return requirement(False, description, MISSING, assumption)
            if not any(s["type"] == kind for s in surfaces.values()):
                # The surface itself was missed; nothing may invent it for a pulley system.
                return requirement(False, description, MISSING)
        return requirement(False, description)

    candidate(
        "table_pulley",
        pulley_common
        + [
            one_contact(
                "floor",
                "one body contacts a horizontal table and the other hangs",
                "contact_nearest_floor",
            )
        ],
    )
    candidate(
        "incline_pulley",
        pulley_common
        + [
            one_contact(
                "incline",
                "one body contacts an incline and the other hangs",
                "contact_nearest_incline",
            )
        ],
    )
    incline_text = "the moving body contacts an incline"
    if len(supported) == 1 and surfaces[supported[0]["on_surface"]]["type"] == "incline":
        incline_contact = requirement(True, incline_text)
    elif body is not None and not supported and _near(body, surfaces, "incline"):
        incline_contact = requirement(False, incline_text, MISSING, "contact_nearest_incline")
    elif not any(s["type"] == "incline" for s in surfaces.values()):
        incline_contact = requirement(False, incline_text, MISSING)
    else:
        incline_contact = requirement(False, incline_text)
    candidate(
        "incline_block",
        single
        + [
            incline_contact,
            requirement(
                not active and not pulleys, "no rope spring or pulley constrains the block"
            ),
        ],
    )
    floor_text = "both bodies contact the same horizontal surface"
    if (
        len(supported) == 2
        and supported[0]["on_surface"] == supported[1]["on_surface"]
        and surfaces[supported[0]["on_surface"]]["type"] == "floor"
    ):
        floor_contact = requirement(True, floor_text)
    elif len(bodies) == 2 and not supported:
        floors = [_near(b, surfaces, "floor") for b in bodies]
        if not any(s["type"] == "floor" for s in surfaces.values()):
            floor_contact = requirement(False, floor_text, MISSING, "floor_under_bodies")
        elif all(floors) and floors[0][0] == floors[1][0]:
            floor_contact = requirement(False, floor_text, MISSING, "contact_nearest_floor")
        else:
            floor_contact = requirement(False, floor_text)
    else:
        floor_contact = requirement(False, floor_text)
    candidate(
        "collision_1d",
        pair
        + [
            floor_contact,
            requirement(not active and not pulleys, "the bodies move without mechanical links"),
        ],
    )
    launch = any(
        a["id"].startswith(("velocity", "trajectory", "launch")) for a in scene["annotations"]
    )
    round_bob = body is not None and body["type"] == "bob"
    candidate(
        "projectile",
        single
        + [
            requirement(
                any(b["type"] == "ball" for b in bodies),
                "a projectile body was measured",
                MISSING if round_bob else CONFLICTING,
                "body_class_ball" if round_bob else None,
            ),
            requirement(
                launch, "a launch vector or trajectory was measured", MISSING, "launch_angle_prior"
            ),
            requirement(
                any(s["type"] == "floor" for s in surfaces.values()),
                "a landing reference was measured",
                MISSING,
                "ground_under_body",
            ),
            requirement(not active and not pulleys, "the projectile has no mechanical link"),
        ],
    )
    if not bodies:
        for row in rows:
            row["tentative_possible"] = False
            row["assumptions"] = []
    return sorted(rows, key=lambda r: (r["score"], r["archetype"]))


def match(scene):
    """Return the unique contradiction-free template, else a unique tentative one."""
    rows = hypotheses(scene)
    valid = [r for r in rows if not r["contradictions"]]
    if len(valid) == 1:
        return Match(valid[0]["archetype"], valid[0]["confidence"], None, False, [])
    if len(valid) > 1:
        return Match(
            "unsupported",
            0.0,
            "Several physical interpretations remain plausible; review the measured contacts and links.",
            False,
            [],
        )
    tentative = [r for r in rows if r["tentative_possible"]]
    if tentative:
        best = tentative[0]
        tied = [r for r in tentative if r["score"] == best["score"]]
        if len(tied) == 1:
            reason = "Tentative interpretation; assumed: " + "; ".join(
                a["description"] for a in best["assumptions"]
            )
            return Match(
                best["archetype"],
                min(best["confidence"], 0.4),
                reason,
                True,
                best["assumptions"],
            )
        return Match(
            "unsupported",
            0.0,
            "Several tentative interpretations tie; choose one explicitly: "
            + ", ".join(r["archetype"] for r in tied),
            False,
            [],
        )
    best = rows[0]
    if best["conflicting"]:
        detail = "; ".join(best["conflicting"])
    else:
        detail = "missing evidence cannot be assumed: " + "; ".join(best["missing"])
    return Match(
        "unsupported",
        0.0,
        "Detected objects and attachments do not match a supported mechanics archetype. " + detail,
        False,
        [],
    )


def weight_arrow(scene, force):
    """A gravity-aligned arrow from a body with no magnitude may be its own weight."""
    body = next((b for b in scene["bodies"] if b["id"] == force["body"]), None)
    if body is None or force.get("magnitude") is not None:
        return False
    reach = max(
        12.0,
        math.hypot(body["bbox"][2] - body["bbox"][0], body["bbox"][3] - body["bbox"][1]) * 0.65,
    )
    if math.dist(force["tail"], body["anchor"]) > reach:
        return False
    dx, dy = force["head"][0] - force["tail"][0], force["head"][1] - force["tail"][1]
    norm = math.hypot(dx, dy)
    if norm < 3:
        return False
    gx, gy = scene["frame"]["gravity"]
    return (dx * gx + dy * gy) / (norm * math.hypot(gx, gy)) >= 0.92
