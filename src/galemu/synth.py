"""Deterministic signal-level approximation of Galaxian's discrete sound board."""

from __future__ import annotations

from dataclasses import dataclass, replace
from math import exp, pi
from struct import pack

from galemu.devices import SoundEvent

SAMPLE_RATE = 48_000
SAMPLES_PER_FRAME = 792
PITCH_CLOCK = 1_536_000
NOISE_CLOCK = 7_920
FIRE_DURATION_SAMPLES = SAMPLE_RATE // 10
HIT_DURATION_SAMPLES = round(SAMPLE_RATE * 0.3784)
FS_FREQUENCY_RANGES = ((121.0, 239.0), (165.0, 334.0), (231.0, 488.0))
HIT_MIX_GAIN = 24_000


@dataclass(frozen=True)
class SoundState:
    """Persistent latches, phases, and filter state for one audio stream."""

    pitch: int = 0xFF
    background: tuple[bool, bool, bool, bool] = (False, False, False, False)
    tones: tuple[bool, bool, bool] = (False, False, False)
    volume: tuple[bool, bool] = (False, False)
    fire_gate: bool = False
    hit_gate: bool = False
    fire_remaining: int = 0
    hit_remaining: int = 0
    sample_position: int = 0
    noise_lfsr: int = 0x1FFFF
    noise_phase: float = 0.0
    lfo_phase: float = 0.0
    tone_phases: tuple[float, float, float] = (0.0, 0.0, 0.0)
    fire_phase: float = 0.0
    pitch_phase: float = 0.0
    divider_count: int = 0
    fire_envelope: float = 0.0
    hit_envelope: float = 0.0
    hit_lowpass: float = 0.0
    hit_bandpass: float = 0.0


def synthesize_frame(
    state: SoundState,
    events: tuple[SoundEvent, ...],
) -> tuple[SoundState, bytes]:
    """Apply one frame's latch writes and synthesize exactly 792 PCM16 samples."""

    state = _apply_events(state, events)
    tone_phases = list(state.tone_phases)
    fire_phase = state.fire_phase
    lfo_phase = state.lfo_phase
    pitch_phase = state.pitch_phase
    divider_count = state.divider_count
    noise_phase = state.noise_phase
    noise_lfsr = state.noise_lfsr
    fire_envelope = state.fire_envelope
    hit_envelope = state.hit_envelope
    hit_lowpass = state.hit_lowpass
    hit_bandpass = state.hit_bandpass
    samples: list[int] = []

    latch = sum(int(enabled) << bit for bit, enabled in enumerate(state.background))
    lfo_frequency = 5.7 - 4.9 * latch / 15
    fire_alpha = 1 - exp(-1 / (SAMPLE_RATE * 0.10))
    hit_decay = exp(-1 / (SAMPLE_RATE * 0.3784))
    hit_filter_gain = 2 * pi * 168.0 / SAMPLE_RATE

    for _ in range(SAMPLES_PER_FRAME):
        lfo_phase = (lfo_phase + lfo_frequency / SAMPLE_RATE) % 1.0
        sweep = 1.0 - abs(2.0 * lfo_phase - 1.0)
        sample = 0.0

        for channel, enabled in enumerate(state.tones):
            low, high = FS_FREQUENCY_RANGES[channel]
            frequency = low + (high - low) * sweep
            tone_phases[channel] = (tone_phases[channel] + frequency / SAMPLE_RATE) % 1.0
            if enabled:
                sample += 1_900 if tone_phases[channel] < 0.58 else -1_900

        if state.pitch != 0xFF:
            pitch_phase += PITCH_CLOCK / ((256 - state.pitch) * SAMPLE_RATE)
            advances = int(pitch_phase)
            if advances:
                divider_count = (divider_count + advances) & 0x0F
                pitch_phase -= advances
            sample += _pitch_mixer(divider_count, state.volume)

        noise_phase += NOISE_CLOCK / SAMPLE_RATE
        if noise_phase >= 1.0:
            steps = int(noise_phase)
            noise_phase -= steps
            for _step in range(steps):
                noise_lfsr = _advance_noise(noise_lfsr)
        noise = 1.0 if noise_lfsr & 1 else -1.0

        fire_target = 1.0 if state.fire_gate else 0.0
        fire_envelope += (fire_target - fire_envelope) * fire_alpha
        fire_frequency = 650.0 + 1_900.0 * fire_envelope
        fire_phase = (fire_phase + fire_frequency / SAMPLE_RATE) % 1.0
        if fire_envelope > 0.0001:
            sample += fire_envelope * (3_600 if fire_phase < 0.5 else -3_600)
            sample += fire_envelope * noise * 900

        # MAME's RCDISC5 charges immediately on a high sampled-noise pulse and
        # decays through 172k/2.2uF. HIT gates that already-shaped signal; it
        # does not slowly fade the entire explosion in.
        hit_input = 1.0 if noise > 0 else 0.0
        if hit_input > hit_envelope:
            hit_envelope = hit_input
        else:
            hit_envelope *= hit_decay
        filtered_hit = hit_envelope if state.hit_gate else 0.0
        hit_lowpass += hit_filter_gain * hit_bandpass
        hit_bandpass += hit_filter_gain * (filtered_hit - hit_lowpass - 0.404 * hit_bandpass)
        sample += hit_bandpass * HIT_MIX_GAIN
        samples.append(_clamp_pcm(sample))

    next_state = replace(
        state,
        fire_remaining=round(fire_envelope * FIRE_DURATION_SAMPLES),
        hit_remaining=round(hit_envelope * HIT_DURATION_SAMPLES),
        sample_position=state.sample_position + SAMPLES_PER_FRAME,
        noise_lfsr=noise_lfsr,
        noise_phase=noise_phase,
        lfo_phase=lfo_phase,
        tone_phases=tuple(tone_phases),  # type: ignore[arg-type]
        fire_phase=fire_phase,
        pitch_phase=pitch_phase,
        divider_count=divider_count,
        fire_envelope=fire_envelope,
        hit_envelope=hit_envelope,
        hit_lowpass=hit_lowpass,
        hit_bandpass=hit_bandpass,
    )
    return next_state, pack(f"<{SAMPLES_PER_FRAME}h", *samples)


def _apply_events(state: SoundState, events: tuple[SoundEvent, ...]) -> SoundState:
    background = list(state.background)
    tones = list(state.tones)
    volume = list(state.volume)
    pitch = state.pitch
    fire_gate = state.fire_gate
    hit_gate = state.hit_gate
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
            fire_gate = bool(event.value)
        elif event.kind == "sound_hit":
            hit_gate = bool(event.value)
    return replace(
        state,
        pitch=pitch,
        background=tuple(background),  # type: ignore[arg-type]
        tones=tuple(tones),  # type: ignore[arg-type]
        volume=tuple(volume),  # type: ignore[arg-type]
        fire_gate=fire_gate,
        hit_gate=hit_gate,
    )


def _pitch_mixer(counter: int, volume: tuple[bool, bool]) -> float:
    """Mix divider bits through the board's fixed and switched resistor branches."""

    signal = 1_000 if counter & 0x01 else -1_000
    signal += 1_500 if counter & 0x04 else -1_500
    if volume[0]:
        signal += 2_700 if counter & 0x04 else -2_700
    if volume[1]:
        signal += 1_800 if counter & 0x08 else -1_800
    return signal


def _advance_noise(seed: int) -> int:
    feedback = ((seed >> 4) ^ (seed >> 16) ^ 1) & 1
    return ((seed << 1) | feedback) & 0x1FFFF


def _clamp_pcm(value: float) -> int:
    return max(-32_768, min(32_767, round(value)))
