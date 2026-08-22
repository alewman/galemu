"""Pure Galaxian video-hardware transforms with no pygame dependency."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Literal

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
SPRITE_RAM_SIZE = 0x20
BULLET_RAM_SIZE = 0x20
SPRITE_SLOT_COUNT = SPRITE_RAM_SIZE // 4
BULLET_SLOT_COUNT = BULLET_RAM_SIZE // 4
MISSILE_SLOT = BULLET_SLOT_COUNT - 1
BULLET_YELLOW: RGB = (0xEF, 0xEF, 0x00)
BULLET_WHITE: RGB = (0xEF, 0xEF, 0xEF)
BULLET_PIXELS: PixelRows = ((1, 1, 1, 1),)
STARFIELD_GENERATOR_WIDTH = 512
STARFIELD_GENERATOR_HEIGHT = 256
STARFIELD_GENERATOR_STEPS = STARFIELD_GENERATOR_WIDTH * STARFIELD_GENERATOR_HEIGHT
STARFIELD_STAR_COUNT = 252
STAR_RGB_MAXIMUM = 224


@dataclass(frozen=True)
class SpriteDescriptor:
    """One uncomposited 16x16 sprite in native Galaxian raster coordinates."""

    slot: int
    code: int
    x: int
    y: int
    color_group: int
    flip_x: bool
    flip_y: bool
    pixels: PixelRows


@dataclass(frozen=True)
class BulletDescriptor:
    """One uncomposited native-raster bullet, including its fixed 4x1 shape."""

    slot: int
    kind: Literal["shell", "missile"]
    x: int
    y: int
    color: RGB
    pixels: PixelRows = BULLET_PIXELS


@dataclass(frozen=True)
class StarDescriptor:
    """One visible Galaxian star in the native 256x256 raster coordinate system."""

    x: int
    y: int
    color: int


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


def build_star_palette() -> tuple[RGB, ...]:
    """Build Galaxian's 64-color star-generator palette from its resistor network."""

    minimum = STAR_RGB_MAXIMUM * 130 // 150
    middle = STAR_RGB_MAXIMUM * 130 // 100
    maximum = STAR_RGB_MAXIMUM * 130 // 60
    levels = (
        0,
        minimum,
        minimum + (255 - minimum) * (middle - minimum) // (maximum - minimum),
        255,
    )
    return tuple(
        (
            levels[((color >> 4) & 1) << 1 | ((color >> 5) & 1)],
            levels[((color >> 2) & 1) << 1 | ((color >> 3) & 1)],
            levels[(color & 1) << 1 | ((color >> 1) & 1)],
        )
        for color in range(64)
    )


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


def decode_sprite_descriptors(
    sprite_ram: bytes,
    sprites: tuple[PixelRows, ...],
) -> tuple[SpriteDescriptor, ...]:
    """Decode all eight sprite-RAM entries without applying board screen flips."""

    if len(sprite_ram) != SPRITE_RAM_SIZE:
        raise ValueError(
            f"expected a {SPRITE_RAM_SIZE}-byte sprite RAM, got {len(sprite_ram)} bytes"
        )
    _validate_decoded_sprites(sprites)
    return tuple(
        SpriteDescriptor(
            slot=offset // 4,
            code=sprite_ram[offset + 1] & 0x3F,
            x=sprite_ram[offset + 3] + 1,
            y=240 - sprite_ram[offset],
            color_group=sprite_ram[offset + 2] & 0x07,
            flip_x=bool(sprite_ram[offset + 1] & 0x40),
            flip_y=bool(sprite_ram[offset + 1] & 0x80),
            pixels=sprites[sprite_ram[offset + 1] & 0x3F],
        )
        for offset in range(0, SPRITE_RAM_SIZE, 4)
    )


def decode_bullet_descriptors(bullet_ram: bytes) -> tuple[BulletDescriptor, ...]:
    """Decode Galaxian's shells and missile into native raster coordinates."""

    if len(bullet_ram) != BULLET_RAM_SIZE:
        raise ValueError(
            f"expected a {BULLET_RAM_SIZE}-byte bullet RAM, got {len(bullet_ram)} bytes"
        )
    return tuple(
        BulletDescriptor(
            slot=offset // 4,
            kind="missile" if offset // 4 == MISSILE_SLOT else "shell",
            x=251 - bullet_ram[offset + 3],
            y=255 - bullet_ram[offset + 1],
            color=BULLET_YELLOW if offset // 4 == MISSILE_SLOT else BULLET_WHITE,
        )
        for offset in range(0, BULLET_RAM_SIZE, 4)
    )


def build_starfield() -> tuple[StarDescriptor, ...]:
    """Build the hardware's deterministic 17-bit LFSR star source table."""

    generator = 0
    stars: list[StarDescriptor] = []
    for y in range(STARFIELD_GENERATOR_HEIGHT):
        for x in range(STARFIELD_GENERATOR_WIDTH):
            feedback = ((~generator >> 16) & 1) ^ ((generator >> 4) & 1)
            generator = (generator << 1) | feedback
            if ((~generator >> 16) & 1) and (generator & 0xFF) == 0xFF:
                color = (~generator >> 8) & 0x3F
                if color:
                    stars.append(StarDescriptor(x=x, y=y, color=color))
    if len(stars) != STARFIELD_STAR_COUNT:
        raise RuntimeError(f"expected {STARFIELD_STAR_COUNT} stars, built {len(stars)}")
    return tuple(stars)


def scroll_starfield(
    stars: tuple[StarDescriptor, ...],
    scroll_position: int,
) -> tuple[StarDescriptor, ...]:
    """Apply Galaxian's scroll and twinkle gate, without display flips or cropping."""

    if scroll_position < 0:
        raise ValueError("starfield scroll position must be non-negative")
    _validate_starfield(stars)
    return tuple(
        StarDescriptor(
            x=((star.x + scroll_position) & 0x1FF) >> 1,
            y=(star.y + ((scroll_position + star.x) >> 9)) & 0xFF,
            color=star.color,
        )
        for star in stars
        if _star_twinkling(star, scroll_position)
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


def _validate_decoded_sprites(sprites: tuple[PixelRows, ...]) -> None:
    if len(sprites) != SPRITE_COUNT:
        raise ValueError(f"expected {SPRITE_COUNT} decoded sprites, got {len(sprites)}")
    if any(
        len(sprite) != 16
        or any(len(row) != 16 or any(not 0 <= pixel <= 3 for pixel in row) for row in sprite)
        for sprite in sprites
    ):
        raise ValueError("decoded sprites must contain 64 16x16 rows of 2bpp pixel values")


def _validate_starfield(stars: tuple[StarDescriptor, ...]) -> None:
    if len(stars) != STARFIELD_STAR_COUNT:
        raise ValueError(f"expected {STARFIELD_STAR_COUNT} source stars, got {len(stars)}")
    if any(
        not 0 <= star.x < STARFIELD_GENERATOR_WIDTH
        or not 0 <= star.y < STARFIELD_GENERATOR_HEIGHT
        or not 1 <= star.color <= 0x3F
        for star in stars
    ):
        raise ValueError("source stars must have valid generator coordinates and nonzero colors")


def _star_twinkling(star: StarDescriptor, scroll_position: int) -> bool:
    x = ((star.x + scroll_position) & 0x1FF) >> 1
    y = (star.y + ((scroll_position + star.x) >> 9)) & 0xFF
    return bool((y & 1) ^ ((x >> 3) & 1))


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
