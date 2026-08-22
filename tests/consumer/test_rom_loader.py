"""Tests for verified, deterministic Galaxian program-ROM loading."""

from pathlib import Path

import pytest

from galemu.roms import (
    PROGRAM_ROM_SIZE,
    PROGRAM_ROM_SPECS,
    RomValidationError,
    load_program_roms,
)

ROM_DIRECTORY = Path(__file__).parents[2] / "rom" / "galaxian"


@pytest.mark.rom
def test_load_program_roms_matches_verified_parent_set() -> None:
    image = load_program_roms(ROM_DIRECTORY)

    assert len(image) == PROGRAM_ROM_SIZE
    for spec in PROGRAM_ROM_SPECS:
        expected = (ROM_DIRECTORY / spec.filename).read_bytes()
        assert image[spec.offset : spec.offset + spec.size] == expected


def test_load_program_roms_rejects_missing_file(tmp_path: Path) -> None:
    with pytest.raises(RomValidationError, match=r"missing required program ROM: .*galmidw\.u"):
        load_program_roms(tmp_path)


@pytest.mark.rom
def test_load_program_roms_rejects_modified_dump(tmp_path: Path) -> None:
    for spec in PROGRAM_ROM_SPECS:
        contents = (ROM_DIRECTORY / spec.filename).read_bytes()
        if spec.filename == "galmidw.w":
            contents = bytes((contents[0] ^ 0x01, *contents[1:]))
        (tmp_path / spec.filename).write_bytes(contents)

    with pytest.raises(RomValidationError, match=r"galmidw\.w: expected CRC32"):
        load_program_roms(tmp_path)
