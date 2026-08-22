"""Pure Galaxian video-hardware transforms with no pygame dependency."""

from __future__ import annotations

type RGB = tuple[int, int, int]
type PixelRows = tuple[tuple[int, ...], ...]

PALETTE_PROM_SIZE = 32
GFX_ROM_SIZE = 0x1000
GFX_PLANE_SIZE = GFX_ROM_SIZE // 2
TILE_COUNT = GFX_PLANE_SIZE // 8
SPRITE_COUNT = GFX_PLANE_SIZE // 32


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


def _validate_gfx_rom(gfx_rom: bytes) -> None:
    if len(gfx_rom) != GFX_ROM_SIZE:
        raise ValueError(f"expected a {GFX_ROM_SIZE}-byte graphics ROM, got {len(gfx_rom)} bytes")


def _decode_image(gfx_rom: bytes, offset: int, width: int, height: int) -> PixelRows:
    return tuple(
        tuple(_decode_pixel(gfx_rom, offset, x, y, width) for x in range(width))
        for y in range(height)
    )


def _decode_pixel(gfx_rom: bytes, offset: int, x: int, y: int, width: int) -> int:
    byte_offset = offset + (y & 7) + ((y >> 3) * 16) + ((x >> 3) * 8)
    shift = 7 - (x & 7)
    plane_0 = (gfx_rom[byte_offset] >> shift) & 1
    plane_1 = (gfx_rom[GFX_PLANE_SIZE + byte_offset] >> shift) & 1
    return plane_0 | (plane_1 << 1)
