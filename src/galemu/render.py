# SPDX-License-Identifier: MIT
"""Pure native-raster composition used by the future pygame presentation shell."""

from __future__ import annotations

from collections.abc import Sequence
from typing import TypeAlias

from galemu.video import (
    RGB,
    TILE_HEIGHT,
    TILE_WIDTH,
    TILEMAP_COLUMNS,
    TILEMAP_VISIBLE_ROWS,
    BulletDescriptor,
    PixelRows,
    SpriteDescriptor,
    StarDescriptor,
)

NATIVE_WIDTH = TILEMAP_COLUMNS * TILE_WIDTH
NATIVE_HEIGHT = TILEMAP_VISIBLE_ROWS * TILE_HEIGHT
RGBRows: TypeAlias = tuple[tuple[RGB, ...], ...]
BLACK: RGB = (0, 0, 0)


def colorize_tilemap(palette_indices: PixelRows, palette: tuple[RGB, ...]) -> RGBRows:
    """Map a native 256x224 tilemap's palette indices to immutable RGB pixels."""

    if len(palette) != 32:
        raise ValueError(f"expected a 32-entry palette, got {len(palette)} entries")
    if (
        any(
            len(row) != NATIVE_WIDTH or any(not 0 <= index < len(palette) for index in row)
            for row in palette_indices
        )
        or len(palette_indices) != NATIVE_HEIGHT
    ):
        raise ValueError("palette indices must be a 256x224 frame within the supplied palette")
    return tuple(tuple(palette[index] for index in row) for row in palette_indices)


def compose_frame(
    tilemap: PixelRows,
    palette: tuple[RGB, ...],
    *,
    stars: tuple[StarDescriptor, ...] = (),
    star_palette: tuple[RGB, ...] = (),
    sprites: tuple[SpriteDescriptor, ...] = (),
    bullets: tuple[BulletDescriptor, ...] = (),
    flip_x: bool = False,
    flip_y: bool = False,
    validate: bool = True,
    base_frame: Sequence[Sequence[RGB]] | None = None,
    tile_transparency: Sequence[Sequence[bool]] | None = None,
) -> RGBRows:
    """Compose a native RGB frame in Galaxian's verified display-layer order.

    Tile palette pens whose low two bits are zero are transparent, preserving stars
    or black beneath them. Sprite slot zero has priority, so slots are rendered in
    descending order. The remaining per-scanline hardware limits are deliberately
    outside this frame-level approximation.
    """

    if validate:
        _validate_tilemap(tilemap, palette)
    if (base_frame is None) != (tile_transparency is None):
        raise ValueError("base frame and tile transparency must be supplied together")
    if base_frame is not None and (
        len(base_frame) != NATIVE_HEIGHT
        or any(len(row) != NATIVE_WIDTH for row in base_frame)
        or len(tile_transparency) != NATIVE_HEIGHT
        or any(len(row) != NATIVE_WIDTH for row in tile_transparency)
    ):
        raise ValueError("cached tile layers must match the native frame dimensions")
    if stars and len(star_palette) != 64:
        raise ValueError("stars require a 64-entry star palette")

    frame = (
        [list(row) for row in base_frame]
        if base_frame is not None
        else [[BLACK] * NATIVE_WIDTH for _ in range(NATIVE_HEIGHT)]
    )
    for star in stars:
        if not 0 <= star.color < len(star_palette):
            raise ValueError("star colors must be valid star-palette indices")
        if tile_transparency is None or _tile_pixel_is_transparent(
            tile_transparency, star.x, star.y
        ):
            _put_pixel(frame, star.x, star.y, star_palette[star.color], flip_x, flip_y)
    if base_frame is None:
        for y, row in enumerate(tilemap):
            for x, index in enumerate(row):
                if index & 0x03:
                    _put_pixel(frame, x, y, palette[index], flip_x, flip_y)
    for sprite in sorted(sprites, key=lambda item: item.slot, reverse=True):
        _draw_sprite(frame, sprite, palette, flip_x, flip_y)
    for bullet in bullets:
        for pixel_y, row in enumerate(bullet.pixels):
            for pixel_x, pixel in enumerate(row):
                if pixel:
                    _put_pixel(
                        frame,
                        bullet.x + pixel_x,
                        bullet.y + pixel_y,
                        bullet.color,
                        flip_x,
                        flip_y,
                    )
    return tuple(tuple(row) for row in frame)


def _validate_tilemap(tilemap: PixelRows, palette: tuple[RGB, ...]) -> None:
    if len(palette) != 32:
        raise ValueError(f"expected a 32-entry palette, got {len(palette)} entries")
    if len(tilemap) != NATIVE_HEIGHT or any(
        len(row) != NATIVE_WIDTH or any(not 0 <= index < len(palette) for index in row)
        for row in tilemap
    ):
        raise ValueError("tilemap must be a 256x224 frame within the supplied palette")


def _draw_sprite(
    frame: list[list[RGB]],
    sprite: SpriteDescriptor,
    palette: tuple[RGB, ...],
    screen_flip_x: bool,
    screen_flip_y: bool,
) -> None:
    for pixel_y, row in enumerate(sprite.pixels):
        for pixel_x, _pixel in enumerate(row):
            source_screen_x = sprite.x + pixel_x
            if not _sprite_pixel_is_visible(source_screen_x, screen_flip_x):
                continue
            source_x = len(row) - 1 - pixel_x if sprite.flip_x else pixel_x
            source_y = len(sprite.pixels) - 1 - pixel_y if sprite.flip_y else pixel_y
            source_pixel = sprite.pixels[source_y][source_x]
            if source_pixel:
                _put_pixel(
                    frame,
                    source_screen_x,
                    sprite.y + pixel_y,
                    palette[sprite.color_group * 4 + source_pixel],
                    screen_flip_x,
                    screen_flip_y,
                )


def _sprite_pixel_is_visible(x: int, screen_flip_x: bool) -> bool:
    """Apply Galaxian's 17-pixel sprite line-buffer exclusion at one edge."""

    return x <= 238 if screen_flip_x else x >= 17


def _tile_pixel_is_transparent(transparency: Sequence[Sequence[bool]], x: int, y: int) -> bool:
    return 0 <= x < NATIVE_WIDTH and 0 <= y < NATIVE_HEIGHT and transparency[y][x]


def _put_pixel(
    frame: list[list[RGB]],
    x: int,
    y: int,
    color: RGB,
    flip_x: bool,
    flip_y: bool,
) -> None:
    if 0 <= x < NATIVE_WIDTH and 0 <= y < NATIVE_HEIGHT:
        target_x = NATIVE_WIDTH - 1 - x if flip_x else x
        target_y = NATIVE_HEIGHT - 1 - y if flip_y else y
        frame[target_y][target_x] = color
