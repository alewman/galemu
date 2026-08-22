"""Tests for the optional pygame adapter's pure board-facing boundaries."""

from types import SimpleNamespace

from galemu.display import FrameComposer, _frame_to_bytes
from galemu.render import NATIVE_HEIGHT, NATIVE_WIDTH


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
