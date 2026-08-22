"""Pure native-raster composition used by the future pygame presentation shell."""

from __future__ import annotations

from galemu.video import (
    RGB,
    TILE_HEIGHT,
    TILE_WIDTH,
    TILEMAP_COLUMNS,
    TILEMAP_VISIBLE_ROWS,
    PixelRows,
)

NATIVE_WIDTH = TILEMAP_COLUMNS * TILE_WIDTH
NATIVE_HEIGHT = TILEMAP_VISIBLE_ROWS * TILE_HEIGHT
type RGBRows = tuple[tuple[RGB, ...], ...]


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
