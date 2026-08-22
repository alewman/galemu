"""Thin optional pygame presentation adapter over Galemu's pure frame transforms."""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
from typing import TYPE_CHECKING, Any

from galemu.devices import SoundEvent, decode_sound_write
from galemu.render import RGBRows, compose_frame
from galemu.roms import load_graphics_rom, load_palette_prom
from galemu.synth import SAMPLE_RATE, SoundState, synthesize_frame
from galemu.video import (
    PixelRows,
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
KEYBOARD_INPUTS = {
    "left": "player_1_left",
    "right": "player_1_right",
    "space": "player_1_fire",
    "1": "start_1",
    "2": "start_2",
    "5": "coin_1",
}


@dataclass(frozen=True)
class FrameComposer:
    """Predecoded immutable assets used to compose a board video-memory snapshot."""

    palette: tuple[tuple[int, int, int], ...]
    tiles: tuple[PixelRows, ...]
    sprites: tuple[PixelRows, ...]
    starfield: tuple[StarDescriptor, ...]
    star_palette: tuple[tuple[int, int, int], ...]

    @classmethod
    def from_rom_directory(cls, rom_directory: Path) -> FrameComposer:
        """Load and decode every non-program visual asset after manifest validation."""

        graphics = load_graphics_rom(rom_directory)
        return cls(
            palette=decode_palette_prom(load_palette_prom(rom_directory)),
            tiles=decode_tiles(graphics),
            sprites=decode_sprites(graphics),
            starfield=build_starfield(),
            star_palette=build_star_palette(),
        )

    def compose(self, board: GalaxianBoard) -> RGBRows:
        """Produce the current native RGB frame from one board state."""

        object_ram = bytes(board.object_ram)
        stars = (
            scroll_starfield(self.starfield, board.vblank_count) if board.starfield_enabled else ()
        )
        return compose_frame(
            compose_tilemap(bytes(board.video_ram), object_ram[:0x40], self.tiles),
            self.palette,
            stars=stars,
            star_palette=self.star_palette,
            sprites=decode_sprite_descriptors(object_ram[0x40:0x60], self.sprites),
            bullets=decode_bullet_descriptors(object_ram[0x60:0x80]),
            flip_x=board.flip_x,
            flip_y=board.flip_y,
        )


@dataclass
class PygameAudio:
    """Best-effort pygame audio sink; failure never prevents video execution."""

    pygame: Any
    state: SoundState = field(default_factory=SoundState)
    channel: Any | None = None

    @classmethod
    def create(cls, pygame: Any) -> PygameAudio:
        """Initialize a mono PCM channel when an audio device is available."""

        try:
            pygame.mixer.init(frequency=SAMPLE_RATE, size=-16, channels=1, buffer=792)
            return cls(pygame, channel=pygame.mixer.Channel(0))
        except pygame.error:
            return cls(pygame)

    def play_frame(self, events: tuple[SoundEvent, ...]) -> None:
        """Advance sound state for one board frame and queue its synthesized PCM."""

        self.state, pcm = synthesize_frame(self.state, events)
        if self.channel is None:
            return
        sound = self.pygame.mixer.Sound(buffer=pcm)
        if not self.channel.get_busy():
            self.channel.play(sound)
        elif self.channel.get_queue() is None:
            self.channel.queue(sound)


def run_window(board: GalaxianBoard, composer: FrameComposer, *, scale: int = 3) -> None:
    """Run the optional pygame display until the user closes its window or presses Escape."""

    if scale < 1:
        raise ValueError("display scale must be at least one")
    pygame = _load_pygame()
    board.enable_vblank = True
    pygame.init()
    try:
        from galemu.render import NATIVE_HEIGHT, NATIVE_WIDTH

        screen = pygame.display.set_mode((NATIVE_HEIGHT * scale, NATIVE_WIDTH * scale))
        pygame.display.set_caption("Galemu — Galaxian")
        clock = pygame.time.Clock()
        audio = PygameAudio.create(pygame)
        event_index = 0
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
            _advance_frame(board)
            audio.play_frame(_sound_events(board.events[event_index:]))
            event_index = len(board.events)
            surface = pygame.image.frombuffer(
                _frame_to_bytes(composer.compose(board)), (NATIVE_WIDTH, NATIVE_HEIGHT), "RGB"
            )
            portrait = pygame.transform.rotate(surface, -90)
            screen.blit(pygame.transform.scale_by(portrait, scale), (0, 0))
            pygame.display.flip()
            clock.tick(FRAME_RATE)
    finally:
        pygame.quit()


def _advance_frame(board: GalaxianBoard) -> None:
    """Run ROM instructions until the vblank scheduler advances exactly one frame."""

    target_vblank = board.vblank_count + 1
    while board.vblank_count < target_vblank:
        board.step()


def _sound_events(events: list[BoardEvent]) -> tuple[SoundEvent, ...]:
    """Reconstruct typed semantic sound writes from the board's stable event trace."""

    return tuple(
        sound_event
        for event in events
        if (sound_event := decode_sound_write(event.address, event.value)) is not None
    )


def _frame_to_bytes(frame: RGBRows) -> bytes:
    """Convert immutable row-major RGB tuples into a pygame RGB pixel buffer."""

    return bytes(component for row in frame for pixel in row for component in pixel)


def _load_pygame() -> Any:
    try:
        import pygame
    except ImportError as error:
        raise RuntimeError("pygame is required for --display; install galemu[display]") from error
    return pygame
