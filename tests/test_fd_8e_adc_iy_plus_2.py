"""Red-first regression coverage for the FD indexed ADC A,(IY+d) form.

The DD/FD indexed-memory seam ``_index_displacement_addr(prefix)`` already
serves the sibling ADD/SUB/AND/XOR/OR/CP A,(IX/IY+d) helpers, and the
ordinary 8-bit ALU helper ``_alu_a`` group 1 (``_add(A, value, C)``) already
implements ADC A,r / ADC A,(HL) / ADC A,n semantics::

    FD 8E d  ADC A,(IY+d)

This file pins the FD 8E form with one direct deterministic unit test: it
places the prefix, opcode and displacement byte (FD 8E 02) in RAM at PC,
seeds A, IY and the addressed memory byte, executes exactly one instruction,
and asserts:

* A receives the sum with carry from the existing ADD/ADC helper
  (``_add(A, source, C)``); with A=0xF0, (IY+2)=0x0F and C=1 the result is
  0x00.
* F is the full S/Z/H/PV/N/C/X/Y flag set for that ADC (0x55).
* IY is unchanged.
* the PC advances by 3 (prefix + opcode + the single displacement byte).
* WZ (MEMPTR) latches the effective address 0x5002.
* Q latches the new F value, because ADC writes the F register.
* the instruction consumes 19 T-states, the audited indexed-memory family
  count.

Why this file is red by design: the CPU core (src/z80/cpu.py) dispatches the
DD/FD index-prefix family through ``_execute_index``, but sub-opcode 0x8E is
not handled there yet, so it raises ``NotImplementedError``.  When the
indexed ADC A memory form gets implemented, this test flips green only if
the accumulator, the full flag register, the unchanged index register, the
PC advance, the WZ latch, the Q latch and the T-state count match the
documented semantics exactly.
"""

from __future__ import annotations

from z80.cpu import Z80CPU


class MemoryCPU(Z80CPU):
    """Concrete Z80CPU backed by a flat 64 KiB bytearray."""

    def __init__(self) -> None:
        super().__init__()
        self.memory = bytearray(0x10000)

    def read_byte(self, addr: int) -> int:
        return self.memory[addr & 0xFFFF]

    def write_byte(self, addr: int, value: int) -> None:
        self.memory[addr & 0xFFFF] = value & 0xFF

    def read_port(self, addr: int) -> int:
        raise NotImplementedError("unit-test CPU does not model I/O ports")

    def write_port(self, addr: int, value: int) -> None:
        raise NotImplementedError("unit-test CPU does not model I/O ports")


def test_fd_8e_adc_a_mem_at_iy_plus_2() -> None:
    """FD 8E 02 ADC A,(IY+2): 0xF0 + 0x0F + 1 = 0x00, F/WZ/PC/Q/T-states."""
    cpu = MemoryCPU()
    cpu.pc = 0x2000
    cpu.iy = 0x5000
    cpu.a = 0xF0
    cpu.f = 0x01  # carry set, so ADC adds the carry bit
    cpu.write_byte(0x2000, 0xFD)
    cpu.write_byte(0x2001, 0x8E)
    cpu.write_byte(0x2002, 0x02)
    cpu.write_byte(0x5002, 0x0F)  # addressed memory operand

    tstates = cpu.decode_and_execute()

    # 0xF0 + 0x0F + 1 = 0x100 -> A=0x00 with S=0 Z=1 Y=0 H=1 X=0 PV=1 N=0 C=1
    # (F = 0x55).
    assert cpu.a == 0x00
    assert int(cpu.f) == 0x55
    assert cpu.iy == 0x5000  # index register unchanged
    assert cpu.pc == 0x2003  # prefix + opcode + displacement
    assert cpu.wz == 0x5002  # WZ (MEMPTR) latches the effective address
    assert cpu.q == 0x55  # Q latches the new F value (ADC writes F)
    assert tstates == 19
