# SPDX-License-Identifier: AGPL-3.0-only
"""Structural validity, supported physics and evidence completeness are distinct."""

from .validate import violations


MESSAGES = {
    "weights_unavailable": (
        "Install a compatible local 21-class mechanics checkpoint, or use Advanced authoring.",
        "supply_model",
    ),
    "attachment_unreached": (
        "A measured link endpoint does not reach its object. Reconnect the endpoint in Fix interpretation.",
        "reconnect",
    ),
    "attachment_invalid": (
        "A link has incompatible endpoints. Select the link and correct its connections.",
        "reconnect",
    ),
    "rope_route_assumed": (
        "The rope wrap is inferred. Check both endpoints and the pulley route.",
        "review_rope",
    ),
    "multiple_figures": (
        "Several figure regions were found. Choose the intended panel before interpreting the scene.",
        "choose_figure",
    ),
    "invalid_mass": ("Enter a positive mass for this body.", "edit_parameter"),
    "ambiguous_interpretation": (
        "Several physical interpretations remain plausible. Review contacts and connections.",
        "choose_interpretation",
    ),
    "detector_failed": (
        "Local object detection failed. The original image is retained for manual authoring.",
        "author_scene",
    ),
    "ocr_failed": (
        "Local OCR failed. Enter the missing physical values and units.",
        "edit_parameter",
    ),
    "tentative_interpretation": (
        "This interpretation assumes evidence the detector did not find. Review the listed assumptions or choose another interpretation.",
        "review_assumptions",
    ),
    "pivot_assumed": (
        "No pivot was detected; the far end of the measured link is assumed to be the pivot.",
        "review_assumptions",
    ),
    "bob_recovered": (
        "The bob outline was measured at the free end of the string. Check the highlighted shape.",
        "review",
    ),
    "pivot_recovered": (
        "The pivot was recovered from the rod end resting on measured support ink, not from the detector.",
        "review",
    ),
    "floor_recovered": (
        "The floor was recovered from a measured line above ground hatching, not from the detector.",
        "review",
    ),
    "floor_assumed": (
        "No floor was detected; a horizontal surface is assumed under the bodies.",
        "review_assumptions",
    ),
    "contact_assumed": (
        "The body is assumed to rest on the nearest measured surface.",
        "review_assumptions",
    ),
    "body_class_assumed": (
        "The moving body's class is assumed from the surrounding arrangement.",
        "review_assumptions",
    ),
    "launch_angle_assumed": (
        "No launch vector or trajectory was measured; the launch angle is a declared prior.",
        "confirm_parameter",
    ),
    "launch_height_assumed": (
        "No landing reference was measured; launch height is assumed to be zero.",
        "confirm_parameter",
    ),
    "forced_interpretation": (
        "Assumed interpretation: the diagram was completed with assumed parts and values so it can be simulated. Review the listed assumptions.",
        "review_assumptions",
    ),
    "pendulum_candidate_assumed": (
        "Several similar pendulum bobs were found; the first is simulated. Choose another candidate if it is wrong.",
        "review_assumptions",
    ),
    "body_assumed": (
        "A moving body was not detected; an assumed body is simulated.",
        "review_assumptions",
    ),
    "link_assumed": (
        "A rod, rope or spring was not detected; an assumed one is drawn dashed.",
        "review_assumptions",
    ),
    "incline_assumed": (
        "No slope was detected; an assumed 30\u00b0 incline is used.",
        "review_assumptions",
    ),
    "pulley_assumed": (
        "No pulley was detected; an assumed pulley is used.",
        "review_assumptions",
    ),
    "extra_body_ignored": (
        "Extra detected bodies were set aside to fit the simulated system.",
        "review_assumptions",
    ),
    "extra_link_ignored": (
        "Extra detected links were set aside to fit the simulated system.",
        "review_assumptions",
    ),
    "extra_pulley_ignored": (
        "A detected pulley was set aside to fit the simulated system.",
        "review_assumptions",
    ),
    "force_ignored": (
        "A drawn force without a value is not applied in the simulation.",
        "review_assumptions",
    ),
    "value_assumed": (
        "An unreadable or impossible value was replaced by an assumed default.",
        "review_assumptions",
    ),
    "body_position_assumed": (
        "A body position was adjusted so the bodies do not overlap.",
        "review_assumptions",
    ),
    "unknown_object_ignored": (
        "Unrecognized objects are kept as labels and not simulated.",
        "review_assumptions",
    ),
    "mass_assumed_unequal": (
        "Neither mass was read; the larger drawn body is assumed to be 2 kg and the other 1 kg.",
        "confirm_parameter",
    ),
    "link_extended": (
        "A rope, rod or spring box stopped short of a body; it was extended along the measured ink that reaches the body.",
        "review",
    ),
    "static_friction_assumed": (
        "Only kinetic friction was read; static friction is assumed equal to it.",
        "confirm_parameter",
    ),
    "indexed_label_assumed": (
        "A value named for body 1 or 2 (such as m1 or v2) was far from the bodies; it was given to the bodies in left-to-right order.",
        "review_assumptions",
    ),
    "sole_owner_label": (
        "A printed value was far from its object but could only belong to it (one body or one slope); it was placed there.",
        "review",
    ),
    "rolling_assumed": (
        "A round body on a slope is taken to roll without slipping as a solid sphere (I = 2/5 m r²); set the inertia factor to 0.5 for a cylinder or 0 to slide.",
        "confirm_parameter",
    ),
    "release_angle_assumed": (
        "The bob is printed at rest with no angle or speed; it is given the speed that swings it to an assumed ±15°. Drag the bob or set the angle or speed.",
        "confirm_parameter",
    ),
    "rolling_slips": (
        "The friction given is too small for rolling without slipping; the body slides with kinetic friction.",
        "review",
    ),
    "incline_extended": (
        "The measured slope line stopped before the body resting on it; it was extended along itself to reach the body.",
        "review",
    ),
    "speed_assumed_from_arrow": (
        "A velocity arrow is drawn without a readable speed; its direction is used with an assumed 1 m/s.",
        "confirm_parameter",
    ),
    "force_role_assumed": (
        "An unlabelled arrow aligned with gravity is treated as the body's weight.",
        "review_assumptions",
    ),
}
TENTATIVE_CODES = {
    "tentative_interpretation",
    "pivot_assumed",
    "floor_assumed",
    "contact_assumed",
    "body_class_assumed",
    "launch_angle_assumed",
    "launch_height_assumed",
    "force_role_assumed",
    "speed_assumed_from_arrow",
    "indexed_label_assumed",
    "static_friction_assumed",
    "forced_interpretation",
    "mass_assumed_unequal",
    "pendulum_candidate_assumed",
    "body_assumed",
    "link_assumed",
    "incline_assumed",
    "pulley_assumed",
    "extra_body_ignored",
    "extra_link_ignored",
    "extra_pulley_ignored",
    "force_ignored",
    "value_assumed",
    "body_position_assumed",
    "unknown_object_ignored",
}


def assess(scene, evidence, interpretation=None):
    errors = violations(scene)
    issues = []
    blocking = {code for code, _ in errors}
    for w in scene["warnings"]:
        code = w["code"]
        message, action = MESSAGES.get(
            code, ("Review this retained observation in Fix interpretation.", "review")
        )
        classical_supported = scene["archetype"] != "unsupported" and any(
            w["code"] == "classical_vision" for w in scene["warnings"]
        )
        if code == "weights_unavailable" and classical_supported:
            message, action = (
                "Model inference is unavailable. This interpretation uses measured classical vision; review its evidence.",
                "review_classical_evidence",
            )
        issues.append(
            dict(
                code=code,
                ref=w.get("ref"),
                path=None,
                severity="error"
                if code in blocking or code == "weights_unavailable" and not classical_supported
                else "warning",
                message=message,
                action=action,
            )
        )
    for row in evidence.unassigned_labels:
        issues.append(
            dict(
                code="unassigned_label",
                ref=row.get("ref"),
                path=row.get("unplaced_path"),
                severity="warning",
                message=f"Assign the label {row['text']!r} to a physical quantity, including its unit.",
                action="assign_label",
            )
        )
    for row in evidence.assumptions:
        if row["path"] in {b["path"] for b in scene["bindings"]} or row["path"] == "frame.px_per_m":
            issues.append(
                dict(
                    code="assumed_parameter",
                    ref=None,
                    path=row["path"],
                    severity="warning",
                    message=f"{row['path']} is assumed; confirm its value and unit.",
                    action="confirm_parameter",
                )
            )
    status = "ready"
    if (
        any(w["code"] == "weights_unavailable" for w in scene["warnings"])
        and scene["archetype"] == "unsupported"
    ):
        status = "needs_model"
    elif scene["archetype"] == "unsupported":
        status = "unsupported"
    elif errors and blocking <= {
        "invalid_mass",
        "invalid_link_value",
        "unresolved_parameter",
        "invalid_gravity",
        "invalid_launch",
        "invalid_friction",
        "invalid_restitution",
    }:
        status = "needs_review"
    elif scene["meta"]["provenance"] == "unsupported":
        status = "unsupported"
    elif issues:
        status = "needs_review"
    headline = {"tentative_interpretation", "forced_interpretation", "pendulum_candidate_assumed"}
    tentative = any(w["code"] in headline for w in scene["warnings"])
    return dict(
        status=status,
        structurally_valid=True,
        physics_supported=scene["archetype"] != "unsupported" and not errors,
        tentative=tentative,
        assumptions=[
            dict(code=w["code"], ref=w.get("ref"), message=MESSAGES[w["code"]][0])
            for w in scene["warnings"]
            if w["code"] in TENTATIVE_CODES and w["code"] != "tentative_interpretation"
        ],
        interpretation=interpretation,
        issues=issues,
    )
