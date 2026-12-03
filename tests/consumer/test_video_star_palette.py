# SPDX-License-Identifier: MIT
"""Tests for the discrete star-generator color resistor model."""

from galemu.video import build_star_palette


def test_star_palette_contains_the_mame_derived_four_channel_levels() -> None:
    palette = build_star_palette()

    assert len(palette) == 64
    assert palette[0x00] == (0, 0, 0)
    assert palette[0x30] == (255, 0, 0)
    assert palette[0x0C] == (0, 255, 0)
    assert palette[0x03] == (0, 0, 255)
    assert palette[0x20] == (194, 0, 0)
    assert palette[0x10] == (214, 0, 0)
