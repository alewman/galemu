# SPDX-License-Identifier: MIT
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

# Discrete-board voltages: latches drive TTL-level (4 V) signals into 5 V 555
# stages, and every RCDISC5-style diode charge path loses about 0.5 V.
TTL_HIGH = 4.0
SUPPLY_555 = 5.0
DIODE_PEAK = TTL_HIGH - 0.5

# Background drone: the four 9M latches form a resistor DAC (1 M / 470 k /
# 220 k / 100 k against a 15 k bias to 4.4 V and 330 k to ground) that sets
# the charge current of a constant-current 555 (R21 100 kOhm, C15 1 uF). Its
# capacitor ramp - a rising sawtooth between the 555 thresholds - is scaled
# by the op-amp stage (x R33/(R31||R32||R33), offset -5*R33/R31) into the
# shared control voltage of the three FS 555 tone generators. Rising control
# voltage lengthens a 555's charge phase, so every LFO cycle glides each tone
# DOWN its logarithmic curve and snaps back up: the descending warble.
BG_DAC_BIT_SIEMENS = (1 / 1_000_000, 1 / 470_000, 1 / 220_000, 1 / 100_000)
BG_DAC_BIAS_SIEMENS = 1 / 15_000
BG_DAC_GROUND_SIEMENS = 1 / 330_000
BG_DAC_BIAS_VOLTS = 4.4
BG_LFO_JUNCTION_VOLTS = 0.7
BG_LFO_CURRENT_OHMS = 100_000
BG_LFO_RAMP_VOLTS = SUPPLY_555 / 3
BG_LFO_CAPACITOR_FARADS = 1e-6
BG_CONTROL_GAIN = 10_000 / (1 / (1 / 47_000 + 1 / 47_000 + 1 / 10_000))
BG_CONTROL_FLOOR = BG_CONTROL_GAIN * SUPPLY_555 / 3 - SUPPLY_555 * 10_000 / 47_000
BG_CONTROL_SPAN = BG_CONTROL_GAIN * SUPPLY_555 / 3
# FS1/FS2/FS3 charge through (R1+R2)*C and discharge through R2*C*ln2:
# 100k+470k, 100k+330k, 100k+220k, all with 0.01 uF.
BG_TONE_CHARGE_RC = (5.7e-3, 4.3e-3, 3.2e-3)
BG_TONE_DISCHARGE_SECONDS = (log(2) * 4.7e-3, log(2) * 3.3e-3, log(2) * 2.2e-3)
BG_TONE_LEVEL = 3_400
# The three tone outputs mix through equal 10 k branches with a 0.1 uF node
# capacitor: a one-pole lowpass at 1/(2*pi*(10k/3)*0.1uF) ~ 478 Hz that
# mellows the pulse trains the way the real board does.
BG_MIX_LPF_ALPHA = 1 - exp(-2 * pi * 477.5 / SAMPLE_RATE)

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
    background_lowpass: float = 0.0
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
    background_lowpass = state.background_lowpass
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

    lfo_rate = _lfo_rate(state.background)
    fire_sweep_target = 0.0 if state.fire_gate else TTL_HIGH

    for _ in range(SAMPLES_PER_FRAME):
        # Background drone: the sawtooth ramp raises the shared control
        # voltage, each tone glides down its 555 curve with widening duty,
        # and the phase wrap is the hardware's instant capacitor reset.
        lfo_phase = (lfo_phase + lfo_rate / SAMPLE_RATE) % 1.0
        control = BG_CONTROL_FLOOR + BG_CONTROL_SPAN * lfo_phase
        tone_log = log((SUPPLY_555 - control / 2) / (SUPPLY_555 - control))
        tone_mix = 0.0
        sample = 0.0

        for channel, enabled in enumerate(state.tones):
            charge_seconds = BG_TONE_CHARGE_RC[channel] * tone_log
            period_seconds = charge_seconds + BG_TONE_DISCHARGE_SECONDS[channel]
            tone_phases[channel] = (tone_phases[channel] + 1 / (period_seconds * SAMPLE_RATE)) % 1.0
            if enabled:
                duty = charge_seconds / period_seconds
                centered = 1.0 - duty if tone_phases[channel] < duty else -duty
                tone_mix += BG_TONE_LEVEL * centered
        background_lowpass += (tone_mix - background_lowpass) * BG_MIX_LPF_ALPHA
        sample += background_lowpass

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
        background_lowpass=background_lowpass,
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
    """Mix divider bits with conductance-proportional weights.

    Bits 0 and 2 always reach the mixer through 33 k and 22 k; VOL1 switches a
    10 k branch onto bit 2 and VOL2 a 15 k branch onto bit 3.
    """

    signal = 1_000 if counter & 0x01 else -1_000
    signal += 1_500 if counter & 0x04 else -1_500
    if volume[0]:
        signal += 3_300 if counter & 0x04 else -3_300
    if volume[1]:
        signal += 2_200 if counter & 0x08 else -2_200
    return signal


def _lfo_rate(background: tuple[bool, bool, bool, bool]) -> float:
    """Convert the four DAC latches into the constant-current 555 ramp rate in Hz."""

    source = BG_DAC_BIAS_VOLTS * BG_DAC_BIAS_SIEMENS
    total = BG_DAC_BIAS_SIEMENS + BG_DAC_GROUND_SIEMENS
    for conductance, enabled in zip(BG_DAC_BIT_SIEMENS, background, strict=True):
        total += conductance
        if enabled:
            source += TTL_HIGH * conductance
    dac_volts = source / total
    ramp_amps = (SUPPLY_555 - dac_volts - BG_LFO_JUNCTION_VOLTS) / BG_LFO_CURRENT_OHMS
    return ramp_amps / (BG_LFO_CAPACITOR_FARADS * BG_LFO_RAMP_VOLTS)


def _advance_noise(seed: int) -> int:
    """Step the 17-bit XNOR LFSR; the all-ones state would lock up and must never be seeded."""

    feedback = ((seed >> 4) ^ (seed >> 16) ^ 1) & 1
    return ((seed << 1) | feedback) & 0x1FFFF


def _clamp_pcm(value: float) -> int:
    return max(-32_768, min(32_767, round(value)))
