# SPDX-License-Identifier: MIT
"""Unit tests for pure Galaxian tilemap composition."""

import pytest

from galemu.video import (
    ATTRIBUTE_RAM_SIZE,
    TILE_COUNT,
    TILEMAP_RAM_SIZE,
    compose_tilemap,
)


def test_tilemap_uses_tile_codes_and_per_column_color_groups() -> None:
    tiles = _blank_tiles()
    tiles[3] = _tile_with_pixel(0, 0, 1)
    tiles[7] = _tile_with_pixel(7, 7, 3)
    tile_ram = bytearray(TILEMAP_RAM_SIZE)
    attributes = bytearray(ATTRIBUTE_RAM_SIZE)
    tile_ram[2 * 32] = 3
    tile_ram[29 * 32 + 31] = 7
    attributes[1] = 0xFD
    attributes[31 * 2 + 1] = 0x07

    palette_indices = compose_tilemap(bytes(tile_ram), bytes(attributes), tuple(tiles))

    assert len(palette_indices) == 224
    assert all(len(row) == 256 for row in palette_indices)
    assert palette_indices[0][0] == 21
    assert palette_indices[7][7] == 20
    assert palette_indices[223][255] == 31


def test_tilemap_applies_plain_galaxian_per_column_vertical_scroll() -> None:
    tiles = _blank_tiles()
    tiles[1] = _tile_with_pixel(0, 0, 2)
    tile_ram = bytearray(TILEMAP_RAM_SIZE)
    attributes = bytearray(ATTRIBUTE_RAM_SIZE)
    tile_ram[3 * 32] = 1
    attributes[0] = 8
    attributes[1] = 0x06

    palette_indices = compose_tilemap(bytes(tile_ram), bytes(attributes), tuple(tiles))

    assert palette_indices[0][0] == 26
    assert palette_indices[0][128] == 0


@pytest.mark.parametrize("size", [0, TILEMAP_RAM_SIZE - 1, TILEMAP_RAM_SIZE + 1])
def test_tilemap_requires_complete_tile_ram(size: int) -> None:
    with pytest.raises(ValueError, match="expected a 1024-byte tile RAM"):
        compose_tilemap(bytes(size), bytes(ATTRIBUTE_RAM_SIZE), tuple(_blank_tiles()))


@pytest.mark.parametrize("size", [0, ATTRIBUTE_RAM_SIZE - 1, ATTRIBUTE_RAM_SIZE + 1])
def test_tilemap_requires_complete_attribute_ram(size: int) -> None:
    with pytest.raises(ValueError, match="expected a 64-byte attribute RAM"):
        compose_tilemap(bytes(TILEMAP_RAM_SIZE), bytes(size), tuple(_blank_tiles()))


def test_tilemap_rejects_invalid_decoded_tiles() -> None:
    with pytest.raises(ValueError, match="expected 256 decoded tiles"):
        compose_tilemap(bytes(TILEMAP_RAM_SIZE), bytes(ATTRIBUTE_RAM_SIZE), ())


def _blank_tiles() -> list[tuple[tuple[int, ...], ...]]:
    tile = tuple((0,) * 8 for _ in range(8))
    return [tile] * TILE_COUNT


def _tile_with_pixel(x: int, y: int, pixel: int) -> tuple[tuple[int, ...], ...]:
    rows = [[0] * 8 for _ in range(8)]
    rows[y][x] = pixel
    return tuple(tuple(row) for row in rows)
