"""Deterministic signal-level approximation of Galaxian's discrete sound board."""

from __future__ import annotations

from dataclasses import dataclass, replace
from math import exp, log, pi
from struct import pack

from galemu.devices import SoundEvent

SAMPLE_RATE = 48_000
SAMPLES_PER_FRAME = 792
PITCH_CLOCK = 1_536_000
NOISE_CLOCK = 7_920
FS_FREQUENCY_RANGES = ((121.0, 239.0), (165.0, 334.0), (231.0, 488.0))

# Discrete-board voltages: latches drive TTL-level (4 V) signals into 5 V 555
# stages, and every RCDISC5-style diode charge path loses about 0.5 V.
TTL_HIGH = 4.0
SUPPLY_555 = 5.0
DIODE_PEAK = TTL_HIGH - 0.5

# FIRE: latching FIRE discharges the R47/C28 (2.2 kOhm * 47 uF, ~103 ms)
# control-voltage store; the 555 at 9V (R44 10 kOhm, R45 22 kOhm, C27 0.01 uF)
# then sweeps upward from roughly 2.4 kHz toward its ~6.5 kHz ceiling, with
# the sampled noise line frequency-modulating the control pin through the
# R46/R48 (10 kOhm / 2.2 kOhm) divider. The output stage charges instantly
# through a diode and decays through R41/C25 (100 kOhm * 1 uF) after release,
# and the final mixer couples the branch through C26/R43 (0.01 uF * 2.2 kOhm).
FIRE_CHARGE_RC = (10_000 + 22_000) * 0.01e-6
FIRE_DISCHARGE_SECONDS = log(2) * 22_000 * 0.01e-6
FIRE_SWEEP_ALPHA = 1 - exp(-1 / (SAMPLE_RATE * 2_200 * 47e-6))
FIRE_CONTROL_SWEEP_WEIGHT = 10_000 / (10_000 + 2_200)
FIRE_CONTROL_NOISE_VOLTS = TTL_HIGH * 2_200 / (10_000 + 2_200)
FIRE_RELEASE_DECAY = exp(-1 / (SAMPLE_RATE * 100_000 * 1e-6))
FIRE_COUPLING_ALPHA = 2.2e-5 / (2.2e-5 + 1 / SAMPLE_RATE)
FIRE_MIX_GAIN = 3_000

# HIT: the sampled noise line is the *switch* of an RCDISC5 stage whose input
# is the 4 V HIT latch, so full-amplitude noise reaches the ~168 Hz op-amp
# bandpass while the latch is high and the stored level then decays through
# R35+R36/C21 (172 kOhm * 2.2 uF, ~378 ms) for the explosion tail. The final
# mixer's HIT branch (1.32 kOhm) is its lowest-impedance input, so the
# explosion dominates everything else.
HIT_RELEASE_DECAY = exp(-1 / (SAMPLE_RATE * 172_000 * 2.2e-6))
HIT_FILTER_GAIN = 2 * pi * 168.0 / SAMPLE_RATE
HIT_FILTER_DAMPING = 0.404
HIT_MIX_GAIN = 7_000


@dataclass(frozen=True)
class SoundState:
    """Persistent latches, phases, and filter state for one audio stream."""

    pitch: int = 0xFF
    background: tuple[bool, bool, bool, bool] = (False, False, False, False)
    tones: tuple[bool, bool, bool] = (False, False, False)
    volume: tuple[bool, bool] = (False, False)
    fire_gate: bool = False
    hit_gate: bool = False
    sample_position: int = 0
    # All-ones is the XNOR-feedback lockup state; MAME resets this LFSR to 0.
    noise_lfsr: int = 0
    noise_phase: float = 0.0
    lfo_phase: float = 0.0
    tone_phases: tuple[float, float, float] = (0.0, 0.0, 0.0)
    pitch_phase: float = 0.0
    divider_count: int = 0
    fire_sweep: float = TTL_HIGH
    fire_phase: float = 0.0
    fire_charge: float = 0.0
    fire_coupling_in: float = 0.0
    fire_coupling_out: float = 0.0
    hit_charge: float = 0.0
    hit_lowpass: float = 0.0
    hit_bandpass: float = 0.0


def synthesize_frame(
    state: SoundState,
    events: tuple[SoundEvent, ...],
) -> tuple[SoundState, bytes]:
    """Apply one frame's latch writes and synthesize exactly 792 PCM16 samples."""

    state = _apply_events(state, events)
    tone_phases = list(state.tone_phases)
    lfo_phase = state.lfo_phase
    pitch_phase = state.pitch_phase
    divider_count = state.divider_count
    noise_phase = state.noise_phase
    noise_lfsr = state.noise_lfsr
    fire_sweep = state.fire_sweep
    fire_phase = state.fire_phase
    fire_charge = state.fire_charge
    fire_coupling_in = state.fire_coupling_in
    fire_coupling_out = state.fire_coupling_out
    hit_charge = state.hit_charge
    hit_lowpass = state.hit_lowpass
    hit_bandpass = state.hit_bandpass
    samples: list[int] = []

    latch = sum(int(enabled) << bit for bit, enabled in enumerate(state.background))
    lfo_frequency = 5.7 - 4.9 * latch / 15
    fire_sweep_target = 0.0 if state.fire_gate else TTL_HIGH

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
        noise_high = bool(noise_lfsr & 1)

        # FIRE: the 555 control voltage falls while the latch is held (higher
        # frequency) and the sampled noise keeps jittering it, giving the
        # rising, raspy missile swoop.
        fire_sweep += (fire_sweep_target - fire_sweep) * FIRE_SWEEP_ALPHA
        control = FIRE_CONTROL_SWEEP_WEIGHT * fire_sweep
        if noise_high:
            control += FIRE_CONTROL_NOISE_VOLTS
        charge_seconds = FIRE_CHARGE_RC * log((SUPPLY_555 - control / 2) / (SUPPLY_555 - control))
        period_seconds = charge_seconds + FIRE_DISCHARGE_SECONDS
        # Near the sweep's ~6.5 kHz ceiling the 555 high pulse is shorter than
        # one 48 kHz sample, so integrate the high-window coverage of each
        # sample instead of point-sampling it.
        phase_step = 1 / (period_seconds * SAMPLE_RATE)
        duty = charge_seconds / period_seconds
        next_phase = fire_phase + phase_step
        if next_phase < 1.0:
            high_span = max(0.0, min(next_phase, duty) - fire_phase)
        else:
            next_phase -= 1.0
            high_span = max(0.0, duty - fire_phase) + min(next_phase, duty)
        fire_phase = next_phase
        fire_charge = DIODE_PEAK if state.fire_gate else fire_charge * FIRE_RELEASE_DECAY
        fire_level = fire_charge * high_span / phase_step
        fire_coupling_out = FIRE_COUPLING_ALPHA * (
            fire_coupling_out + fire_level - fire_coupling_in
        )
        fire_coupling_in = fire_level
        sample += fire_coupling_out * FIRE_MIX_GAIN

        # HIT: noise switches the diode-charged store, so the bandpass hears
        # full-amplitude noise while the latch is high and a ~378 ms decaying
        # noise tail after release.
        hit_charge = DIODE_PEAK if state.hit_gate else hit_charge * HIT_RELEASE_DECAY
        hit_level = hit_charge if noise_high else 0.0
        hit_lowpass += HIT_FILTER_GAIN * hit_bandpass
        hit_bandpass += HIT_FILTER_GAIN * (
            hit_level - hit_lowpass - HIT_FILTER_DAMPING * hit_bandpass
        )
        sample += hit_bandpass * HIT_MIX_GAIN
        samples.append(_clamp_pcm(sample))

    next_state = replace(
        state,
        sample_position=state.sample_position + SAMPLES_PER_FRAME,
        noise_lfsr=noise_lfsr,
        noise_phase=noise_phase,
        lfo_phase=lfo_phase,
        tone_phases=tuple(tone_phases),  # type: ignore[arg-type]
        pitch_phase=pitch_phase,
        divider_count=divider_count,
        fire_sweep=fire_sweep,
        fire_phase=fire_phase,
        fire_charge=fire_charge,
        fire_coupling_in=fire_coupling_in,
        fire_coupling_out=fire_coupling_out,
        hit_charge=hit_charge,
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
    """Step the 17-bit XNOR LFSR; the all-ones state would lock up and must never be seeded."""

    feedback = ((seed >> 4) ^ (seed >> 16) ^ 1) & 1
    return ((seed << 1) | feedback) & 0x1FFFF


def _clamp_pcm(value: float) -> int:
    return max(-32_768, min(32_767, round(value)))
