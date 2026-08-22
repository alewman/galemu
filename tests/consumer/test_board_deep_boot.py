"""Deep headless boot evidence up to the real ROM's vblank-IRQ enable write."""

from pathlib import Path

import pytest

from galemu.board import GalaxianBoard

ROM_DIRECTORY = Path(__file__).parents[2] / "rom" / "galaxian"
IRQ_ENABLE_INSTRUCTION = 632_753


@pytest.mark.rom
@pytest.mark.slow
def test_real_rom_reaches_device_initialization_and_enables_vblank_irq() -> None:
    board = GalaxianBoard.from_rom_directory(ROM_DIRECTORY)
    for _ in range(IRQ_ENABLE_INSTRUCTION):
        board.step()

    assert (board.instruction_count, board.t_states, board.pc) == (
        IRQ_ENABLE_INSTRUCTION,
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
        (632_753, 0x1BCA, 0x01),
    ]
