# SPDX-License-Identifier: MIT
"""Validated loaders for the verified Galaxian ROM dump."""

from __future__ import annotations

from dataclasses import dataclass
from hashlib import sha1
from pathlib import Path
from zipfile import BadZipFile, ZipFile, ZipInfo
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


def load_program_roms(rom_source: Path) -> bytes:
    """Load the five verified program ROMs into their immutable 10 KiB image.

    ``rom_source`` may be an extracted directory or a MAME ZIP archive. This function
    never extracts archive members and never silently accepts a similar Galaxian set:
    every file must match the documented length, CRC32, and SHA-1.
    """

    return _load_rom_region(rom_source, PROGRAM_ROM_SPECS, PROGRAM_ROM_SIZE, "program ROM")


def load_graphics_rom(rom_source: Path) -> bytes:
    """Load the verified 4 KiB graphics region used by both tiles and sprites."""

    return _load_rom_region(rom_source, GRAPHICS_ROM_SPECS, GRAPHICS_ROM_SIZE, "graphics ROM")


def load_palette_prom(rom_source: Path) -> bytes:
    """Load the verified 32-byte color PROM for the parent board's palette."""

    return _read_rom(rom_source, PALETTE_PROM_SPEC, "palette PROM")


def _load_rom_region(
    rom_source: Path,
    specs: tuple[RomSpec, ...],
    size: int,
    region_name: str,
) -> bytes:
    image = bytearray(size)
    for spec in specs:
        contents = _read_rom(rom_source, spec, region_name)
        image[spec.offset : spec.offset + spec.size] = contents
    return bytes(image)


def _read_rom(rom_source: Path, spec: RomSpec, region_name: str) -> bytes:
    if rom_source.is_dir():
        path = rom_source / spec.filename
        try:
            contents = path.read_bytes()
        except OSError as error:
            if isinstance(error, FileNotFoundError):
                raise RomValidationError(f"missing required {region_name}: {path}") from error
            raise RomValidationError(
                f"could not read required {region_name} {path}: {error}"
            ) from error
        _validate_rom(str(path), contents, spec)
        return contents

    if not rom_source.exists():
        raise RomValidationError(f"ROM source does not exist: {rom_source}")
    if not rom_source.is_file():
        raise RomValidationError(f"ROM source is neither a directory nor a ZIP file: {rom_source}")

    try:
        with ZipFile(rom_source) as archive:
            member = _find_archive_member(archive, rom_source, spec, region_name)
            try:
                contents = archive.read(member)
            except (BadZipFile, OSError, RuntimeError) as error:
                raise RomValidationError(
                    f"could not read {member.filename!r} from ROM archive {rom_source}: {error}"
                ) from error
    except BadZipFile as error:
        raise RomValidationError(f"invalid ROM ZIP archive {rom_source}: {error}") from error
    except OSError as error:
        raise RomValidationError(f"could not open ROM ZIP archive {rom_source}: {error}") from error

    _validate_rom(f"{rom_source}!{member.filename}", contents, spec)
    return contents


def _find_archive_member(
    archive: ZipFile,
    archive_path: Path,
    spec: RomSpec,
    region_name: str,
) -> ZipInfo:
    """Resolve one ROM by basename and identity, allowing nested and mixed-case ZIPs."""

    candidates = [
        member
        for member in archive.infolist()
        if not member.is_dir()
        and member.filename.replace("\\", "/").rsplit("/", 1)[-1].casefold()
        == spec.filename.casefold()
    ]
    if not candidates:
        raise RomValidationError(
            f"missing required {region_name}: {spec.filename} in archive {archive_path}"
        )

    identity_matches = [
        member
        for member in candidates
        if member.file_size == spec.size and spec.crc32 == member.CRC
    ]
    if len(identity_matches) == 1:
        return identity_matches[0]
    if len(candidates) == 1:
        return candidates[0]

    names = ", ".join(sorted(member.filename for member in candidates))
    if not identity_matches:
        raise RomValidationError(
            f"no copy of {spec.filename} in archive {archive_path} matches its expected "
            f"size and CRC32; candidates: {names}"
        )
    raise RomValidationError(
        f"archive {archive_path} contains multiple valid copies of {spec.filename}: {names}"
    )


def _validate_rom(label: str, contents: bytes, spec: RomSpec) -> None:
    if len(contents) != spec.size:
        raise RomValidationError(
            f"{label}: expected {spec.size} bytes, found {len(contents)} bytes"
        )

    actual_crc32 = crc32(contents)
    if actual_crc32 != spec.crc32:
        raise RomValidationError(
            f"{label}: expected CRC32 {spec.crc32:08x}, found {actual_crc32:08x}"
        )

    actual_sha1 = sha1(contents).hexdigest()
    if actual_sha1 != spec.sha1_hex:
        raise RomValidationError(
            f"{label}: expected SHA-1 {spec.sha1_hex}, found {actual_sha1}"
        )
