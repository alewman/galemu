# SPDX-License-Identifier: MIT
"""Pure input and discrete-sound routing for the Galaxian parent board."""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class InputRoute:
    """One active-high control connected to a CPU-visible input-port bit."""

    port: int
    mask: int


@dataclass(frozen=True)
class SoundEvent:
    """One semantically decoded write to Galaxian's discrete sound circuit."""

    kind: str
    value: int
    channel: int | None = None


# Derived from MAME's verified parent `galaxian` input-port definition.
INPUT_ROUTES: dict[str, InputRoute] = {
    "coin_1": InputRoute(0, 0x01),
    "coin_2": InputRoute(0, 0x02),
    "player_1_left": InputRoute(0, 0x04),
    "player_1_right": InputRoute(0, 0x08),
    "player_1_fire": InputRoute(0, 0x10),
    "service_mode": InputRoute(0, 0x40),
    "service_1": InputRoute(0, 0x80),
    "start_1": InputRoute(1, 0x01),
    "start_2": InputRoute(1, 0x02),
    "player_2_left": InputRoute(1, 0x04),
    "player_2_right": InputRoute(1, 0x08),
    "player_2_fire": InputRoute(1, 0x10),
}


def route_input(ports: tuple[int, int, int], control: str, pressed: bool) -> tuple[int, int, int]:
    """Return port bytes after applying one active-high cabinet control.

    DIP-switch bits are preserved because routes only cover momentary controls.
    """

    if len(ports) != 3 or any(not 0 <= value <= 0xFF for value in ports):
        raise ValueError("ports must contain exactly three byte values")
    try:
        route = INPUT_ROUTES[control]
    except KeyError as error:
        raise ValueError(f"unknown Galaxian control: {control}") from error

    updated = list(ports)
    if pressed:
        updated[route.port] |= route.mask
    else:
        updated[route.port] &= ~route.mask
    return tuple(updated)  # type: ignore[return-value]


def decode_sound_write(address: int, value: int) -> SoundEvent | None:
    """Decode a CPU write into the discrete circuit's observable semantic event."""

    if not 0 <= address <= 0xFFFF:
        raise ValueError("address must be a 16-bit value")
    if not 0 <= value <= 0xFF:
        raise ValueError("value must be a byte")

    if address & 0xF800 == 0x7800:
        return SoundEvent("sound_pitch", value)

    canonical = address & 0xF807
    if 0x6004 <= canonical <= 0x6007:
        return SoundEvent("sound_background_resistor", value & 1, canonical - 0x6004)
    if 0x6800 <= canonical <= 0x6802:
        return SoundEvent("sound_tone_enable", value & 1, canonical - 0x6800)
    if canonical == 0x6803:
        return SoundEvent("sound_hit", value & 1)
    if canonical == 0x6804:
        return SoundEvent("sound_unused", value & 1)
    if canonical == 0x6805:
        return SoundEvent("sound_fire", value & 1)
    if 0x6806 <= canonical <= 0x6807:
        return SoundEvent("sound_volume", value & 1, canonical - 0x6806)
    return None
