"""Tests for the deterministic, pure discrete-sound approximation."""

from math import sqrt
from struct import unpack

from galemu.devices import SoundEvent
from galemu.synth import (
    SAMPLE_RATE,
    SAMPLES_PER_FRAME,
    SoundState,
    synthesize_frame,
)


def test_synthesizer_emits_exactly_one_integral_audio_frame() -> None:
    state, pcm = synthesize_frame(SoundState(), ())

    assert SAMPLE_RATE == 48_000
    assert len(pcm) == SAMPLES_PER_FRAME * 2
    assert pcm == b"\0" * len(pcm)
    assert state.sample_position == SAMPLES_PER_FRAME


def test_continuous_tone_latches_persist_across_empty_frames() -> None:
    state, first_pcm = synthesize_frame(
        SoundState(),
        (SoundEvent("sound_tone_enable", 1, 0), SoundEvent("sound_volume", 1, 1)),
    )
    state, second_pcm = synthesize_frame(state, ())

    assert first_pcm != b"\0" * len(first_pcm)
    assert second_pcm != b"\0" * len(second_pcm)
    assert state.tones == (True, False, False)


def test_background_resistor_latches_are_silent_before_the_gameplay_tone_gate() -> None:
    _state, pcm = synthesize_frame(SoundState(), (SoundEvent("sound_background_resistor", 1, 0),))

    assert pcm == b"\0" * len(pcm)


def test_gameplay_tone_gate_restores_the_drone_when_volume_latches_are_clear() -> None:
    _state, pcm = synthesize_frame(
        SoundState(),
        (
            SoundEvent("sound_background_resistor", 1, 0),
            SoundEvent("sound_tone_enable", 1, 0),
        ),
    )

    assert pcm != b"\0" * len(pcm)


def test_fire_follows_its_level_gate_and_releases_with_an_rc_envelope() -> None:
    state, first_pcm = synthesize_frame(SoundState(), (SoundEvent("sound_fire", 1),))
    held_state, second_pcm = synthesize_frame(state, ())
    released_state, release_pcm = synthesize_frame(held_state, (SoundEvent("sound_fire", 0),))

    assert first_pcm != b"\0" * len(first_pcm)
    assert second_pcm != b"\0" * len(second_pcm)
    assert release_pcm != b"\0" * len(release_pcm)
    assert held_state.fire_remaining > state.fire_remaining
    assert released_state.fire_remaining < held_state.fire_remaining


def test_hit_and_fire_mix_deterministically_without_pcm_overflow() -> None:
    events = (SoundEvent("sound_hit", 1), SoundEvent("sound_fire", 1))

    first_state, first_pcm = synthesize_frame(SoundState(), events)
    second_state, second_pcm = synthesize_frame(SoundState(), events)

    assert (first_state, first_pcm) == (second_state, second_pcm)
    assert all(
        -32_768 <= sample <= 32_767 for sample in unpack(f"<{SAMPLES_PER_FRAME}h", first_pcm)
    )


def test_hit_noise_has_an_immediate_audible_attack() -> None:
    state, pcm = synthesize_frame(SoundState(), (SoundEvent("sound_hit", 1),))
    samples = unpack(f"<{SAMPLES_PER_FRAME}h", pcm)

    assert max(abs(sample) for sample in samples[: SAMPLE_RATE // 100]) > 2_000
    assert sqrt(sum(sample * sample for sample in samples) / len(samples)) > 5_000
    assert state.hit_gate is True
