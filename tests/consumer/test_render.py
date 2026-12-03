# SPDX-License-Identifier: MIT
"""Pure M5 native-raster composition tests without pygame or ROM files."""

from dataclasses import replace

import pytest

from galemu.render import BLACK, NATIVE_HEIGHT, NATIVE_WIDTH, colorize_tilemap, compose_frame
from galemu.video import BulletDescriptor, SpriteDescriptor, StarDescriptor, build_star_palette


def make_indices(value: int = 0) -> tuple[tuple[int, ...], ...]:
    return tuple((value,) * NATIVE_WIDTH for _ in range(NATIVE_HEIGHT))


def test_colorize_tilemap_maps_each_native_palette_index_to_rgb() -> None:
    palette = tuple((index, index + 1, index + 2) for index in range(32))
    rows = list(make_indices())
    rows[0] = (0, 31) + (0,) * (NATIVE_WIDTH - 2)

    frame = colorize_tilemap(tuple(rows), palette)

    assert (len(frame), len(frame[0])) == (NATIVE_HEIGHT, NATIVE_WIDTH)
    assert frame[0][:2] == ((0, 1, 2), (31, 32, 33))


def test_compose_frame_uses_transparent_tiles_and_verified_layer_priority() -> None:
    palette = tuple((index, 0, 0) for index in range(32))
    star_palette = build_star_palette()
    tilemap = make_indices()
    sprite = SpriteDescriptor(7, 0, 20, 2, 1, False, False, _pixels_at(0, 0, 2))
    priority_sprite = replace(sprite, slot=0, pixels=_pixels_at(0, 0, 3))
    bullet = BulletDescriptor(0, "shell", 30, 2, (4, 5, 6))

    frame = compose_frame(
        tilemap,
        palette,
        stars=(StarDescriptor(1, 1, 0x3F),),
        star_palette=star_palette,
        sprites=(priority_sprite, sprite),
        bullets=(bullet,),
    )

    assert frame[1][1] == star_palette[0x3F]
    assert frame[2][20] == palette[7]
    assert frame[2][30:34] == ((4, 5, 6),) * 4
    assert frame[2][34] == BLACK


def test_compose_frame_applies_local_and_board_flips() -> None:
    palette = tuple((index, 0, 0) for index in range(32))
    sprite = SpriteDescriptor(0, 0, 20, 4, 2, True, True, _pixels_at(15, 15, 1))

    frame = compose_frame(make_indices(), palette, sprites=(sprite,), flip_x=True, flip_y=True)

    assert frame[NATIVE_HEIGHT - 1 - 4][NATIVE_WIDTH - 1 - 20] == palette[9]


def test_compose_frame_hard_clips_sprite_pixels_at_the_native_left_edge() -> None:
    palette = tuple((index, 0, 0) for index in range(32))
    sprite = SpriteDescriptor(0, 0, 16, 3, 1, False, False, _pixels_at(0, 0, 1))

    frame = compose_frame(make_indices(), palette, sprites=(sprite,))

    assert frame[3][16] == BLACK


def test_compose_frame_hard_clips_sprite_pixels_at_the_flipped_right_edge() -> None:
    palette = tuple((index, 0, 0) for index in range(32))
    sprite = SpriteDescriptor(0, 0, 239, 3, 1, False, False, _pixels_at(0, 0, 1))

    frame = compose_frame(make_indices(), palette, sprites=(sprite,), flip_x=True)

    assert frame[3][NATIVE_WIDTH - 1 - 239] == BLACK


def test_compose_frame_requires_a_star_palette_when_stars_are_present() -> None:
    with pytest.raises(ValueError, match="64-entry star palette"):
        compose_frame(make_indices(), ((0, 0, 0),) * 32, stars=(StarDescriptor(0, 0, 1),))


def test_compose_frame_cached_tile_layer_preserves_star_occlusion() -> None:
    palette = tuple((index, 0, 0) for index in range(32))
    tilemap = tuple(
        tuple(1 if (x, y) == (1, 1) else 0 for x in range(NATIVE_WIDTH))
        for y in range(NATIVE_HEIGHT)
    )
    base_frame = tuple(
        tuple(palette[index] if index & 0x03 else BLACK for index in row) for row in tilemap
    )
    transparency = tuple(tuple(not (index & 0x03) for index in row) for row in tilemap)
    stars = (StarDescriptor(0, 0, 1), StarDescriptor(1, 1, 1))
    star_palette = build_star_palette()

    cached = compose_frame(
        tilemap,
        palette,
        stars=stars,
        star_palette=star_palette,
        base_frame=base_frame,
        tile_transparency=transparency,
    )
    uncached = compose_frame(tilemap, palette, stars=stars, star_palette=star_palette)

    assert cached == uncached


@pytest.mark.parametrize(
    ("indices", "palette", "message"),
    [
        (make_indices(), ((0, 0, 0),) * 31, "expected a 32-entry palette"),
        (make_indices()[:-1], ((0, 0, 0),) * 32, "palette indices must be"),
        (make_indices(32), ((0, 0, 0),) * 32, "palette indices must be"),
    ],
)
def test_colorize_tilemap_rejects_invalid_frame_or_palette(
    indices: tuple[tuple[int, ...], ...],
    palette: tuple[tuple[int, int, int], ...],
    message: str,
) -> None:
    with pytest.raises(ValueError, match=message):
        colorize_tilemap(indices, palette)


def _pixels_at(x: int, y: int, value: int) -> tuple[tuple[int, ...], ...]:
    rows = [[0] * 16 for _ in range(16)]
    rows[y][x] = value
    return tuple(tuple(row) for row in rows)
