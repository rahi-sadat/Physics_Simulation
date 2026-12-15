# SPDX-License-Identifier: AGPL-3.0-only
"""Rival readings of one drawn object never become two physical objects."""

from circuit_sim.backend.domains.mechanics.competition import resolve
from circuit_sim.backend.domains.mechanics.detect import Detection


def test_round_object_at_rod_end_is_the_body_even_with_lower_confidence():
    kept, alternatives = resolve(
        [
            Detection("r", "rod", [370, 90, 475, 317], 0.89),
            Detection("b", "bob", [451, 291, 500, 341], 0.31),
            Detection("p", "pulley", [451, 291, 500, 341], 0.72),
        ]
    )
    assert sorted(d.type for d in kept) == ["bob", "rod"]
    assert alternatives[0]["type"] == "pulley"
    assert alternatives[0]["reason"] == "round_object_at_rod_end_is_a_body"


def test_without_a_rod_the_more_confident_reading_wins():
    kept, alternatives = resolve(
        [
            Detection("b", "bob", [451, 291, 500, 341], 0.31),
            Detection("p", "pulley", [451, 291, 500, 341], 0.72),
        ]
    )
    assert [d.type for d in kept] == ["pulley"]
    assert alternatives[0]["reason"] == "lower_confidence_reading"


def test_block_and_cart_on_one_shape_are_one_body_and_distinct_objects_stay():
    kept, _ = resolve(
        [
            Detection("a", "block", [100, 100, 160, 140], 0.7),
            Detection("c", "cart", [101, 101, 161, 141], 0.6),
            Detection("d", "block", [300, 100, 360, 140], 0.7),
            Detection("p", "pulley", [100, 100, 160, 140], 0.9),
        ]
    )
    assert sorted(d.id for d in kept) == ["a", "d", "p"]


def test_partial_box_inside_a_body_is_merged_into_that_body():
    kept, alternatives = resolve(
        [
            Detection("a", "block", [305, 245, 374, 308], 0.8),
            Detection("b", "block", [304, 265, 359, 311], 0.6),
            Detection("c", "block", [429, 270, 480, 301], 0.5),
        ]
    )
    assert len(kept) == 2
    merged = next(d for d in kept if d.id == "a")
    assert merged.bbox == [304, 245, 374, 311]
    assert alternatives[0]["reason"] == "part_of_same_body"
