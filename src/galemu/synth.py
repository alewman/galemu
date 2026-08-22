"""Pure, deterministic approximation of Galaxian's discrete 555 sound circuit."""

from __future__ import annotations

from dataclasses import dataclass
from math import sin, tau
from struct import pack

from galemu.devices import SoundEvent

# The board refresh is exactly 2,000 / 33 Hz, so 48 kHz produces integral 792-sample frames.
SAMPLE_RATE = 48_000
SAMPLES_PER_FRAME = 792
FIRE_DURATION_SAMPLES = SAMPLE_RATE // 20
HIT_DURATION_SAMPLES = SAMPLE_RATE * 3 // 25
BACKGROUND_FREQUENCIES = (110.0, 165.0, 245.0, 360.0)
TONE_MULTIPLIERS = (1.0, 1.5, 2.0)


@dataclass(frozen=True)
class SoundState:
    """Persistent latches and oscillator state for one deterministic audio stream."""

    pitch: int = 0
    background: tuple[bool, bool, bool, bool] = (False, False, False, False)
    tones: tuple[bool, bool, bool] = (False, False, False)
    volume: tuple[bool, bool] = (False, False)
    fire_gate: bool = False
    hit_gate: bool = False
    fire_remaining: int = 0
    hit_remaining: int = 0
    sample_position: int = 0
    noise_lfsr: int = 0x1ACE


def synthesize_frame(
    state: SoundState,
    events: tuple[SoundEvent, ...],
) -> tuple[SoundState, bytes]:
    """Apply one frame's semantic writes and return exactly 792 mono PCM16 samples.

    This deliberately approximates the analog circuitry rather than modeling its RC
    components. Latches persist; fire and hit react only to rising edges and continue
    across later frames. The result has no audio-device or pygame dependency.
    """

    state = _apply_events(state, events)
    samples: list[int] = []
    for frame_sample in range(SAMPLES_PER_FRAME):
        absolute_sample = state.sample_position + frame_sample
        sample = _continuous_sample(state, absolute_sample)
        if state.fire_remaining > frame_sample:
            sample += _fire_sample(state.fire_remaining - frame_sample)
        noise_lfsr = _advance_noise(state.noise_lfsr, frame_sample)
        if state.hit_remaining > frame_sample:
            sample += _hit_sample(state.hit_remaining - frame_sample, noise_lfsr)
        samples.append(_clamp_pcm(sample))

    return (
        SoundState(
            pitch=state.pitch,
            background=state.background,
            tones=state.tones,
            volume=state.volume,
            fire_gate=state.fire_gate,
            hit_gate=state.hit_gate,
            fire_remaining=max(0, state.fire_remaining - SAMPLES_PER_FRAME),
            hit_remaining=max(0, state.hit_remaining - SAMPLES_PER_FRAME),
            sample_position=state.sample_position + SAMPLES_PER_FRAME,
            noise_lfsr=_advance_noise(state.noise_lfsr, SAMPLES_PER_FRAME),
        ),
        pack(f"<{SAMPLES_PER_FRAME}h", *samples),
    )


def _apply_events(state: SoundState, events: tuple[SoundEvent, ...]) -> SoundState:
    background = list(state.background)
    tones = list(state.tones)
    volume = list(state.volume)
    pitch = state.pitch
    fire_gate = state.fire_gate
    hit_gate = state.hit_gate
    fire_remaining = state.fire_remaining
    hit_remaining = state.hit_remaining
    for event in events:
        if event.kind == "sound_pitch":
            pitch = event.value
        elif event.kind == "sound_background_resistor" and event.channel is not None:
            background[event.channel] = bool(event.value)
        elif event.kind == "sound_tone_enable" and event.channel is not None:
            tones[event.channel] = bool(event.value)
        elif event.kind == "sound_volume" and event.channel is not None:
            volume[event.channel] = bool(event.value)
        elif event.kind == "sound_fire":
            if event.value and not fire_gate:
                fire_remaining = FIRE_DURATION_SAMPLES
            fire_gate = bool(event.value)
        elif event.kind == "sound_hit":
            if event.value and not hit_gate:
                hit_remaining = HIT_DURATION_SAMPLES
            hit_gate = bool(event.value)
    return SoundState(
        pitch=pitch,
        background=tuple(background),  # type: ignore[arg-type]
        tones=tuple(tones),  # type: ignore[arg-type]
        volume=tuple(volume),  # type: ignore[arg-type]
        fire_gate=fire_gate,
        hit_gate=hit_gate,
        fire_remaining=fire_remaining,
        hit_remaining=hit_remaining,
        sample_position=state.sample_position,
        noise_lfsr=state.noise_lfsr,
    )


def _continuous_sample(state: SoundState, sample_position: int) -> float:
    volume = (1 + int(state.volume[0]) + 2 * int(state.volume[1])) / 4
    pitch_frequency = 140.0 + (255 - state.pitch) * 3.5
    frequencies = [
        frequency
        for enabled, frequency in zip(state.background, BACKGROUND_FREQUENCIES, strict=True)
        if enabled
    ]
    frequencies.extend(
        pitch_frequency * multiplier
        for enabled, multiplier in zip(state.tones, TONE_MULTIPLIERS, strict=True)
        if enabled
    )
    if not frequencies:
        return 0.0
    return (
        volume
        * 6_000
        * sum(sin(tau * frequency * sample_position / SAMPLE_RATE) for frequency in frequencies)
        / len(frequencies)
    )


def _fire_sample(remaining: int) -> float:
    progress = 1 - remaining / FIRE_DURATION_SAMPLES
    return (1 - progress) * 9_000 * sin(tau * (1_800 + 1_200 * progress) * progress)


def _hit_sample(remaining: int, noise_lfsr: int) -> float:
    return (remaining / HIT_DURATION_SAMPLES) * 10_000 * (1 if noise_lfsr & 1 else -1)


def _advance_noise(seed: int, steps: int) -> int:
    for _ in range(steps):
        seed = (seed >> 1) ^ (0xB400 if seed & 1 else 0)
    return seed


def _clamp_pcm(value: float) -> int:
    return max(-32_768, min(32_767, round(value)))
