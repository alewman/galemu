# SPDX-License-Identifier: MIT
"""Deterministic board vblank scheduling through z80-python's public IRQ API."""

from galemu.board import (
    VBLANK_START_T_STATES,
    GalaxianBoard,
)


def make_vblank_board() -> GalaxianBoard:
    program_rom = bytearray(0x2800)
    program_rom[:2] = bytes((0x18, 0xFE))  # JR -2: deterministic idle loop
    board = GalaxianBoard(bytes(program_rom), enable_vblank=True)
    board.sp = 0x4000
    board.irq_enabled = True
    return board


def test_vblank_nmi_is_accepted_at_the_next_cpu_boundary() -> None:
    board = make_vblank_board()

    while board.vblank_count == 0:
        board.step()

    assert board.t_states >= VBLANK_START_T_STATES
    assert board.non_maskable_interrupt_pending is True
    assert board.events[-1].kind == "vblank_nmi_request"

    assert board.step() == 11
    assert (board.pc, board.sp, board.interrupt_accept_count) == (0x0066, 0x3FFE, 1)
    assert board.non_maskable_interrupt_pending is False
    assert board.events[-1].kind == "nmi_accept"


def test_vblank_nmi_ignores_maskable_interrupt_flip_flops() -> None:
    board = make_vblank_board()
    board.iff1 = False
    board.iff2 = False

    while board.vblank_count == 0:
        board.step()

    assert board.non_maskable_interrupt_pending is True
    assert board.step() == 11
    assert (board.pc, board.iff1, board.iff2) == (0x0066, False, False)


def test_vblank_does_not_request_nmi_while_latch_is_disabled() -> None:
    board = make_vblank_board()
    board.irq_enabled = False

    while board.vblank_count == 0:
        board.step()

    assert board.non_maskable_interrupt_pending is False
    assert board.interrupt_accept_count == 0
    assert all(not event.kind.startswith("vblank_") for event in board.events)
