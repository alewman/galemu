"""Validated loaders for the verified Galaxian ROM dump."""

from __future__ import annotations

from dataclasses import dataclass
from hashlib import sha1
from pathlib import Path
from zlib import crc32


@dataclass(frozen=True)
class RomSpec:
    """One immutable program-ROM requirement from ``docs/rom-manifest.md``."""

    filename: str
    offset: int
    size: int
    crc32: int
    sha1_hex: str


PROGRAM_ROM_SPECS = (
    RomSpec("galmidw.u", 0x0000, 0x0800, 0x745E2D61, "e65f74e35b1bfaccd407e168ea55678ae9b68edf"),
    RomSpec("galmidw.v", 0x0800, 0x0800, 0x9C999A40, "02fdcd95d8511e64c0d2b007b874112d53e41045"),
    RomSpec("galmidw.w", 0x1000, 0x0800, 0xB5894925, "0046b9ed697a34d088de1aead8bd7cbe526a2396"),
    RomSpec("galmidw.y", 0x1800, 0x0800, 0x6B3CA10B, "18d8714e5ef52f63ba8888ecc5a25b17b3bf17d1"),
    RomSpec("7l", 0x2000, 0x0800, 0x1B933207, "8b44b0f74420871454e27894d0f004859f9e59a9"),
)

PROGRAM_ROM_SIZE = 0x2800
GRAPHICS_ROM_SPECS = (
    RomSpec("1h.bin", 0x0000, 0x0800, 0x39FB43A4, "4755609bd974976f04855d51e08ec0d62ab4bc07"),
    RomSpec("1k.bin", 0x0800, 0x0800, 0x7E3F56A2, "a9795d8b7388f404f3b0e2c6ce15d713a4c5bafa"),
)
GRAPHICS_ROM_SIZE = 0x1000
PALETTE_PROM_SPEC = RomSpec(
    "6l.bpr", 0x0000, 0x0020, 0xC3AC9467, "f382ad5a34d282056c78a5ec00c30ec43772bae2"
)


class RomValidationError(ValueError):
    """A supplied ROM file does not match Galemu's verified parent set."""


def load_program_roms(rom_directory: Path) -> bytes:
    """Load the five verified program ROMs into their immutable 10 KiB image.

    The caller owns the directory location. This function neither searches the host
    filesystem nor silently accepts a similar Galaxian set: every file must match the
    documented length, CRC32, and SHA-1 before its bytes are accepted.
    """

    return _load_rom_region(rom_directory, PROGRAM_ROM_SPECS, PROGRAM_ROM_SIZE, "program ROM")


def load_graphics_rom(rom_directory: Path) -> bytes:
    """Load the verified 4 KiB graphics region used by both tiles and sprites."""

    return _load_rom_region(rom_directory, GRAPHICS_ROM_SPECS, GRAPHICS_ROM_SIZE, "graphics ROM")


def load_palette_prom(rom_directory: Path) -> bytes:
    """Load the verified 32-byte color PROM for the parent board's palette."""

    path = rom_directory / PALETTE_PROM_SPEC.filename
    try:
        contents = path.read_bytes()
    except FileNotFoundError as error:
        raise RomValidationError(f"missing required palette PROM: {path}") from error
    _validate_rom(path, contents, PALETTE_PROM_SPEC)
    return contents


def _load_rom_region(
    rom_directory: Path,
    specs: tuple[RomSpec, ...],
    size: int,
    region_name: str,
) -> bytes:
    image = bytearray(size)
    for spec in specs:
        path = rom_directory / spec.filename
        try:
            contents = path.read_bytes()
        except FileNotFoundError as error:
            raise RomValidationError(f"missing required {region_name}: {path}") from error

        _validate_rom(path, contents, spec)
        image[spec.offset : spec.offset + spec.size] = contents
    return bytes(image)


def _validate_rom(path: Path, contents: bytes, spec: RomSpec) -> None:
    if len(contents) != spec.size:
        raise RomValidationError(
            f"{path.name}: expected {spec.size} bytes, found {len(contents)} bytes"
        )

    actual_crc32 = crc32(contents)
    if actual_crc32 != spec.crc32:
        raise RomValidationError(
            f"{path.name}: expected CRC32 {spec.crc32:08x}, found {actual_crc32:08x}"
        )

    actual_sha1 = sha1(contents).hexdigest()
    if actual_sha1 != spec.sha1_hex:
        raise RomValidationError(
            f"{path.name}: expected SHA-1 {spec.sha1_hex}, found {actual_sha1}"
        )
