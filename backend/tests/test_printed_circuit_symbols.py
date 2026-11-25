import cv2
import numpy as np
import pytest

from backend.domains.circuit.printed_symbols import meter_letter, outlined_symbols, plate_evidence
from backend.core.preprocess import figure_regions
from backend.page.figures import route
from backend.domains.circuit.detect import resolve_boxes


def paper():
    return np.full((200, 380, 3), 255, np.uint8)


@pytest.mark.parametrize(
    "lengths,kind",
    [([42, 42], "capacitor"), ([44, 24], "voltage_source"), ([22, 42, 22, 42], "voltage_source")],
)
@pytest.mark.parametrize("vertical", [True, False])
def test_plate_shape_and_outer_polarity(lengths, kind, vertical):
    im = paper()
    for i, length in enumerate(lengths):
        x = 100 + 11 * i
        cv2.line(im, (x, 80 - length // 2), (x, 80 + length // 2), (0, 0, 0), 2)
    box = (98, 57, x + 2, 103)
    if vertical:
        im = cv2.transpose(im)
        box = (box[1], box[0], box[3], box[2])
    polarity = None if kind == "capacitor" else lengths[0] > lengths[-1]
    assert plate_evidence(im, box) == (kind, vertical, polarity)


@pytest.mark.parametrize("letter,kind", [("A", "ammeter"), ("V", "voltmeter"), ("O", None)])
def test_face_requires_centered_glyph_and_two_external_leads(letter, kind):
    im = paper()
    cv2.circle(im, (120, 100), 25, (0, 0, 0), 2)
    cv2.putText(im, letter, (112, 108), cv2.FONT_HERSHEY_COMPLEX, 0.78, (0, 0, 0), 1, cv2.LINE_AA)
    assert not outlined_symbols(im)
    cv2.line(im, (120, 22), (120, 75), (0, 0, 0), 2)
    cv2.line(im, (120, 125), (120, 180), (0, 0, 0), 2)
    [(shape, box, vertical)] = outlined_symbols(im)
    assert (shape, vertical) == ("meter_face", True)
    assert meter_letter(im, box) == kind


def test_wired_rectangles_route_as_circuit_despite_junction_ball_detections(monkeypatch):
    im = paper()
    for y in (65, 145):
        for x, r in ((65, 133), (201, 269)):
            cv2.rectangle(im, (x, y - 10), (r, y + 10), (0, 0, 0), 1)
        for a, b in ((30, 65), (133, 201), (269, 340)):
            cv2.line(im, (a, y), (b, y), (0, 0, 0), 1)
    for x in (30, 340):
        cv2.line(im, (x, 65), (x, 145), (0, 0, 0), 1)

    def detections(domain, crop):
        if domain == "mechanics":
            return [
                dict(kind="ball", confidence=0.9, bbox=[x - 3, y - 3, x + 3, y + 3])
                for x in (30, 340)
                for y in (65, 145)
            ]
        return []

    monkeypatch.setattr("backend.page.figures._detect", detections)
    monkeypatch.setattr("backend.page.figures._text_cues", lambda crop: ({"circuit": 1.2}, "ohm"))
    assert route(im)["domain"] == "circuit"


def test_page_split_preserves_even_a_single_thin_connection():
    from types import SimpleNamespace

    image = paper()
    parts = []
    for x in (55, 110, 240, 300):
        cv2.rectangle(image, (x, 80), (x + 22, 100), (0, 0, 0), 2)
        parts.append(SimpleNamespace(bbox=(x, 80, x + 22, 100)))
    cv2.line(image, (55, 90), (322, 90), (0, 0, 0), 1)
    assert figure_regions(image, parts) == [(0, 0, 380, 200)]


@pytest.mark.parametrize("proposals", [[], [("voltage_source", 0.86, [94, 74, 146, 126])]])
def test_wired_ammeter_survives_missing_or_conflicting_proposal(proposals):
    im = paper()
    cv2.circle(im, (120, 100), 25, (0, 0, 0), 2)
    cv2.putText(im, "A", (112, 108), cv2.FONT_HERSHEY_COMPLEX, 0.78, (0, 0, 0), 1, cv2.LINE_AA)
    cv2.line(im, (15, 100), (95, 100), (0, 0, 0), 2)
    cv2.line(im, (145, 100), (240, 100), (0, 0, 0), 2)
    kept, _, axes = resolve_boxes(im, proposals)
    assert [entry[0] for entry in kept] == ["ammeter"]
    assert axes[tuple(kept[0][2])] is False


def test_single_confident_source_proposal_on_equal_plates():
    im = paper()
    for x in (100, 116):
        cv2.line(im, (x, 58), (x, 102), (0, 0, 0), 2)
    box = [98, 57, 118, 103]
    kept, _, _ = resolve_boxes(im, [("voltage_source", 0.91, box)])
    assert [entry[0] for entry in kept] == ["capacitor"]


def test_solid_loop_arrow_cannot_supply_a_low_confidence_resistor():
    im = paper()
    box = [98, 74, 132, 106]
    cv2.fillConvexPoly(im, np.array([[100, 90], [130, 76], [130, 104]]), (0, 0, 0))
    assert not resolve_boxes(im, [("resistor", 0.35, box)])[0]


def test_equals_sign_in_a_cropped_equation_is_not_a_resistor():
    im = paper()
    cv2.rectangle(im, (25, 0), (55, 3), (0, 0, 0), -1)
    cv2.rectangle(im, (25, 10), (55, 14), (0, 0, 0), -1)
    assert not resolve_boxes(im, [("resistor", 0.8, [24, 0, 56, 16])])[0]


def test_label_overlapping_resistor_bend_preserves_supply_connection():
    from backend.domains.circuit.netlist import Component, Terminal
    from backend.domains.circuit.wires import trace

    image = paper()
    paths = [
        [(160, 65), (45, 65), (45, 152), (125, 152)],
        [(240, 65), (315, 65), (315, 152), (140, 152)],
        [
            (160, 65),
            (165, 76),
            (175, 54),
            (185, 76),
            (195, 54),
            (205, 76),
            (215, 54),
            (225, 76),
            (235, 54),
            (240, 65),
        ],
        [(125, 135), (125, 169)],
        [(140, 143), (140, 161)],
    ]
    for path in paths:
        cv2.polylines(image, [np.array(path)], False, (0, 0, 0), 2)
    cv2.putText(image, "R", (141, 92), cv2.FONT_HERSHEY_SIMPLEX, 0.55, (0, 0, 0), 1)
    parts = [
        Component(
            id=name,
            type=kind,
            bbox=box,
            terminals=[
                Terminal(id=name + suffix, xy=point, node="pending")
                for suffix, point in zip((".a", ".b"), ends)
            ],
        )
        for name, kind, box, ends in (
            ("R1", "resistor", (156, 51, 243, 79), [(156, 65), (243, 65)]),
            ("V1", "dc_source", (123, 134, 142, 169), [(123, 152), (142, 152)]),
        )
    ]
    trace(image, parts, texts=[{"text": "R2", "bbox": [127, 65, 177, 98], "outcome": "assigned"}])
    resistor, source = ([t.node for t in c.terminals] for c in parts)
    assert len(set(resistor)) == 2
    assert resistor == source
