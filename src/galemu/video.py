"""Pure Galaxian video-hardware transforms with no pygame dependency."""

from __future__ import annotations

type RGB = tuple[int, int, int]
type PixelRows = tuple[tuple[int, ...], ...]

PALETTE_PROM_SIZE = 32
GFX_ROM_SIZE = 0x1000
GFX_PLANE_SIZE = GFX_ROM_SIZE // 2
TILE_COUNT = GFX_PLANE_SIZE // 8
SPRITE_COUNT = GFX_PLANE_SIZE // 32
TILEMAP_COLUMNS = 32
TILEMAP_VISIBLE_ROWS = 28
TILEMAP_RAM_SIZE = 0x400
ATTRIBUTE_RAM_SIZE = 0x40
TILE_WIDTH = 8
TILE_HEIGHT = 8


def decode_palette_entry(value: int) -> RGB:
    """Decode one Galaxian color-PROM byte through its resistor-weighted DAC."""

    if not 0 <= value <= 0xFF:
        raise ValueError(f"palette PROM value must be a byte, got {value}")

    red = 0x21 * (value & 1) + 0x47 * ((value >> 1) & 1) + 0x97 * ((value >> 2) & 1)
    green = 0x21 * ((value >> 3) & 1) + 0x47 * ((value >> 4) & 1) + 0x97 * ((value >> 5) & 1)
    blue = 0x55 * ((value >> 6) & 1) + 0xAA * ((value >> 7) & 1)
    return red, green, blue


def decode_palette_prom(prom: bytes) -> tuple[RGB, ...]:
    """Decode the board's complete 32-byte color PROM in address order."""

    if len(prom) != PALETTE_PROM_SIZE:
        raise ValueError(f"expected a {PALETTE_PROM_SIZE}-byte palette PROM, got {len(prom)} bytes")
    return tuple(decode_palette_entry(value) for value in prom)


def decode_tiles(gfx_rom: bytes) -> tuple[PixelRows, ...]:
    """Decode all 256 8x8 2bpp tiles from the two-plane graphics region."""

    _validate_gfx_rom(gfx_rom)
    return tuple(_decode_image(gfx_rom, code * 8, 8, 8) for code in range(TILE_COUNT))


def decode_sprites(gfx_rom: bytes) -> tuple[PixelRows, ...]:
    """Decode all 64 16x16 2bpp sprites from the same graphics region."""

    _validate_gfx_rom(gfx_rom)
    return tuple(_decode_image(gfx_rom, code * 32, 16, 16) for code in range(SPRITE_COUNT))


def compose_tilemap(
    tile_ram: bytes,
    attribute_ram: bytes,
    tiles: tuple[PixelRows, ...],
) -> PixelRows:
    """Compose the visible 32x28 background into 32-entry palette indices.

    Tile color comes from the low three bits of each column's odd attribute-RAM
    byte. The paired even byte is the hardware horizontal-scroll value; plain
    Galaxian does not use it, so scroll remains an explicit later transform.
    """

    _validate_tilemap_inputs(tile_ram, attribute_ram, tiles)
    return tuple(
        tuple(
            _tilemap_palette_index(tile_ram, attribute_ram, tiles, x, y)
            for x in range(TILEMAP_COLUMNS * TILE_WIDTH)
        )
        for y in range(TILEMAP_VISIBLE_ROWS * TILE_HEIGHT)
    )


def _validate_gfx_rom(gfx_rom: bytes) -> None:
    if len(gfx_rom) != GFX_ROM_SIZE:
        raise ValueError(f"expected a {GFX_ROM_SIZE}-byte graphics ROM, got {len(gfx_rom)} bytes")


def _validate_tilemap_inputs(
    tile_ram: bytes,
    attribute_ram: bytes,
    tiles: tuple[PixelRows, ...],
) -> None:
    if len(tile_ram) != TILEMAP_RAM_SIZE:
        raise ValueError(f"expected a {TILEMAP_RAM_SIZE}-byte tile RAM, got {len(tile_ram)} bytes")
    if len(attribute_ram) != ATTRIBUTE_RAM_SIZE:
        raise ValueError(
            f"expected a {ATTRIBUTE_RAM_SIZE}-byte attribute RAM, got {len(attribute_ram)} bytes"
        )
    if len(tiles) != TILE_COUNT:
        raise ValueError(f"expected {TILE_COUNT} decoded tiles, got {len(tiles)}")
    if any(
        len(tile) != TILE_HEIGHT
        or any(len(row) != TILE_WIDTH or any(not 0 <= pixel <= 3 for pixel in row) for row in tile)
        for tile in tiles
    ):
        raise ValueError("decoded tiles must contain 256 8x8 rows of 2bpp pixel values")


def _decode_image(gfx_rom: bytes, offset: int, width: int, height: int) -> PixelRows:
    return tuple(
        tuple(_decode_pixel(gfx_rom, offset, x, y, width) for x in range(width))
        for y in range(height)
    )


def _tilemap_palette_index(
    tile_ram: bytes,
    attribute_ram: bytes,
    tiles: tuple[PixelRows, ...],
    x: int,
    y: int,
) -> int:
    column, pixel_x = divmod(x, TILE_WIDTH)
    row, pixel_y = divmod(y, TILE_HEIGHT)
    tile_code = tile_ram[row * TILEMAP_COLUMNS + column]
    color_group = attribute_ram[column * 2 + 1] & 0x07
    return color_group * 4 + tiles[tile_code][pixel_y][pixel_x]


def _decode_pixel(gfx_rom: bytes, offset: int, x: int, y: int, width: int) -> int:
    byte_offset = offset + (y & 7) + ((y >> 3) * 16) + ((x >> 3) * 8)
    shift = 7 - (x & 7)
    plane_0 = (gfx_rom[byte_offset] >> shift) & 1
    plane_1 = (gfx_rom[GFX_PLANE_SIZE + byte_offset] >> shift) & 1
    return plane_0 | (plane_1 << 1)
