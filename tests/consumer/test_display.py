# SPDX-License-Identifier: MIT
"""Tests for the optional pygame adapter's pure board-facing boundaries."""

from hashlib import sha256
from pathlib import Path
from types import SimpleNamespace

import pytest

from galemu.board import BoardEvent, GalaxianBoard
from galemu.devices import SoundEvent
from galemu.display import (
    FRAME_DURATION,
    FrameComposer,
    _frame_to_bytes,
    _frames_due,
    _mono_to_stereo,
    _sound_events,
)
from galemu.render import NATIVE_HEIGHT, NATIVE_WIDTH

ROM_DIRECTORY = Path(__file__).parents[2] / "rom" / "galaxian"


def test_frame_composer_reads_board_memory_through_the_pure_compositor() -> None:
    tile = tuple((1,) * 8 for _ in range(8))
    composer = FrameComposer(
        palette=tuple((index, 0, 0) for index in range(32)),
        tiles=(tile,) * 256,
        sprites=(tuple((0,) * 16 for _ in range(16)),) * 64,
        starfield=(),
        star_palette=((0, 0, 0),) * 64,
    )
    board = SimpleNamespace(
        video_ram=bytearray(0x400),
        object_ram=bytearray(0x100),
        starfield_enabled=False,
        vblank_count=0,
        flip_x=False,
        flip_y=False,
    )

    frame = composer.compose(board)

    assert frame[0][0] == (1, 0, 0)


def test_frame_to_bytes_is_native_row_major_rgb() -> None:
    frame = tuple(tuple((x, y, 0) for x in range(NATIVE_WIDTH)) for y in range(NATIVE_HEIGHT))

    pixels = _frame_to_bytes(frame)

    assert len(pixels) == NATIVE_WIDTH * NATIVE_HEIGHT * 3
    assert pixels[:6] == bytes((0, 0, 0, 1, 0, 0))
    final = (NATIVE_WIDTH * NATIVE_HEIGHT - 1) * 3
    assert pixels[final:] == bytes((NATIVE_WIDTH - 1, NATIVE_HEIGHT - 1, 0))


def test_mono_pcm_is_duplicated_into_equal_stereo_channels() -> None:
    mono = bytes((1, 0, 255, 255))

    assert _mono_to_stereo(mono) == bytes((1, 0, 1, 0, 255, 255, 255, 255))


def test_sound_events_select_only_reconstructable_semantic_writes() -> None:
    events = [
        BoardEvent(1, 0, 0, "video_ram", 0x5000, 0xFF),
        BoardEvent(2, 4, 2, "sound_fire", 0x6805, 1),
        BoardEvent(3, 8, 4, "sound_pitch", 0x7800, 0x4A),
    ]

    assert _sound_events(events) == (
        SoundEvent("sound_fire", 1),
        SoundEvent("sound_pitch", 0x4A),
    )


def test_wall_clock_scheduler_catches_up_without_unbounded_spiral() -> None:
    deadline = 10.0

    assert _frames_due(deadline, deadline) == 1
    assert _frames_due(deadline + FRAME_DURATION * 1.5, deadline) == 2
    assert _frames_due(deadline + FRAME_DURATION * 20, deadline) == 4


@pytest.mark.rom
@pytest.mark.slow
def test_verified_rom_coin_and_start_reach_a_deterministic_gameplay_frame() -> None:
    board = GalaxianBoard.from_rom_directory(ROM_DIRECTORY, enable_vblank=True)
    composer = FrameComposer.from_rom_directory(ROM_DIRECTORY)

    _advance_to_vblank(board, 300)
    board.set_input("coin_1", True)
    _advance_to_vblank(board, 420)
    board.set_input("coin_1", False)
    _advance_to_vblank(board, 480)
    board.set_input("start_1", True)
    _advance_to_vblank(board, 600)
    board.set_input("start_1", False)
    _advance_to_vblank(board, 900)

    frame = composer.compose(board)

    assert (board.vblank_count, board.instruction_count, board.t_states) == (
        900,
        5_581_910,
        45_611_523,
    )
    assert board.inputs.as_tuple() == (0x00, 0x00, 0x04)
    assert sum(pixel != (0, 0, 0) for row in frame for pixel in row) == 3_060
    assert sha256(_frame_to_bytes(frame)).hexdigest() == (
        "0cf568878a3547c1abd9ef86549f4c1444e63c23456f89d21a67fc129400ed40"
    )


def _advance_to_vblank(board: GalaxianBoard, target: int) -> None:
    while board.vblank_count < target:
        board.step()
