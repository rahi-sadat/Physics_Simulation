import cv2
import pytest
import numpy as np
from circuit_sim.backend.pipeline.netlist import Component, Terminal
from circuit_sim.backend.pipeline.wires import trace


def symbol(id_, a, b):
    return Component(
        id=id_,
        type="resistor",
        bbox=(
            min(a[0], b[0]) - 1,
            min(a[1], b[1]) - 1,
            max(a[0], b[0]) + 1,
            max(a[1], b[1]) + 1,
        ),
        terminals=[
            Terminal(id=id_ + ".a", xy=a, node="x"),
            Terminal(id=id_ + ".b", xy=b, node="x"),
        ],
    )


def cross(dot=False):
    image = np.full((200, 200, 3), 255, np.uint8)
    cv2.line(image, (30, 100), (170, 100), (0, 0, 0), 2)
    cv2.line(image, (100, 30), (100, 170), (0, 0, 0), 2)
    if dot:
        cv2.circle(image, (100, 100), 6, (0, 0, 0), -1)
    cs = [
        symbol("L", (10, 100), (30, 100)),
        symbol("R", (170, 100), (190, 100)),
        symbol("T", (100, 10), (100, 30)),
        symbol("B", (100, 170), (100, 190)),
    ]
    return image, cs


def test_undotted_x_separates_channels():
    image, cs = cross()
    nodes, graph, warnings = trace(image, cs)
    assert cs[0].terminals[1].node == cs[1].terminals[0].node
    assert cs[2].terminals[1].node == cs[3].terminals[0].node
    assert cs[0].terminals[1].node != cs[2].terminals[1].node
    assert all(s.polyline for s in graph.segments)


def test_dotted_crossing_connects():
    image, cs = cross(True)
    trace(image, cs)
    assert (
        len(
            {
                cs[0].terminals[1].node,
                cs[1].terminals[0].node,
                cs[2].terminals[1].node,
                cs[3].terminals[0].node,
            }
        )
        == 1
    )


def test_t_junction_connects():
    image, cs = cross()
    image[102:, :, :] = 255
    cs = cs[:3]
    trace(image, cs)
    assert len({cs[0].terminals[1].node, cs[1].terminals[0].node, cs[2].terminals[1].node}) == 1


@pytest.mark.parametrize("angled", [False, True])
def test_three_branch_bank_keeps_both_rails(angled):
    im = np.full((180, 300, 3), 255, np.uint8)
    parts = []

    def wire(points):
        cv2.polylines(im, [np.array(points)], False, (0, 0, 0), 2)

    for y in (45, 90, 135):
        inset = 32 if angled and y != 90 else 0
        wire([(55, 90), (55 + inset, y), (122, y)])
        wire([(177, y), (245 - inset, y), (245, 90)])
        parts.append(symbol(str(y), (122, y), (177, y)))
    wire([(20, 90), (55, 90)])
    wire([(245, 90), (278, 90)])
    trace(im, parts)
    assert len({p.terminals[0].node for p in parts}) == 1
    assert len({p.terminals[1].node for p in parts}) == 1
    assert parts[0].terminals[0].node != parts[0].terminals[1].node


def test_dashed_mask_keeps_connected_terminal_ink_without_crossing_a_gap():
    from types import SimpleNamespace
    from backend.domains.circuit.annotations import preserve_terminal_leads

    ink = np.zeros((40, 90), dtype=np.uint8)
    ink[20, 40:60] = 255
    ink[20, 63:70] = 255
    mask = ink.copy()
    part = SimpleNamespace(terminals=[SimpleNamespace(xy=(17, 20)), SimpleNamespace(xy=(40, 20))])
    preserve_terminal_leads(ink, mask, [part], stroke=1)
    assert not mask[20, 40:60].any()
    assert mask[20, 63:70].all()
