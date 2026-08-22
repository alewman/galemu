"""Pure Galaxian video-hardware transforms with no pygame dependency."""

from __future__ import annotations

type RGB = tuple[int, int, int]

PALETTE_PROM_SIZE = 32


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
