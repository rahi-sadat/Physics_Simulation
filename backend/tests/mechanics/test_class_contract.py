# SPDX-License-Identifier: AGPL-3.0-only
"""The detector taxonomy, the archive importer and perception must agree on classes.

This test fails when a class is consumed by perception that no data source can
produce, or when the importer emits a class perception cannot consume.
"""

import ast
from pathlib import Path

import cv2
import numpy as np

from circuit_sim.backend.domains.mechanics import geometry
from circuit_sim.backend.domains.mechanics.detect import NAMES
from circuit_sim.backend.tools.mechanics import import_synthetic_archive as importer

ROOT = Path(__file__).resolve().parents[3]
# The owner's archive cannot draw these; the generator supplies them via --replay.
ARCHIVE_GAPS = {"spring", "cart", "wall", "ground_hatch"}


def string_literals(path):
    tree = ast.parse(Path(path).read_text(encoding="utf-8"))
    return {node.value for node in ast.walk(tree) if isinstance(node, ast.Constant)}


def test_perception_consumes_exactly_the_detector_taxonomy():
    consumed = string_literals(ROOT / "backend/domains/mechanics/perception.py") & set(NAMES)
    assert consumed == set(NAMES), set(NAMES) - consumed


def test_importer_emits_only_taxonomy_classes_and_documents_its_gaps():
    emitted = set(importer.DIRECT.values()) | {"ceiling", "floor", "incline", "arrow_velocity"}
    emitted |= {"arrow_force"}
    assert emitted <= set(NAMES)
    assert set(NAMES) - emitted == ARCHIVE_GAPS
    # Dropped archive classes are explicit, never silently mapped.
    assert string_literals(ROOT / "backend/tools/mechanics/import_synthetic_archive.py") >= {
        "pulley_bracket",
        "motion_arrow",
    }


def test_wedge_slope_edge_box_matches_what_perception_measures():
    image = np.full((400, 600, 3), 255, np.uint8)
    apex, corner, right = (420, 100), (100, 300), (420, 300)
    cv2.fillPoly(image, [np.array([apex, corner, right])], (235, 235, 235))
    cv2.polylines(image, [np.array([apex, corner, right])], True, (30, 30, 30), 2)
    scene = dict(
        width=600,
        height=400,
        observed_geometry=dict(
            points=[
                dict(name="wedge_apex", x=apex[0], y=apex[1]),
                dict(name="wedge_incline_corner", x=corner[0], y=corner[1]),
            ],
            objects=[dict(class_name="wedge", bbox=[100, 100, 420, 300])],
            polylines=[],
        ),
    )
    ((name, box),) = importer.canonical_boxes(scene)[0]
    assert name == "incline"
    fit = geometry.fit_line(image, box, orientation="incline")
    expected = np.degrees(np.arctan2(corner[1] - apex[1], apex[0] - corner[0]))
    assert abs(fit["angle_deg"] - expected) < 1.5
    assert fit["length_px"] > 0.9 * np.hypot(apex[0] - corner[0], apex[1] - corner[1])
