# SPDX-License-Identifier: MIT
"""Deep headless boot evidence up to the real ROM's vblank-NMI enable write."""

from pathlib import Path

import pytest

from galemu.board import GalaxianBoard

ROM_DIRECTORY = Path(__file__).parents[2] / "rom" / "galaxian"
NMI_ENABLE_INSTRUCTION = 632_753


@pytest.mark.rom
@pytest.mark.slow
def test_real_rom_reaches_device_initialization_and_enables_vblank_nmi() -> None:
    board = GalaxianBoard.from_rom_directory(ROM_DIRECTORY)
    for _ in range(NMI_ENABLE_INSTRUCTION):
        board.step()

    assert (board.instruction_count, board.t_states, board.pc) == (
        NMI_ENABLE_INSTRUCTION,
        4_434_249,
        0x1BCA,
    )
    assert (board.irq_enabled, board.starfield_enabled, board.flip_x, board.flip_y) == (
        True,
        True,
        False,
        False,
    )
    assert [
        (event.instruction, event.pc, event.value)
        for event in board.events
        if event.kind == "irq_enable"
    ] == [
        (2, 0x0004, 0x00),
        (3_922, 0x1A91, 0x00),
        (632_737, 0x1B9D, 0x00),
        (NMI_ENABLE_INSTRUCTION, 0x1BCA, 0x01),
    ]


@pytest.mark.rom
@pytest.mark.slow
def test_real_rom_accepts_the_first_vblank_nmi() -> None:
    board = GalaxianBoard.from_rom_directory(ROM_DIRECTORY, enable_vblank=True)
    while board.interrupt_accept_count == 0:
        board.step()

    assert (board.instruction_count, board.t_states, board.pc, board.sp) == (
        634_792,
        4_452_884,
        0x0066,
        0x43FE,
    )
    assert (board.iff1, board.iff2, board.non_maskable_interrupt_pending) == (
        False,
        False,
        False,
    )
    assert [
        (event.kind, event.instruction, event.pc, event.address, event.value)
        for event in board.events
        if "nmi" in event.kind
    ] == [
        ("vblank_nmi_request", 634_792, 0x200F, 0x7001, 0x01),
        ("nmi_accept", 634_792, 0x0066, 0x0066, 0x0B),
    ]
