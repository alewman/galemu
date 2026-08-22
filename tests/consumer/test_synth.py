"""Tests for the deterministic, pure discrete-sound approximation."""

from struct import unpack

from galemu.devices import SoundEvent
from galemu.synth import (
    FIRE_DURATION_SAMPLES,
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


def test_fire_reacts_only_to_a_rising_gate_and_continues_between_frames() -> None:
    state, first_pcm = synthesize_frame(SoundState(), (SoundEvent("sound_fire", 1),))
    state, second_pcm = synthesize_frame(state, (SoundEvent("sound_fire", 1),))

    assert first_pcm != b"\0" * len(first_pcm)
    assert second_pcm != b"\0" * len(second_pcm)
    assert state.fire_remaining == FIRE_DURATION_SAMPLES - 2 * SAMPLES_PER_FRAME


def test_hit_and_fire_mix_deterministically_without_pcm_overflow() -> None:
    events = (SoundEvent("sound_hit", 1), SoundEvent("sound_fire", 1))

    first_state, first_pcm = synthesize_frame(SoundState(), events)
    second_state, second_pcm = synthesize_frame(SoundState(), events)

    assert (first_state, first_pcm) == (second_state, second_pcm)
    assert all(
        -32_768 <= sample <= 32_767 for sample in unpack(f"<{SAMPLES_PER_FRAME}h", first_pcm)
    )
