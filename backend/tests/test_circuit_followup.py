import cv2
import numpy as np
import pytest
from PIL import Image, ImageDraw, ImageFont

from backend.domains.circuit.netlist import Component, Netlist, Node, Terminal, Value
from backend.domains.circuit.printed_symbols import printed_keys, plug_key, standalone_letter
from backend.domains.circuit.resolve import resolve
from backend.domains.circuit.solver.mna import solve
from backend.domains.circuit.wires import prepare_trace
from backend.page.figures import _include_adjacent_values, _drawing_ink


@pytest.mark.parametrize(
    "label,state",
    [("()", False), ("(·)", True), ("(.)", True), ("(k)", False), ("(K)", False), ("(A)", None)],
)
def test_key_requires_arcs_and_two_external_leads(label, state):
    image = Image.new("RGB", (240, 110), "white")
    draw = ImageDraw.Draw(image)
    try:
        font = ImageFont.truetype("DejaVuSerif.ttf", 26)
    except OSError:
        font = ImageFont.truetype("times.ttf", 26)
    draw.text((103, 50), label, font=font, fill="black", anchor="lm")
    x, y, r, b = draw.textbbox((103, 50), label, font=font, anchor="lm")
    mid = (y + b) // 2
    assert not list(printed_keys(np.array(image)))
    draw.line((28, mid, x - 1, mid), fill="black", width=2)
    draw.line((r + 1, mid, 208, mid), fill="black", width=2)
    image = np.array(image)
    for oriented in (image, cv2.rotate(image, cv2.ROTATE_90_CLOCKWISE)):
        keys = list(printed_keys(oriented))
        assert len(keys) == int(state is not None)
        if keys:
            assert plug_key(oriented, keys[0][0]) is state


@pytest.mark.parametrize("angle", [0, 45, 90, 135])
def test_current_arrow_and_dot_trace_as_a_single_wire(angle):
    image = np.full((140, 140, 3), 255, np.uint8)
    cv2.line(image, (12, 70), (128, 70), (0, 0, 0), 2)
    cv2.circle(image, (98, 70), 6, (0, 0, 0), -1)
    cv2.polylines(image, [np.int32([[56, 63], [68, 70], [56, 77]])], False, (0, 0, 0), 2)
    image = cv2.warpAffine(
        image, cv2.getRotationMatrix2D((70, 70), angle, 1), (140, 140), borderValue=(255,) * 3
    )
    trace = prepare_trace(image, [], repair=False)
    assert len(trace["groups"]) == 1
    assert sorted(len(row) for row in trace["adj"].values() if len(row) != 2) == [1, 1]


def test_node_letter_beside_wire_at_crop_edge():
    image = np.full((90, 120, 3), 255, np.uint8)
    cv2.putText(image, "A", (2, 50), cv2.FONT_HERSHEY_COMPLEX, 0.60, (0, 0, 0), 1, cv2.LINE_AA)
    cv2.line(image, (19, 47), (101, 47), (0, 0, 0), 2)
    assert standalone_letter(image, (1, 35, 15, 52))


def test_network_touching_one_edge_keeps_its_figure():
    image = np.full((200, 320, 3), 255, np.uint8)
    cv2.rectangle(image, (12, 16), (298, 200), (0, 0, 0), 2)
    cv2.line(image, (12, 96), (298, 96), (0, 0, 0), 2)
    assert _drawing_ink(image, (0, 0, 320, 200), [])


def test_passive_ring_choice_and_balanced_bridge():
    net = Netlist(
        nodes=[Node(id=n) for n in "abcd"],
        components=[
            Component(
                id=f"R{i}",
                type="resistor",
                value=Value(number=10, unit="ohm", status="given"),
                terminals=[Terminal(id=f"{i}{n}", node=n, xy=(0, 0)) for n in edge],
            )
            for i, edge in enumerate(("ab", "bc", "ad", "dc", "bd"))
        ],
    )
    assert solve(resolve(net))["equivalent_resistance"] is None
    net.meta.resistance_terminals = ("a", "c")
    actual = solve(resolve(net))
    assert actual["equivalent_resistance"] == pytest.approx(10)
    assert all(x["current"] == 0 for x in actual["components"].values())
    net.meta.resistance_terminals = ("b", "d")
    assert solve(net)["equivalent_resistance"] == pytest.approx(5)
    net.components[0].value.status = "assumed"
    assert solve(net)["equivalent_resistance"] is None


def test_crop_owns_adjacent_value_above_and_excludes_neighboring_paragraph():
    crop = _include_adjacent_values(
        (80, 100, 280, 235), [(130, 86, 170, 103), (5, 80, 220, 99)], (500, 400)
    )
    assert crop == (80, 84, 280, 235)
