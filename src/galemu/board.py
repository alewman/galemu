# SPDX-License-Identifier: MIT
"""Headless, deterministic Galaxian board model for the verified program ROMs."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Any

from z80_python import Z80CPU

from galemu.devices import decode_sound_write, route_input
from galemu.roms import load_program_roms

CPU_T_STATES_PER_FRAME = 50_688
VBLANK_START_T_STATES = 43_008


@dataclass(frozen=True)
class BoardEvent:
    """One mapped write observed while the board executes or is inspected."""

    instruction: int
    t_states_before: int
    pc: int
    kind: str
    address: int
    value: int

    def as_dict(self) -> dict[str, int | str]:
        """Return the stable data representation used by trace serializers."""

        return {
            "instruction": self.instruction,
            "t_states_before": self.t_states_before,
            "pc": self.pc,
            "kind": self.kind,
            "address": self.address,
            "value": self.value,
        }


@dataclass(frozen=True)
class BoardSnapshot:
    """Immutable, named board state suitable for deterministic golden evidence."""

    instruction_count: int
    t_states: int
    registers: tuple[tuple[str, int], ...]
    inputs: tuple[int, int, int]
    irq_enabled: bool
    starfield_enabled: bool
    flip_x: bool
    flip_y: bool
    vblank_count: int
    interrupt_accept_count: int
    work_ram: bytes
    video_ram: bytes
    object_ram: bytes

    def as_dict(self) -> dict[str, Any]:
        """Return a JSON-ready representation without mutable board references."""

        return {
            "instruction_count": self.instruction_count,
            "t_states": self.t_states,
            "registers": dict(self.registers),
            "inputs": self.inputs,
            "irq_enabled": self.irq_enabled,
            "starfield_enabled": self.starfield_enabled,
            "flip_x": self.flip_x,
            "flip_y": self.flip_y,
            "vblank_count": self.vblank_count,
            "interrupt_accept_count": self.interrupt_accept_count,
            "work_ram": self.work_ram.hex(),
            "video_ram": self.video_ram.hex(),
            "object_ram": self.object_ram.hex(),
        }


@dataclass
class InputPorts:
    """CPU-visible Galaxian inputs using the documented active-high polarity."""

    # MAME's verified `galaxian` input definition: idle controls, upright
    # cabinet, 1C/1C coinage, 7,000-point bonus, and three lives.
    in0: int = 0x00
    in1: int = 0x00
    in2: int = 0x04

    def as_tuple(self) -> tuple[int, int, int]:
        """Return the port bytes in their CPU-visible order."""

        return self.in0, self.in1, self.in2


class GalaxianBoard(Z80CPU):
    """Deterministic Galaxian host: ROM, RAM, I/O, and optional vblank scheduling."""

    def __init__(
        self,
        program_rom: bytes,
        *,
        enable_vblank: bool = False,
        input_trace_limit: int = 0,
        trace_memory_writes: bool = True,
    ) -> None:
        if len(program_rom) != 0x2800:
            raise ValueError(
                f"expected a 0x2800-byte program ROM image, got 0x{len(program_rom):x}"
            )
        if input_trace_limit < 0:
            raise ValueError("input_trace_limit must be non-negative")

        super().__init__()
        self.program_rom = bytes(program_rom)
        self.work_ram = bytearray(0x400)
        self.video_ram = bytearray(0x400)
        self.object_ram = bytearray(0x100)
        self.inputs = InputPorts()
        self.events: list[BoardEvent] = []
        self.input_read_events: list[BoardEvent] = []
        self.input_trace_limit = input_trace_limit
        self.trace_memory_writes = trace_memory_writes
        self.instruction_count = 0
        self.t_states = 0
        self.irq_enabled = False
        self.starfield_enabled = False
        self.flip_x = False
        self.flip_y = False
        self.enable_vblank = enable_vblank
        self.vblank_count = 0
        self.interrupt_accept_count = 0
        self._next_vblank_t_states = VBLANK_START_T_STATES

    @classmethod
    def from_rom_source(
        cls,
        rom_source: Path,
        *,
        enable_vblank: bool = False,
        input_trace_limit: int = 0,
    ) -> GalaxianBoard:
        """Build a board from a directory or ZIP after manifest validation."""

        return cls(
            load_program_roms(rom_source),
            enable_vblank=enable_vblank,
            input_trace_limit=input_trace_limit,
        )

    @classmethod
    def from_rom_directory(
        cls,
        rom_directory: Path,
        *,
        enable_vblank: bool = False,
        input_trace_limit: int = 0,
    ) -> GalaxianBoard:
        """Compatibility alias for callers that supply an extracted ROM directory."""

        return cls.from_rom_source(
            rom_directory,
            enable_vblank=enable_vblank,
            input_trace_limit=input_trace_limit,
        )

    def step(self) -> int:
        """Execute one instruction and advance the board's deterministic counters."""

        nmi_was_pending = self.non_maskable_interrupt_pending
        elapsed_t_states = super().step()
        nmi_accepted = nmi_was_pending and not self.non_maskable_interrupt_pending
        if nmi_accepted:
            self.interrupt_accept_count += 1
            self._record_boundary("nmi_accept", self.pc, elapsed_t_states)
        else:
            self.instruction_count += 1
        self.t_states += elapsed_t_states
        if self.enable_vblank:
            self._advance_vblank_scheduler()
        return elapsed_t_states

    def read_byte(self, addr: int) -> int:
        addr &= 0xFFFF
        if addr < 0x2800:
            return self.program_rom[addr]
        if addr < 0x4000:
            return 0xFF
        if 0x4000 <= addr < 0x4800:
            return self.work_ram[addr & 0x03FF]
        if 0x5000 <= addr < 0x5800:
            return self.video_ram[addr & 0x03FF]
        if 0x5800 <= addr < 0x6000:
            return self.object_ram[addr & 0x00FF]
        if 0x6000 <= addr < 0x6800:
            return self._read_input(addr, self.inputs.in0)
        if 0x6800 <= addr < 0x7000:
            return self._read_input(addr, self.inputs.in1)
        if 0x7000 <= addr < 0x7800:
            return self._read_input(addr, self.inputs.in2)
        return 0xFF

    def peek_byte(self, addr: int) -> int:
        """Inspect mapped memory without producing device-read diagnostics.

        Debuggers and disassemblers must use this method instead of ``read_byte``.
        It returns the same current byte values while leaving events, counters,
        interrupt requests, and device state unchanged.
        """

        addr &= 0xFFFF
        if addr < 0x2800:
            return self.program_rom[addr]
        if addr < 0x4000:
            return 0xFF
        if 0x4000 <= addr < 0x4800:
            return self.work_ram[addr & 0x03FF]
        if 0x5000 <= addr < 0x5800:
            return self.video_ram[addr & 0x03FF]
        if 0x5800 <= addr < 0x6000:
            return self.object_ram[addr & 0x00FF]
        if 0x6000 <= addr < 0x6800:
            return self.inputs.in0
        if 0x6800 <= addr < 0x7000:
            return self.inputs.in1
        if 0x7000 <= addr < 0x7800:
            return self.inputs.in2
        return 0xFF

    def write_byte(self, addr: int, value: int) -> None:
        addr &= 0xFFFF
        value &= 0xFF
        if 0x4000 <= addr < 0x4800:
            self.work_ram[addr & 0x03FF] = value
            if self.trace_memory_writes:
                self._record("work_ram", addr, value)
        elif 0x5000 <= addr < 0x5800:
            self.video_ram[addr & 0x03FF] = value
            if self.trace_memory_writes:
                self._record("video_ram", addr, value)
        elif 0x5800 <= addr < 0x6000:
            offset = addr & 0x00FF
            self.object_ram[offset] = value
            if self.trace_memory_writes:
                self._record(_object_ram_kind(offset), addr, value)
        else:
            self._write_device(addr, value)

    def read_port(self, addr: int) -> int:
        """Galaxian uses memory-mapped devices, not Z80 IN port instructions."""

        return 0xFF

    def write_port(self, addr: int, value: int) -> None:
        """Galaxian uses memory-mapped devices, not Z80 OUT port instructions."""

    def snapshot(self) -> BoardSnapshot:
        """Capture the explicit board state needed to compare two executions."""

        return BoardSnapshot(
            instruction_count=self.instruction_count,
            t_states=self.t_states,
            registers=tuple((name, int(getattr(self, name))) for name in _SNAPSHOT_REGISTERS),
            inputs=(self.inputs.in0, self.inputs.in1, self.inputs.in2),
            irq_enabled=self.irq_enabled,
            starfield_enabled=self.starfield_enabled,
            flip_x=self.flip_x,
            flip_y=self.flip_y,
            vblank_count=self.vblank_count,
            interrupt_accept_count=self.interrupt_accept_count,
            work_ram=bytes(self.work_ram),
            video_ram=bytes(self.video_ram),
            object_ram=bytes(self.object_ram),
        )

    def set_input(self, control: str, pressed: bool) -> None:
        """Apply a documented active-high cabinet-control transition."""

        self.inputs.in0, self.inputs.in1, self.inputs.in2 = route_input(
            self.inputs.as_tuple(), control, pressed
        )

    def _write_device(self, addr: int, value: int) -> None:
        canonical = addr & 0xF807
        if canonical == 0x7001:
            self.irq_enabled = bool(value & 1)
            self._record("irq_enable", addr, value)
        elif canonical == 0x7004:
            self.starfield_enabled = bool(value & 1)
            self._record("star_enable", addr, value)
        elif canonical == 0x7006:
            self.flip_x = bool(value & 1)
            self._record("flip_x", addr, value)
        elif canonical == 0x7007:
            self.flip_y = bool(value & 1)
            self._record("flip_y", addr, value)
        elif 0x6000 <= canonical <= 0x6003:
            self._record(_system_write_kind(canonical), addr, value)
        else:
            sound_event = decode_sound_write(addr, value)
            if sound_event is not None:
                self._record(sound_event.kind, addr, sound_event.value)

    def _record(self, kind: str, address: int, value: int) -> None:
        self.events.append(
            BoardEvent(
                instruction=self.instruction_count + 1,
                t_states_before=self.t_states,
                pc=self.pc,
                kind=kind,
                address=address,
                value=value,
            )
        )

    def _record_boundary(self, kind: str, address: int, value: int) -> None:
        self.events.append(
            BoardEvent(
                instruction=self.instruction_count,
                t_states_before=self.t_states,
                pc=self.pc,
                kind=kind,
                address=address,
                value=value,
            )
        )

    def _read_input(self, address: int, value: int) -> int:
        """Return an input byte and retain only the requested diagnostic sample."""

        value &= 0xFF
        if len(self.input_read_events) < self.input_trace_limit:
            self.input_read_events.append(
                BoardEvent(
                    instruction=self.instruction_count + 1,
                    t_states_before=self.t_states,
                    pc=self.pc,
                    kind="input_read",
                    address=address,
                    value=value,
                )
            )
        return value

    def _advance_vblank_scheduler(self) -> None:
        while self.t_states >= self._next_vblank_t_states:
            self.vblank_count += 1
            if self.irq_enabled and not self.non_maskable_interrupt_pending:
                self.request_non_maskable_interrupt()
                self._record_boundary("vblank_nmi_request", 0x7001, 1)
            self._next_vblank_t_states += CPU_T_STATES_PER_FRAME


def _object_ram_kind(offset: int) -> str:
    if offset < 0x40:
        return "attribute_ram"
    if offset < 0x60:
        return "sprite_ram"
    if offset < 0x80:
        return "bullet_ram"
    return "object_ram_unused"


def _system_write_kind(canonical_address: int) -> str:
    return {
        0x6000: "start_lamp_1",
        0x6001: "start_lamp_2",
        0x6002: "coin_lockout",
        0x6003: "coin_counter",
    }[canonical_address]


_SNAPSHOT_REGISTERS = (
    "a",
    "f",
    "b",
    "c",
    "d",
    "e",
    "h",
    "l",
    "sp",
    "pc",
    "ix",
    "iy",
    "i",
    "r",
    "iff1",
    "iff2",
    "im",
    "halted",
)
