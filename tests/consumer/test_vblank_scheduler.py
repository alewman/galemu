"""Deterministic board vblank scheduling through z80-python's public IRQ API."""

from galemu.board import (
    VBLANK_DURATION_T_STATES,
    VBLANK_START_T_STATES,
    GalaxianBoard,
)


def make_vblank_board() -> GalaxianBoard:
    program_rom = bytearray(0x2800)
    program_rom[:2] = bytes((0x18, 0xFE))  # JR -2: deterministic idle loop
    board = GalaxianBoard(bytes(program_rom), enable_vblank=True)
    board.im = 1
    board.sp = 0x4000
    board.irq_enabled = True
    return board


def test_vblank_request_is_accepted_at_the_next_cpu_boundary() -> None:
    board = make_vblank_board()
    board.iff1 = True
    board.iff2 = True

    while board.vblank_count == 0:
        board.step()

    assert board.t_states >= VBLANK_START_T_STATES
    assert board.maskable_interrupt_pending is True
    assert board.events[-1].kind == "vblank_request"

    assert board.step() == 13
    assert (board.pc, board.sp, board.interrupt_accept_count) == (0x0038, 0x3FFE, 1)
    assert board.maskable_interrupt_pending is False
    assert board.events[-1].kind == "irq_accept"


def test_masked_vblank_request_expires_without_becoming_a_stale_irq() -> None:
    board = make_vblank_board()

    while board.t_states < VBLANK_START_T_STATES + VBLANK_DURATION_T_STATES:
        board.step()

    assert (board.vblank_count, board.interrupt_accept_count) == (1, 0)
    assert board.maskable_interrupt_pending is False
    assert [event.kind for event in board.events if event.kind.startswith("vblank_")] == [
        "vblank_request",
        "vblank_expire",
    ]


def test_vblank_does_not_request_cpu_interrupt_while_latch_is_disabled() -> None:
    board = make_vblank_board()
    board.irq_enabled = False
    board.iff1 = True

    while board.vblank_count == 0:
        board.step()

    assert board.maskable_interrupt_pending is False
    assert board.interrupt_accept_count == 0
    assert all(not event.kind.startswith("vblank_") for event in board.events)
