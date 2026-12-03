# SPDX-License-Identifier: MIT
"""Deterministic, multi-frame evidence from the verified parent ROM."""

from pathlib import Path

import pytest

from galemu.board import CPU_T_STATES_PER_FRAME, VBLANK_START_T_STATES, GalaxianBoard
from galemu.trace import serialize_events, serialize_snapshot

ROM_DIRECTORY = Path(__file__).parents[2] / "rom" / "galaxian"
FRAME_COUNT = 90
INPUT_OBSERVATION_FRAME = 120


def _run_to_frame_count() -> tuple[GalaxianBoard, list[str]]:
    board = GalaxianBoard.from_rom_directory(ROM_DIRECTORY, enable_vblank=True)
    checkpoints: list[str] = []
    while board.vblank_count < FRAME_COUNT:
        board.step()
        if board.vblank_count > len(checkpoints):
            checkpoints.append(serialize_snapshot(board.snapshot()))
    while board.non_maskable_interrupt_pending:
        board.step()
    return board, checkpoints


def _run_input_transition() -> tuple[GalaxianBoard, str]:
    board = GalaxianBoard.from_rom_directory(
        ROM_DIRECTORY,
        enable_vblank=True,
        input_trace_limit=6,
    )
    while board.vblank_count < INPUT_OBSERVATION_FRAME:
        board.step()

    board.inputs.in0 = 0x10  # Active-high player-one fire bit.
    while len(board.input_read_events) < 1:
        board.step()
    board.inputs.in0 = 0x00
    while len(board.input_read_events) < board.input_trace_limit:
        board.step()
    return board, serialize_events(board.input_read_events)


@pytest.mark.rom
@pytest.mark.slow
def test_real_rom_multiframe_evidence_is_deterministic() -> None:
    first, first_checkpoints = _run_to_frame_count()
    second, second_checkpoints = _run_to_frame_count()

    assert len(first_checkpoints) == FRAME_COUNT
    assert first_checkpoints == second_checkpoints
    assert serialize_events(first.events) == serialize_events(second.events)
    assert serialize_snapshot(first.snapshot()) == serialize_snapshot(second.snapshot())
    assert (
        first.instruction_count,
        first.t_states,
        first.pc,
        first.sp,
        first.vblank_count,
        first.interrupt_accept_count,
    ) == (646_976, 4_554_252, 0x0066, 0x43FE, FRAME_COUNT, 3)
    assert first.t_states == VBLANK_START_T_STATES + (FRAME_COUNT - 1) * CPU_T_STATES_PER_FRAME + 12
    assert [
        (event.kind, event.instruction, event.t_states_before, event.pc)
        for event in first.events
        if "nmi" in event.kind
    ] == [
        ("vblank_nmi_request", 634_792, 4_452_873, 0x200F),
        ("nmi_accept", 634_792, 4_452_873, 0x0066),
        ("vblank_nmi_request", 640_884, 4_503_557, 0x200F),
        ("nmi_accept", 640_884, 4_503_557, 0x0066),
        ("vblank_nmi_request", 646_976, 4_554_241, 0x200F),
        ("nmi_accept", 646_976, 4_554_241, 0x0066),
    ]


@pytest.mark.rom
@pytest.mark.slow
def test_real_rom_observes_a_controlled_input_transition() -> None:
    first, first_reads = _run_input_transition()
    _second, second_reads = _run_input_transition()

    assert first_reads == second_reads
    assert (first.instruction_count, first.t_states, first.pc, first.sp) == (
        830_615,
        6_078_904,
        0x1C96,
        0x43F0,
    )
    assert [
        (event.instruction, event.t_states_before, event.pc, event.address, event.value)
        for event in first.input_read_events
    ] == [
        (830_210, 6_075_885, 0x1C46, 0x6000, 0x10),
        (830_214, 6_075_921, 0x1C53, 0x6800, 0x00),
        (830_228, 6_076_026, 0x1C76, 0x6800, 0x00),
        (830_389, 6_077_215, 0x1C80, 0x7000, 0x04),
        (830_509, 6_078_108, 0x1C8A, 0x7000, 0x04),
        (830_615, 6_078_891, 0x1C96, 0x6000, 0x00),
    ]
