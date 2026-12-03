# SPDX-License-Identifier: MIT
"""Tests for stable, data-first board trace and snapshot evidence."""

from galemu.board import BoardEvent, GalaxianBoard
from galemu.trace import serialize_events, serialize_run, serialize_snapshot


def test_event_serialization_is_canonical() -> None:
    events = [BoardEvent(2, 4, 0x0004, "irq_enable", 0x7001, 0)]

    assert serialize_events(events) == (
        '[{"address":28673,"instruction":2,"kind":"irq_enable","pc":4,'
        '"t_states_before":4,"value":0}]'
    )


def test_snapshot_is_immutable_and_captures_named_cpu_state() -> None:
    board = GalaxianBoard(bytes(0x2800))
    board.a = 0x12
    board.write_byte(0x4000, 0x34)
    snapshot = board.snapshot()
    board.a = 0x56
    board.write_byte(0x4000, 0x78)

    assert dict(snapshot.registers)["a"] == 0x12
    assert snapshot.work_ram[0] == 0x34
    assert '"a":18' in serialize_snapshot(snapshot)


def test_complete_run_serialization_has_stable_top_level_shape() -> None:
    board = GalaxianBoard(bytes(0x2800))
    board.write_byte(0x4000, 0x34)

    assert serialize_run(board.events, board.snapshot()).startswith(
        '{"events":[{"address":16384,"instruction":1,'
    )
