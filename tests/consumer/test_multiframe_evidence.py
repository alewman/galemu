"""Deterministic, multi-frame evidence from the verified parent ROM."""

from pathlib import Path

import pytest

from galemu.board import CPU_T_STATES_PER_FRAME, VBLANK_START_T_STATES, GalaxianBoard
from galemu.trace import serialize_events, serialize_snapshot

ROM_DIRECTORY = Path(__file__).parents[2] / "rom" / "galaxian"
FRAME_COUNT = 90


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
