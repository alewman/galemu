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


class RomValidationError(ValueError):
    """A supplied ROM file does not match Galemu's verified parent set."""


def load_program_roms(rom_directory: Path) -> bytes:
    """Load the five verified program ROMs into their immutable 10 KiB image.

    The caller owns the directory location. This function neither searches the host
    filesystem nor silently accepts a similar Galaxian set: every file must match the
    documented length, CRC32, and SHA-1 before its bytes are accepted.
    """

    image = bytearray(PROGRAM_ROM_SIZE)
    for spec in PROGRAM_ROM_SPECS:
        path = rom_directory / spec.filename
        try:
            contents = path.read_bytes()
        except FileNotFoundError as error:
            raise RomValidationError(f"missing required program ROM: {path}") from error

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
