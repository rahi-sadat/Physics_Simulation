# SPDX-License-Identifier: AGPL-3.0-only
"""Conservative page-only checks before starting an automatic simulation."""

import cv2
import numpy as np


def pictorial_region(crop):
    """Distinguish broad areas of dark print from thin schematic strokes."""
    gray = cv2.cvtColor(
        cv2.resize(crop, (220, 160), interpolation=cv2.INTER_AREA), cv2.COLOR_BGR2GRAY
    )
    ink = np.uint8(gray < np.percentile(gray, 90) * 0.68)
    if ink.mean() < 0.26:
        return False
    solid = cv2.morphologyEx(ink, cv2.MORPH_OPEN, np.ones((5, 5), np.uint8))
    return solid.mean() > 0.19


def reconstruction_issue(domain, result):
    if domain == "circuit":
        net = result.get("netlist", {})
        parts = [c for c in net.get("components", []) if not c.get("disabled")]
        if (
            result.get("provenance") == "demo_fallback"
            or net.get("meta", {}).get("provenance") == "demo_fallback"
        ):
            return "A circuit could not be reconstructed from the printed symbols."
        # A passive network or an open switch is still a real circuit.
        # A missing numeric value says nothing about the wiring.
        nodes = [t.get("node") for c in parts for t in c.get("terminals", []) if t.get("node")]
        if not parts or (
            len(set(nodes)) == len(nodes) and not net.get("wire_graph", {}).get("segments")
        ):
            return "Check the printed symbols and wire connections."
    elif domain == "optics":
        if result.get("scene", {}).get("review_reason"):
            return result["scene"]["review_reason"]
        elements = result.get("scene", {}).get("elements", [])
        if not any(
            e.get("object_arrow")
            or e.get("image_arrow")
            or e.get("vertices")
            or e.get("kind") in {"interface", "slab"}
            or e.get("focal_markers")
            or e.get("provenance", {}).get("axis") in {"hough", "paired arrow bases"}
            for e in elements
        ):
            return "Check the optical element and its axis or rays."
    elif domain == "mechanics":
        diagnostics = result.get("diagnostics", {})
        if (
            result.get("provenance") == "unsupported"
            or result.get("readiness", {}).get("physics_supported") is False
        ):
            return "Check the moving parts and their connections."
        if diagnostics.get("completion"):
            # The mechanics reader also marks real configurations as completed
            # when it fills in values or repairs contact with a measured slope.
            kinds = [d["type"] for d in diagnostics.get("detections", [])]
            bodies = sum(k in {"block", "ball", "bob", "cart"} for k in kinds)
            structures = {
                "incline_block": {"incline"},
                "pendulum": {"rod", "rope", "pivot"},
                "spring_mass": {"spring"},
                "atwood": {"pulley"},
                "table_pulley": {"pulley"},
                "incline_pulley": {"pulley", "incline"},
                "projectile": {"trajectory_arc", "arrow_velocity"},
            }
            archetype = result.get("scene", {}).get("archetype")
            observed = bodies and structures.get(archetype, set()).intersection(kinds)
            if not observed and not (archetype == "collision_1d" and bodies >= 2):
                return "The moving parts could not be established from this drawing."
    return None


def split_networks(crop, detections, domain="circuit"):
    """Find a clear gutter with an independently supported setup on each side."""
    if len(detections) < 4:
        return []
    gray = cv2.cvtColor(crop, cv2.COLOR_BGR2GRAY)
    scale = min(1.0, 650 / max(gray.shape))
    gray = cv2.resize(gray, None, fx=scale, fy=scale, interpolation=cv2.INTER_AREA)
    gray = cv2.GaussianBlur(gray, (3, 3), 0)
    ink = cv2.adaptiveThreshold(
        gray, 255, cv2.ADAPTIVE_THRESH_GAUSSIAN_C, cv2.THRESH_BINARY_INV, 35, 14
    )
    rects = np.array([d["bbox"] for d in detections]) * scale
    for axis in (0, 1):
        view = ink if axis == 0 else ink.T
        boxes = rects if axis == 0 else rects[:, [1, 0, 3, 2]]
        height, width = view.shape
        # Ignore a heading in the crop margin, but include the complete span of
        # the circuit components, where a wire joining the two systems would run.
        top = max(0, int(boxes[:, 1].min()) - 3)
        bottom = min(height, int(boxes[:, 3].max()) + 4)
        if bottom <= top:
            continue
        clear = np.count_nonzero(view[top:bottom], axis=0) <= max(1, (bottom - top) * 0.003)
        bounds = np.flatnonzero(np.diff(np.r_[False, clear, False])).reshape(-1, 2)
        for left, right in sorted(bounds, key=lambda pair: pair[0] - pair[1]):
            cut = int((left + right) // 2)
            if right - left < max(5, width * 0.012) or not 0.22 * width < cut < 0.78 * width:
                continue
            groups = [np.flatnonzero(boxes[:, 2] <= cut), np.flatnonzero(boxes[:, 0] >= cut)]
            if sum(map(len, groups)) != len(boxes) or min(map(len, groups)) < 2:
                continue
            # Each side needs a network spanning both dimensions. Parallel
            # branches of a shared circuit usually cross the proposed gutter.
            if domain == "circuit":
                if any(np.ptp(boxes[g, 1] + boxes[g, 3]) < 0.42 * height for g in groups):
                    continue
            elif domain == "optics":
                optical_bodies = []
                for group in groups:
                    elements = [
                        i for i in group if detections[i]["kind"].endswith(("lens", "mirror"))
                    ]
                    if len(elements) != 1 or not any(
                        detections[i]["kind"] == "object_arrow" for i in group
                    ):
                        break
                    optical_bodies.append(rects[elements[0]])
                if len(optical_bodies) != 2:
                    continue
                first, second = optical_bodies
                # Side-by-side lenses sharing one principal axis can form a
                # compound instrument. Require two distinct optical axes.
                if abs((first[1] + first[3]) - (second[1] + second[3])) < max(
                    first[3] - first[1], second[3] - second[1]
                ):
                    continue
            elif domain == "mechanics":
                kinds = [{detections[i]["kind"] for i in g} for g in groups]
                if not all(
                    k & {"block", "ball", "bob", "cart"} and k & {"incline", "spring", "pivot"}
                    for k in kinds
                ):
                    continue
                if any("pulley" in k for k in kinds):
                    continue  # shared ropes can couple separated bodies
            else:
                continue
            # A heading can cross the gutter above both diagrams. Ignore it
            # only when it is disconnected from the component-bearing ink.
            _, labels = cv2.connectedComponents(view)

            def network_ids(group):
                ids = set()
                for x, y, r, b in boxes[group].astype(int):
                    ids.update(np.unique(labels[max(0, y - 2) : b + 3, max(0, x - 2) : r + 3]))
                return ids - {0}

            if network_ids(groups[0]) & network_ids(groups[1]):
                continue
            cut = round(cut / scale)
            h, w = crop.shape[:2]
            regions = (
                [(0, 0, cut, h), (cut, 0, w, h)] if axis == 0 else [(0, 0, w, cut), (0, cut, w, h)]
            )
            return list(zip(regions, groups))
    return []
