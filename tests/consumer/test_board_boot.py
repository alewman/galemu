# SPDX-License-Identifier: MIT
"""Golden, headless initialization trace for the verified Galaxian program ROMs."""

from collections import Counter
from pathlib import Path

import pytest

from galemu.board import BoardEvent, GalaxianBoard
from galemu.trace import serialize_events, serialize_snapshot

ROM_DIRECTORY = Path(__file__).parents[2] / "rom" / "galaxian"


def run_boot_trace() -> GalaxianBoard:
    board = GalaxianBoard.from_rom_directory(ROM_DIRECTORY)
    for _ in range(5_000):
        board.step()
    return board


def event_signature(event: BoardEvent) -> tuple[int, int, int, str, int, int]:
    return (
        event.instruction,
        event.t_states_before,
        event.pc,
        event.kind,
        event.address,
        event.value,
    )


@pytest.mark.rom
def test_verified_rom_boot_trace_is_deterministic_and_board_visible() -> None:
    first = run_boot_trace()
    second = run_boot_trace()

    assert (first.instruction_count, first.t_states, first.pc) == (5_000, 35_143, 0x1AA3)
    assert [event_signature(event) for event in first.events] == [
        event_signature(event) for event in second.events
    ]
    assert serialize_events(first.events) == serialize_events(second.events)
    assert serialize_snapshot(first.snapshot()) == serialize_snapshot(second.snapshot())
    assert dict(first.snapshot().registers) == {
        "a": 0x3B,
        "f": 0x38,
        "b": 0x03,
        "c": 0x20,
        "d": 0x00,
        "e": 0x00,
        "h": 0x41,
        "l": 0x05,
        "sp": 0x0000,
        "pc": 0x1AA3,
        "ix": 0x0000,
        "iy": 0x0000,
        "i": 0x00,
        "r": 0x08,
        "iff1": 0,
        "iff2": 0,
        "im": 0,
        "halted": 0,
    }
    assert len(first.events) == 1_564
    assert Counter(event.kind for event in first.events) == {
        "video_ram": 1_024,
        "work_ram": 262,
        "object_ram_unused": 128,
        "attribute_ram": 64,
        "sprite_ram": 32,
        "bullet_ram": 32,
        "sound_background_resistor": 4,
        "sound_tone_enable": 3,
        "sound_hit": 1,
        "sound_unused": 1,
        "sound_fire": 1,
        "sound_volume": 2,
        "irq_enable": 2,
        "start_lamp_1": 1,
        "start_lamp_2": 1,
        "coin_lockout": 1,
        "coin_counter": 1,
        "star_enable": 1,
        "flip_x": 1,
        "flip_y": 1,
        "sound_pitch": 1,
    }
    assert [event_signature(event) for event in first.events[:4]] == [
        (2, 4, 0x0004, "irq_enable", 0x7001, 0x00),
        (7, 51, 0x1A5D, "video_ram", 0x5000, 0x10),
        (10, 72, 0x1A5D, "video_ram", 0x5001, 0x10),
        (13, 93, 0x1A5D, "video_ram", 0x5002, 0x10),
    ]
    assert [event_signature(event) for event in first.events[-1:]] == [
        (5_000, 35_136, 0x1AA3, "work_ram", 0x4105, 0x3B)
    ]
    assert first.video_ram[:16] == bytes((0x10,)) * 16
