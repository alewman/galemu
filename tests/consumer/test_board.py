# SPDX-License-Identifier: MIT
"""Deterministic headless-board tests for Galaxian's documented address map."""

from galemu.board import GalaxianBoard


def make_board() -> GalaxianBoard:
    return GalaxianBoard(bytes(range(256)) * 40)


def test_rom_is_read_only_and_unpopulated_program_space_returns_open_bus() -> None:
    board = make_board()

    assert board.read_byte(0x0001) == 0x01
    board.write_byte(0x0001, 0xA5)

    assert board.read_byte(0x0001) == 0x01
    assert board.read_byte(0x2800) == 0xFF


def test_ram_mirrors_share_the_documented_backing_arrays() -> None:
    board = make_board()

    board.write_byte(0x4401, 0x11)
    board.write_byte(0x5402, 0x22)
    board.write_byte(0x5943, 0x33)

    assert board.read_byte(0x4001) == 0x11
    assert board.read_byte(0x5002) == 0x22
    assert board.read_byte(0x5843) == 0x33
    assert [event.kind for event in board.events] == ["work_ram", "video_ram", "sprite_ram"]


def test_input_reads_and_device_mirrors_are_deterministic() -> None:
    board = make_board()
    board.inputs.in0 = 0xFE
    board.inputs.in1 = 0xFD
    board.inputs.in2 = 0xFB

    assert (board.read_byte(0x6000), board.read_byte(0x6FFF), board.read_byte(0x77FF)) == (
        0xFE,
        0xFD,
        0xFB,
    )

    board.write_byte(0x7701, 1)
    board.write_byte(0x7004, 1)
    board.write_byte(0x7800, 0x42)

    assert board.irq_enabled is True
    assert board.starfield_enabled is True
    assert [(event.kind, event.value) for event in board.events] == [
        ("irq_enable", 1),
        ("star_enable", 1),
        ("sound_pitch", 0x42),
    ]


def test_default_inputs_match_the_documented_galaxian_board_configuration() -> None:
    board = make_board()

    assert (board.inputs.in0, board.inputs.in1, board.inputs.in2) == (0x00, 0x00, 0x04)


def test_documented_input_routes_update_cpu_visible_active_high_bits() -> None:
    board = make_board()

    board.set_input("player_1_fire", True)
    board.set_input("start_2", True)

    assert (board.read_byte(0x6000), board.read_byte(0x6800), board.read_byte(0x7000)) == (
        0x10,
        0x02,
        0x04,
    )


def test_board_records_semantic_discrete_sound_events() -> None:
    board = make_board()

    board.write_byte(0x6004, 1)
    board.write_byte(0x6801, 1)
    board.write_byte(0x6803, 1)
    board.write_byte(0x6805, 1)
    board.write_byte(0x6807, 1)
    board.write_byte(0x7FFF, 0x42)

    assert [(event.kind, event.value) for event in board.events] == [
        ("sound_background_resistor", 1),
        ("sound_tone_enable", 1),
        ("sound_hit", 1),
        ("sound_fire", 1),
        ("sound_volume", 1),
        ("sound_pitch", 0x42),
    ]


def test_interactive_mode_can_skip_ram_traces_without_losing_device_events() -> None:
    board = make_board()
    board.trace_memory_writes = False

    board.write_byte(0x4000, 1)
    board.write_byte(0x5000, 2)
    board.write_byte(0x5800, 3)
    board.write_byte(0x6805, 1)

    assert (board.work_ram[0], board.video_ram[0], board.object_ram[0]) == (1, 2, 3)
    assert [(event.kind, event.value) for event in board.events] == [("sound_fire", 1)]


def test_input_read_trace_is_deterministic_and_bounded() -> None:
    board = GalaxianBoard(bytes(range(256)) * 40, input_trace_limit=2)
    board.inputs.in0 = 0x12
    board.inputs.in1 = 0x34
    board.inputs.in2 = 0x56

    assert [board.read_byte(address) for address in (0x6000, 0x6800, 0x7000)] == [
        0x12,
        0x34,
        0x56,
    ]
    assert [(event.kind, event.address, event.value) for event in board.input_read_events] == [
        ("input_read", 0x6000, 0x12),
        ("input_read", 0x6800, 0x34),
    ]


def test_debugger_peek_covers_mapped_values_without_observable_side_effects() -> None:
    board = GalaxianBoard(bytes(range(256)) * 40, input_trace_limit=8)
    board.work_ram[1] = 0x11
    board.video_ram[2] = 0x22
    board.object_ram[3] = 0x33
    board.inputs.in0, board.inputs.in1, board.inputs.in2 = 0x44, 0x55, 0x66
    before = board.snapshot()

    values = tuple(
        board.peek_byte(address)
        for address in (0x0001, 0x2800, 0x4401, 0x5402, 0x5903, 0x6000, 0x6800, 0x7000, 0xFFFF)
    )

    assert values == (0x01, 0xFF, 0x11, 0x22, 0x33, 0x44, 0x55, 0x66, 0xFF)
    assert board.snapshot() == before
    assert board.events == []
    assert board.input_read_events == []


def test_input_trace_limit_must_not_be_negative() -> None:
    try:
        GalaxianBoard(bytes(range(256)) * 40, input_trace_limit=-1)
    except ValueError as error:
        assert str(error) == "input_trace_limit must be non-negative"
    else:
        raise AssertionError("negative input trace limit was accepted")
