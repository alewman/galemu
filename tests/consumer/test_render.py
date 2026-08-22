"""Pure M5 native-raster composition tests without pygame or ROM files."""

import pytest

from galemu.render import NATIVE_HEIGHT, NATIVE_WIDTH, colorize_tilemap


def make_indices(value: int = 0) -> tuple[tuple[int, ...], ...]:
    return tuple((value,) * NATIVE_WIDTH for _ in range(NATIVE_HEIGHT))


def test_colorize_tilemap_maps_each_native_palette_index_to_rgb() -> None:
    palette = tuple((index, index + 1, index + 2) for index in range(32))
    rows = list(make_indices())
    rows[0] = (0, 31) + (0,) * (NATIVE_WIDTH - 2)

    frame = colorize_tilemap(tuple(rows), palette)

    assert (len(frame), len(frame[0])) == (NATIVE_HEIGHT, NATIVE_WIDTH)
    assert frame[0][:2] == ((0, 1, 2), (31, 32, 33))


@pytest.mark.parametrize(
    ("indices", "palette", "message"),
    [
        (make_indices(), ((0, 0, 0),) * 31, "expected a 32-entry palette"),
        (make_indices()[:-1], ((0, 0, 0),) * 32, "palette indices must be"),
        (make_indices(32), ((0, 0, 0),) * 32, "palette indices must be"),
    ],
)
def test_colorize_tilemap_rejects_invalid_frame_or_palette(
    indices: tuple[tuple[int, ...], ...],
    palette: tuple[tuple[int, int, int], ...],
    message: str,
) -> None:
    with pytest.raises(ValueError, match=message):
        colorize_tilemap(indices, palette)
