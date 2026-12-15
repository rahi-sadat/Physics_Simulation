# SPDX-License-Identifier: AGPL-3.0-only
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


def test_plus_sign_at_crop_edge_does_not_reverse_battery():
    im = paper()
    for x, top, bottom in ((109, 79, 109), (126, 85, 103), (97, 76, 90)):
        cv2.line(im, (x, top), (x, bottom), (0, 0, 0), 2)
    cv2.line(im, (93, 83), (101, 83), (0, 0, 0), 1)
    assert plate_evidence(im, (102, 72, 131, 111)) == ("voltage_source", False, True)


@pytest.mark.parametrize(
    "letter,kind", [("A", "ammeter"), ("V", "voltmeter"), ("G", "galvanometer"), ("O", None)]
)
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


def test_galvanometer_label_beside_lower_arc():
    from backend.domains.circuit.printed_symbols import meter_mark

    im = paper()
    cv2.circle(im, (120, 95), 24, (0, 0, 0), 2)
    cv2.putText(im, "G", (136, 127), cv2.FONT_HERSHEY_COMPLEX, 0.68, (0, 0, 0), 1, cv2.LINE_AA)
    assert meter_mark(im, (96, 71, 144, 119)) == "galvanometer"


def test_missing_resistance_reads_expression_offset_from_body_midpoint():
    from types import SimpleNamespace
    from backend.domains.circuit.value_recovery import printed_word_windows

    im = paper()
    c = SimpleNamespace(id="R1", bbox=(100, 65, 166, 83), type="resistor", orientation_deg=0)
    cv2.putText(im, "R1 =", (101, 107), cv2.FONT_HERSHEY_SIMPLEX, 0.60, (0, 0, 0), 1)
    cv2.putText(im, "3R", (163, 107), cv2.FONT_HERSHEY_SIMPLEX, 0.60, (0, 0, 0), 1)
    line = {"text": "R = 392", "bbox": [99, 87, 198, 113]}
    words = printed_word_windows(im, c, [line], missing=True)
    assert any(left <= 165 and right >= 183 for left, _, right, _ in words)
    line["assigned_to"] = "R7"
    assert not printed_word_windows(im, c, [line], missing=True)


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


@pytest.mark.parametrize("angle", [0, 45, 90, 135])
def test_current_arrow_has_two_fins_and_an_unbroken_wire(angle):
    im = np.full((100, 100, 3), 255, np.uint8)
    cv2.line(im, (10, 50), (90, 50), (0, 0, 0), 2)
    cv2.polylines(im, [np.array([(42, 44), (53, 50), (42, 56)])], False, (0, 0, 0), 2)
    im = cv2.warpAffine(
        im, cv2.getRotationMatrix2D((50, 50), angle, 1), (100, 100), borderValue=(255, 255, 255)
    )
    boxes, _, _ = resolve_boxes(im, [("switch", 0.8, (39, 39, 60, 60))])
    assert [e[0] for e in boxes] == ["arrow"]


def test_compound_source_rating_and_bridge_arm_assignments():
    from backend.core.ocr_hybrid.normalize import parse
    from backend.domains.circuit.netlist import Component, Terminal
    from backend.domains.circuit.label_assignment import associate

    part = Component(
        id="V1",
        type="dc_source",
        bbox=(55, 50, 66, 70),
        terminals=[Terminal(id=str(x), xy=(x, 60), node=str(x)) for x in (55, 66)],
    )
    labels = [dict(text="6 V, 0.5 Ω", bbox=[35, 24, 82, 42], confidence=0.94, ocr_backend="hybrid")]
    associate([part], labels)
    assert part.value.number == 6
    assert part.internal_resistance == 0.5
    assert parse("Q = 125 Ω", "resistor")["label"] == "Q"


def test_opposite_side_ratings_keep_source_resistance_when_reassociated():
    from backend.domains.circuit.netlist import Component, Terminal
    from backend.domains.circuit.label_assignment import associate

    part = Component(
        id="V1",
        type="dc_source",
        bbox=(28, 80, 50, 95),
        orientation_deg=90,
        terminals=[Terminal(id=str(y), xy=(39, y), node=str(y)) for y in (80, 95)],
    )
    texts = [
        dict(text="12 V", bbox=(48, 76, 82, 97), confidence=0.96, ocr_backend="hybrid"),
        dict(text="6 Ω", bbox=(0, 76, 24, 97), confidence=0.96, ocr_backend="hybrid"),
    ]
    for _ in range(2):
        associate([part], texts)
        assert part.value.number == 12
        assert part.internal_resistance == 6
        assert texts[1]["role"] == "internal"


def test_a_fraction_bar_with_adjacent_digits_has_no_circuit_terminals():
    from backend.domains.circuit.printed_symbols import isolated_mark

    im = np.full((60, 80, 3), 255, np.uint8)
    for start, end in [((31, 12), (31, 20)), ((28, 24), (35, 24)), ((30, 28), (33, 34))]:
        cv2.line(im, start, end, (0, 0, 0), 1)
    assert isolated_mark(im, (27, 19, 36, 27))


def test_split_word_reading_can_correct_merged_current_and_resistance():
    from backend.domains.circuit.netlist import Component, Terminal
    from backend.domains.circuit.label_assignment import associate

    part = Component(
        id="R1",
        type="resistor",
        bbox=(120, 90, 145, 100),
        terminals=[Terminal(id=str(x), xy=(x, 95), node=str(x)) for x in (120, 145)],
    )
    texts = [dict(text="112Ω", bbox=(104, 102, 146, 121), confidence=0.98, ocr_backend="hybrid")]
    associate([part], texts)
    assert part.value.number == 112
    texts.append(
        dict(
            text="2Ω",
            bbox=(121, 104, 145, 119),
            confidence=0.95,
            ocr_backend="hybrid",
            component_id="R1",
            refines_assigned_value=True,
        )
    )
    associate([part], texts)
    assert part.value.number == 2
    assert texts[1]["assigned_to"] == part.id
