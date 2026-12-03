# SPDX-License-Identifier: MIT
"""FFmpeg-backed capture of deterministic Galemu video frames and synthesized audio."""

from __future__ import annotations

import shutil
import subprocess
import tempfile
import wave
from pathlib import Path
from typing import BinaryIO

from galemu.devices import SoundEvent
from galemu.render import NATIVE_HEIGHT, NATIVE_WIDTH, RGBRows
from galemu.synth import SAMPLE_RATE, SoundState, synthesize_frame

PORTRAIT_WIDTH = NATIVE_HEIGHT
PORTRAIT_HEIGHT = NATIVE_WIDTH
RECORDING_SCALE = 3


class RecordingError(RuntimeError):
    """Raised when FFmpeg recording cannot start or finish safely."""


class SessionRecorder:
    """Stream portrait RGB video to FFmpeg and mux deterministic PCM on close."""

    def __init__(self, output: Path) -> None:
        ffmpeg = shutil.which("ffmpeg")
        if ffmpeg is None:
            raise RecordingError("--record requires ffmpeg on PATH")
        self.output = output.resolve()
        self.output.parent.mkdir(parents=True, exist_ok=True)
        self._ffmpeg = ffmpeg
        self._temporary = tempfile.TemporaryDirectory(
            prefix=".galemu-record-", dir=self.output.parent
        )
        temporary_path = Path(self._temporary.name)
        self._video_path = temporary_path / "video.mp4"
        self._audio_path = temporary_path / "audio.wav"
        self._wave = wave.Wave_write(str(self._audio_path))
        self._wave.setnchannels(1)
        self._wave.setsampwidth(2)
        self._wave.setframerate(SAMPLE_RATE)
        self._state = SoundState()
        self.frame_count = 0
        self._closed = False
        self._encoder = subprocess.Popen(
            [
                ffmpeg,
                "-hide_banner",
                "-loglevel",
                "error",
                "-y",
                "-f",
                "rawvideo",
                "-pixel_format",
                "rgb24",
                "-video_size",
                f"{PORTRAIT_WIDTH}x{PORTRAIT_HEIGHT}",
                "-framerate",
                "2000/33",
                "-i",
                "pipe:0",
                "-an",
                "-vf",
                (
                    f"scale={PORTRAIT_WIDTH * RECORDING_SCALE}:"
                    f"{PORTRAIT_HEIGHT * RECORDING_SCALE}:flags=neighbor"
                ),
                "-c:v",
                "libx264",
                "-preset",
                "veryfast",
                "-crf",
                "18",
                "-pix_fmt",
                "yuv420p",
                str(self._video_path),
            ],
            stdin=subprocess.PIPE,
            stderr=subprocess.PIPE,
        )

    def write_frame(self, frame: RGBRows, events: tuple[SoundEvent, ...]) -> None:
        """Append one exact hardware frame and its corresponding audio samples."""

        if self._closed:
            raise RecordingError("cannot write to a closed recording")
        stdin = self._encoder.stdin
        if stdin is None:
            raise RecordingError("ffmpeg video input is unavailable")
        try:
            stdin.write(portrait_rgb_bytes(frame))
        except BrokenPipeError as error:
            raise RecordingError(self._encoder_error("ffmpeg stopped while recording")) from error
        self._state, pcm = synthesize_frame(self._state, events)
        self._wave.writeframesraw(pcm)
        self.frame_count += 1

    def close(self) -> None:
        """Finish video encoding, close WAV output, and mux both streams into the target."""

        if self._closed:
            return
        self._closed = True
        stdin: BinaryIO | None = self._encoder.stdin
        if stdin is not None:
            stdin.close()
        self._wave.close()
        return_code = self._encoder.wait()
        if return_code:
            message = self._encoder_error("ffmpeg video encoding failed")
            self._temporary.cleanup()
            raise RecordingError(message)
        if self.frame_count == 0:
            self._temporary.cleanup()
            raise RecordingError("recording closed before any frames were captured")
        result = subprocess.run(
            [
                self._ffmpeg,
                "-hide_banner",
                "-loglevel",
                "error",
                "-y",
                "-i",
                str(self._video_path),
                "-i",
                str(self._audio_path),
                "-c:v",
                "copy",
                "-c:a",
                "aac",
                "-b:a",
                "192k",
                "-shortest",
                "-movflags",
                "+faststart",
                str(self.output),
            ],
            capture_output=True,
            text=True,
            check=False,
        )
        self._temporary.cleanup()
        if result.returncode:
            raise RecordingError(f"ffmpeg audio/video mux failed: {result.stderr.strip()}")

    def _encoder_error(self, prefix: str) -> str:
        stderr = self._encoder.stderr
        details = stderr.read().decode(errors="replace").strip() if stderr is not None else ""
        return f"{prefix}: {details}" if details else prefix


def portrait_rgb_bytes(frame: RGBRows) -> bytes:
    """Rotate a 256x224 native frame clockwise into 224x256 row-major RGB bytes."""

    if len(frame) != NATIVE_HEIGHT or any(len(row) != NATIVE_WIDTH for row in frame):
        raise ValueError("recording frame must use the native 256x224 dimensions")
    return bytes(
        component
        for portrait_y in range(PORTRAIT_HEIGHT)
        for portrait_x in range(PORTRAIT_WIDTH)
        for component in frame[NATIVE_HEIGHT - 1 - portrait_x][portrait_y]
    )
