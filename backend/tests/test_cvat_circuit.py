# SPDX-License-Identifier: AGPL-3.0-only
import math
from pathlib import Path

import pytest

from tools.prepare_circuit_cvat import axis_aligned_box, choose_validation


def test_rotated_rectangle_is_enclosed_before_yolo_normalization():
    box = {"xtl": "30", "ytl": "40", "xbr": "70", "ybr": "60", "rotation": "45"}
    cx, cy, width, height = axis_aligned_box(box, 100, 100)
    assert (cx, cy) == (0.5, 0.5)
    assert width == pytest.approx(60 / math.sqrt(2) / 100)
    assert height == pytest.approx(width)


def test_rotated_rectangle_is_clipped_at_image_edges():
    result = axis_aligned_box(
        {"xtl": "0", "ytl": "0", "xbr": "30", "ybr": "10", "rotation": "90"}, 100, 100
    )
    cx, cy, width, height = result
    assert 0 <= cx - width / 2 < cx + width / 2 <= 1
    assert 0 <= cy - height / 2 < cy + height / 2 <= 1


@pytest.mark.parametrize("value", ["nan", "inf", "-1", "100"])
def test_invalid_annotation_geometry_is_rejected(value):
    with pytest.raises(ValueError):
        axis_aligned_box({"xtl": value, "ytl": "10", "xbr": "30", "ybr": "20"}, 100, 100)


def test_split_keeps_source_groups_together_and_single_image_class_in_training():
    rows = [dict(group=str(i // 2), boxes=[(0, [])]) for i in range(20)]
    rows[0]["boxes"].append((1, []))
    val = choose_validation(rows, seed=42)
    assert val == choose_validation(rows, seed=42)
    assert "0" not in val
    assert 0 < sum(row["group"] in val for row in rows) < len(rows)
    assert all(sum(row["group"] == group for row in rows) == 2 for group in val)


def test_prepare_preserves_distinct_labels_for_images_sharing_a_stem(tmp_path):
    from PIL import Image, ImageDraw
    from tools.prepare_circuit_cvat import NAMES, prepare

    images = tmp_path / "source"
    images.mkdir()
    nodes = []
    for i, name in enumerate(["same.jpg", "same.png", "other.png", "fourth.png"]):
        image = Image.new("RGB", (100, 100), "white")
        x, y = 10 + 15 * i, 10 + 10 * i
        ImageDraw.Draw(image).rectangle((x, y, x + 10, y + 20), fill="black")
        image.save(images / name)
        nodes.append(
            f'<image id="{i}" name="{name}" width="100" height="100">'
            f'<box label="resistor" xtl="{x}" ytl="{y}" xbr="{x + 10}" ybr="{y + 20}"/></image>'
        )
    annotation = tmp_path / "annotations.xml"
    labels = "".join(f"<label><name>{name}</name></label>" for name in NAMES)
    annotation.write_text(
        "<annotations><meta><task><id>123</id><name>fixture</name>"
        f"<size>4</size><labels>{labels}</labels></task></meta>"
        + "".join(nodes)
        + "</annotations>",
        encoding="utf-8",
    )
    out = tmp_path / "prepared"
    manifest = prepare(annotation, images, out, reviewed=True)
    assert len(list((out / "labels").rglob("*.txt"))) == 4
    for row in manifest["records"]:
        label = out / "labels" / row["split"] / (Path(row["name"]).stem + ".txt")
        actual = list(map(float, label.read_text().split()))
        expected = [0, (15 + row["frame"] * 15) / 100, (20 + row["frame"] * 10) / 100, 0.1, 0.2]
        assert actual == pytest.approx(expected)
