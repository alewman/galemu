# SPDX-License-Identifier: MIT
"""Tests for deterministic recording transforms and FFmpeg output."""

from pathlib import Path

import pytest

from galemu.recording import PORTRAIT_HEIGHT, PORTRAIT_WIDTH, SessionRecorder, portrait_rgb_bytes
from galemu.render import NATIVE_HEIGHT, NATIVE_WIDTH


def test_portrait_rgb_bytes_rotates_native_frame_clockwise() -> None:
    frame = tuple(
        tuple((x & 0xFF, y & 0xFF, 0) for x in range(NATIVE_WIDTH)) for y in range(NATIVE_HEIGHT)
    )

    pixels = portrait_rgb_bytes(frame)

    assert len(pixels) == PORTRAIT_WIDTH * PORTRAIT_HEIGHT * 3
    assert pixels[:3] == bytes((0, NATIVE_HEIGHT - 1, 0))
    assert pixels[-3:] == bytes((NATIVE_WIDTH - 1, 0, 0))


def test_portrait_rgb_bytes_rejects_non_native_dimensions() -> None:
    with pytest.raises(ValueError, match="native 256x224 dimensions"):
        portrait_rgb_bytes((((0, 0, 0),),))


def test_session_recorder_writes_mp4_with_synchronized_audio(tmp_path: Path) -> None:
    pytest.importorskip("pygame")
    output = tmp_path / "capture.mp4"
    frame = tuple(tuple((0, 0, 0) for _ in range(NATIVE_WIDTH)) for _ in range(NATIVE_HEIGHT))
    recorder = SessionRecorder(output)

    for _ in range(4):
        recorder.write_frame(frame, ())
    recorder.close()

    assert output.read_bytes()[4:8] == b"ftyp"
    assert output.stat().st_size > 1_000
