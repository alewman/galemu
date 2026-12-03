# SPDX-License-Identifier: MIT
"""Thin optional pygame presentation adapter over Galemu's pure frame transforms."""

from __future__ import annotations

from array import array
from dataclasses import dataclass, field, replace
from pathlib import Path
from time import perf_counter
from typing import TYPE_CHECKING, Any

from galemu.devices import SoundEvent, decode_sound_write
from galemu.render import BLACK, NATIVE_HEIGHT, RGBRows, compose_frame
from galemu.roms import load_graphics_rom, load_palette_prom
from galemu.synth import SAMPLE_RATE, SAMPLES_PER_FRAME, SoundState, synthesize_frame
from galemu.video import (
    RGB,
    TILE_HEIGHT,
    TILE_WIDTH,
    TILEMAP_COLUMNS,
    VISIBLE_Y_START,
    BulletDescriptor,
    PixelRows,
    SpriteDescriptor,
    StarDescriptor,
    build_star_palette,
    build_starfield,
    compose_tilemap,
    decode_bullet_descriptors,
    decode_palette_prom,
    decode_sprite_descriptors,
    decode_sprites,
    decode_tiles,
    scroll_starfield,
)

if TYPE_CHECKING:
    from galemu.board import BoardEvent, GalaxianBoard

FRAME_RATE = 6_144_000 / (384 * 264)
FRAME_DURATION = 1 / FRAME_RATE
MAX_CATCH_UP_FRAMES = 4
AUDIO_CHUNK_FRAMES = 4
KEYBOARD_INPUTS = {
    "left": "player_1_left",
    "right": "player_1_right",
    "space": "player_1_fire",
    "1": "start_1",
    "2": "start_2",
    "5": "coin_1",
}


@dataclass
class FrameComposer:
    """Predecoded immutable assets used to compose a board video-memory snapshot."""

    palette: tuple[tuple[int, int, int], ...]
    tiles: tuple[PixelRows, ...]
    sprites: tuple[PixelRows, ...]
    starfield: tuple[StarDescriptor, ...]
    star_palette: tuple[tuple[int, int, int], ...]
    _tilemap_source: bytes | None = field(default=None, init=False, repr=False)
    _tilemap: PixelRows | None = field(default=None, init=False, repr=False)
    _tile_base_frame: list[list[RGB]] | None = field(default=None, init=False, repr=False)
    _tile_transparency: list[list[bool]] | None = field(default=None, init=False, repr=False)

    @classmethod
    def from_rom_source(cls, rom_source: Path) -> FrameComposer:
        """Load and decode visual assets from a directory or ZIP after validation."""

        graphics = load_graphics_rom(rom_source)
        return cls(
            palette=decode_palette_prom(load_palette_prom(rom_source)),
            tiles=decode_tiles(graphics),
            sprites=decode_sprites(graphics),
            starfield=build_starfield(),
            star_palette=build_star_palette(),
        )

    @classmethod
    def from_rom_directory(cls, rom_directory: Path) -> FrameComposer:
        """Compatibility alias for callers that supply an extracted ROM directory."""

        return cls.from_rom_source(rom_directory)

    def compose(self, board: GalaxianBoard) -> RGBRows:
        """Produce the current native RGB frame from one board state."""

        object_ram = bytes(board.object_ram)
        tilemap_source = bytes(board.video_ram) + object_ram[:0x40]
        if self._tilemap_source is None:
            self._tilemap = compose_tilemap(
                tilemap_source[:0x400], tilemap_source[0x400:], self.tiles
            )
            self._tile_base_frame = [
                [self.palette[index] if index & 0x03 else BLACK for index in row]
                for row in self._tilemap
            ]
            self._tile_transparency = [
                [not (index & 0x03) for index in row] for row in self._tilemap
            ]
        elif tilemap_source != self._tilemap_source:
            self._update_tile_cache(tilemap_source)
        self._tilemap_source = tilemap_source
        assert self._tilemap is not None
        assert self._tile_base_frame is not None
        assert self._tile_transparency is not None
        stars = (
            _to_visible_stars(scroll_starfield(self.starfield, board.vblank_count))
            if board.starfield_enabled
            else ()
        )
        return compose_frame(
            self._tilemap,
            self.palette,
            stars=stars,
            star_palette=self.star_palette,
            sprites=_to_visible_sprites(
                decode_sprite_descriptors(object_ram[0x40:0x60], self.sprites)
            ),
            bullets=_to_visible_bullets(decode_bullet_descriptors(object_ram[0x60:0x80])),
            flip_x=board.flip_x,
            flip_y=board.flip_y,
            validate=False,
            base_frame=self._tile_base_frame,
            tile_transparency=self._tile_transparency,
        )

    def _update_tile_cache(self, source: bytes) -> None:
        """Apply changed tile RAM or column attributes to the cached visible layer."""

        assert self._tilemap_source is not None
        assert self._tile_base_frame is not None
        assert self._tile_transparency is not None
        previous = self._tilemap_source
        dirty_columns = {
            (offset - 0x400) // 2
            for offset in range(0x400, 0x440)
            if source[offset] != previous[offset]
        }
        for column in dirty_columns:
            self._paint_column(column, source)
        for offset in range(0x400):
            if source[offset] != previous[offset] and offset % TILEMAP_COLUMNS not in dirty_columns:
                self._paint_tile(offset, source)

    def _paint_column(self, column: int, source: bytes) -> None:
        scroll_y = source[0x400 + column * 2]
        for visible_y in range(NATIVE_HEIGHT):
            source_y = (visible_y + VISIBLE_Y_START + scroll_y) & 0xFF
            self._paint_source_row(column, visible_y, source_y, source)

    def _paint_tile(self, tile_offset: int, source: bytes) -> None:
        column = tile_offset % TILEMAP_COLUMNS
        tile_row = tile_offset // TILEMAP_COLUMNS
        scroll_y = source[0x400 + column * 2]
        for pixel_y in range(TILE_HEIGHT):
            source_y = tile_row * TILE_HEIGHT + pixel_y
            visible_y = (source_y - VISIBLE_Y_START - scroll_y) & 0xFF
            if visible_y < NATIVE_HEIGHT:
                self._paint_source_row(column, visible_y, source_y, source)

    def _paint_source_row(self, column: int, visible_y: int, source_y: int, source: bytes) -> None:
        assert self._tile_base_frame is not None
        assert self._tile_transparency is not None
        tile_offset = (source_y // TILE_HEIGHT) * TILEMAP_COLUMNS + column
        tile = self.tiles[source[tile_offset]][source_y % TILE_HEIGHT]
        color_base = (source[0x400 + column * 2 + 1] & 0x07) * 4
        x_start = column * TILE_WIDTH
        for pixel_x, pixel in enumerate(tile):
            self._tile_base_frame[visible_y][x_start + pixel_x] = (
                self.palette[color_base + pixel] if pixel else BLACK
            )
            self._tile_transparency[visible_y][x_start + pixel_x] = not pixel


@dataclass
class PygameAudio:
    """Best-effort pygame audio sink; failure never prevents video execution."""

    pygame: Any
    state: SoundState = field(default_factory=SoundState)
    channel: Any | None = None
    pending: bytearray = field(default_factory=bytearray)
    started: bool = False

    @classmethod
    def create(cls, pygame: Any) -> PygameAudio:
        """Initialize a mono PCM channel when an audio device is available."""

        try:
            expected = (SAMPLE_RATE, -16, 2)
            if pygame.mixer.get_init() != expected:
                pygame.mixer.quit()
                pygame.mixer.init(frequency=SAMPLE_RATE, size=-16, channels=2, buffer=512)
            if pygame.mixer.get_init() != expected:
                raise pygame.error("mixer did not accept 48 kHz stereo PCM")
            return cls(pygame, channel=pygame.mixer.Channel(0))
        except pygame.error:
            return cls(pygame)

    def play_frames(self, event_frames: tuple[tuple[SoundEvent, ...], ...]) -> None:
        """Advance sound at board cadence and queue one contiguous presentation buffer."""

        for events in event_frames:
            self.state, pcm = synthesize_frame(self.state, events)
            self.pending.extend(_mono_to_stereo(pcm))
        if self.channel is None:
            return
        frame_bytes = SAMPLES_PER_FRAME * 2 * 2
        maximum_bytes = frame_bytes * 12
        if len(self.pending) > maximum_bytes:
            del self.pending[: len(self.pending) - maximum_bytes]
        self._pump()

    def _pump(self) -> None:
        """Offer complete buffered chunks without blocking emulation or dropping new PCM."""

        if self.channel is None:
            return
        chunk_bytes = SAMPLES_PER_FRAME * 2 * 2 * AUDIO_CHUNK_FRAMES
        if not self.started:
            if len(self.pending) < chunk_bytes * 2:
                return
            first = self.pygame.mixer.Sound(buffer=bytes(self.pending[:chunk_bytes]))
            second = self.pygame.mixer.Sound(
                buffer=bytes(self.pending[chunk_bytes : chunk_bytes * 2])
            )
            self.channel.play(first)
            self.channel.queue(second)
            del self.pending[: chunk_bytes * 2]
            self.started = True
            return
        if len(self.pending) < chunk_bytes:
            return
        sound = self.pygame.mixer.Sound(buffer=bytes(self.pending[:chunk_bytes]))
        if not self.channel.get_busy():
            self.channel.play(sound)
            del self.pending[:chunk_bytes]
        elif self.channel.get_queue() is None:
            self.channel.queue(sound)
            del self.pending[:chunk_bytes]


def run_window(
    board: GalaxianBoard,
    composer: FrameComposer,
    *,
    scale: int = 3,
    recording_path: Path | None = None,
) -> None:
    """Run the optional pygame display until the user closes its window or presses Escape."""

    if scale < 1:
        raise ValueError("display scale must be at least one")
    pygame = _load_pygame()
    board.enable_vblank = True
    pygame.mixer.pre_init(frequency=SAMPLE_RATE, size=-16, channels=2, buffer=512)
    pygame.init()
    try:
        from galemu.render import NATIVE_HEIGHT, NATIVE_WIDTH

        screen = pygame.display.set_mode((NATIVE_HEIGHT * scale, NATIVE_WIDTH * scale))
        pygame.display.set_caption("Galemu — Galaxian")
        board.trace_memory_writes = False
        board.events.clear()
        audio = PygameAudio.create(pygame)
        recorder = None
        if recording_path is not None:
            from galemu.recording import SessionRecorder

            recorder = SessionRecorder(recording_path)
        next_frame_deadline = perf_counter()
        report_started = next_frame_deadline
        emulated_since_report = 0
        running = True
        while running:
            for event in pygame.event.get():
                if event.type == pygame.QUIT or (
                    event.type == pygame.KEYDOWN and event.key == pygame.K_ESCAPE
                ):
                    running = False
                elif event.type in (pygame.KEYDOWN, pygame.KEYUP):
                    control = KEYBOARD_INPUTS.get(pygame.key.name(event.key))
                    if control is not None:
                        board.set_input(control, event.type == pygame.KEYDOWN)
            now = perf_counter()
            frames_due = _frames_due(now, next_frame_deadline)
            sound_frames: list[tuple[SoundEvent, ...]] = []
            frame = None
            for _ in range(frames_due):
                _advance_frame(board)
                sound_events = _sound_events(board.events)
                sound_frames.append(sound_events)
                board.events.clear()
                if recorder is not None:
                    frame = composer.compose(board)
                    recorder.write_frame(frame, sound_events)
            audio.play_frames(tuple(sound_frames))
            emulated_since_report += frames_due
            next_frame_deadline += frames_due * FRAME_DURATION
            if frame is None:
                frame = composer.compose(board)
            surface = pygame.image.frombuffer(
                _frame_to_bytes(frame), (NATIVE_WIDTH, NATIVE_HEIGHT), "RGB"
            )
            portrait = pygame.transform.rotate(surface, -90)
            screen.blit(pygame.transform.scale_by(portrait, scale), (0, 0))
            pygame.display.flip()
            now = perf_counter()
            if now - report_started >= 1:
                measured_rate = emulated_since_report / (now - report_started)
                pygame.display.set_caption(f"Galemu — Galaxian — {measured_rate:.1f} FPS")
                report_started = now
                emulated_since_report = 0
            _wait_until(next_frame_deadline)
    finally:
        if "recorder" in locals() and recorder is not None:
            recorder.close()
        pygame.quit()


def _advance_frame(board: GalaxianBoard) -> None:
    """Run ROM instructions until the vblank scheduler advances exactly one frame."""

    target_vblank = board.vblank_count + 1
    while board.vblank_count < target_vblank:
        board.step()


def _frames_due(now: float, deadline: float) -> int:
    """Return bounded hardware frames needed to catch game time up to the wall clock."""

    if now <= deadline:
        return 1
    return min(MAX_CATCH_UP_FRAMES, int((now - deadline) / FRAME_DURATION) + 1)


def _wait_until(deadline: float) -> None:
    """Wait to a high-resolution frame deadline without Windows timer quantization."""

    remaining = deadline - perf_counter()
    if remaining > 0.002:
        from time import sleep

        sleep(remaining - 0.001)
    while perf_counter() < deadline:
        pass


def _sound_events(events: list[BoardEvent]) -> tuple[SoundEvent, ...]:
    """Reconstruct typed semantic sound writes from the board's stable event trace."""

    return tuple(
        sound_event
        for event in events
        if (sound_event := decode_sound_write(event.address, event.value)) is not None
    )


def _mono_to_stereo(pcm: bytes) -> bytes:
    """Duplicate signed PCM16 mono samples into an interleaved stereo stream."""

    mono = array("h")
    mono.frombytes(pcm)
    stereo = array("h", (sample for value in mono for sample in (value, value)))
    return stereo.tobytes()


def _to_visible_stars(stars: tuple[StarDescriptor, ...]) -> tuple[StarDescriptor, ...]:
    return tuple(replace(star, y=star.y - VISIBLE_Y_START) for star in stars)


def _to_visible_sprites(
    sprites: tuple[SpriteDescriptor, ...],
) -> tuple[SpriteDescriptor, ...]:
    return tuple(replace(sprite, y=sprite.y - VISIBLE_Y_START) for sprite in sprites)


def _to_visible_bullets(
    bullets: tuple[BulletDescriptor, ...],
) -> tuple[BulletDescriptor, ...]:
    return tuple(replace(bullet, y=bullet.y - VISIBLE_Y_START) for bullet in bullets)


def _frame_to_bytes(frame: RGBRows) -> bytes:
    """Convert immutable row-major RGB tuples into a pygame RGB pixel buffer."""

    return bytes(component for row in frame for pixel in row for component in pixel)


def _load_pygame() -> Any:
    try:
        import pygame
    except ImportError as error:
        raise RuntimeError("pygame is required for --display; install galemu[display]") from error
    return pygame
