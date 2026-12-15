# SPDX-License-Identifier: AGPL-3.0-only
"""Printed point and current names beside a wire never become part of the wire."""

import cv2
import pytest

from circuit_sim.backend.domains.circuit.netlist import Component, Terminal
from circuit_sim.backend.domains.circuit.wires import name_label, trace
from circuit_sim.backend.tests.test_wire_round3 import diagram


def labelled_diagram():
    """diagram() with a point name "A" above the top wire and a serif current name
    "I" beside the left wire, each with a stroke end pointing at the wire."""
    image, cs, marks = diagram()
    ink = (0, 0, 0)
    cv2.line(image, (62, 41), (70, 18), ink, 2)
    cv2.line(image, (70, 18), (78, 41), ink, 2)
    cv2.line(image, (65, 32), (75, 32), ink, 2)
    cv2.line(image, (24, 100), (24, 124), ink, 2)
    cv2.line(image, (24, 124), (31, 128), ink, 2)
    return image, cs, marks


@pytest.mark.parametrize("read", [False, True])
def test_letters_beside_a_wire_never_become_wire(read):
    """A label's stroke ending near a wire is not a broken wire to repair, whether
    OCR read the letters or missed them (HSC R1 || R2 photo, 2026-12-09)."""
    image, cs, marks = labelled_diagram()
    texts = (
        [
            {"text": "A", "bbox": [58, 14, 82, 43], "confidence": 0.9},
            {"text": "I", "bbox": [20, 96, 33, 130], "confidence": 0.9},
        ]
        if read
        else []
    )
    diagnostic = {}
    nodes, graph, _ = trace(image, cs, texts, marks, diagnostics=diagnostic)
    on_glyph = [
        s.polyline
        for s in graph.segments
        if any(
            (56 <= x <= 84 and 12 <= y <= 44) or (18 <= x <= 34 and 94 <= y <= 132)
            for x, y in s.polyline
        )
    ]
    assert on_glyph == []
    assert diagnostic["gaps_bridged"] == 0
    assert len(nodes) == 2


def test_point_and_current_names_leave_the_wire_mask():
    for text in ["A", "B", "P", "I1", "I_2", "I₂", "Ia"]:
        assert name_label(text), text
    for text in ["I", "l", "|", "w", "ww", "10", "", "ABC"]:
        assert not name_label(text), text
    r = Component(
        id="R1",
        type="resistor",
        bbox=(0, 0, 40, 20),
        terminals=[
            Terminal(id="a", xy=(0, 10), node="p"),
            Terminal(id="b", xy=(40, 10), node="p"),
        ],
    )
    assert not name_label("W", [10, 2, 30, 18], [r])  # a zigzag read as a letter
