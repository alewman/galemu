"""Red-first regression coverage for the DD indexed ADC A,(IX+d) form.

The DD/FD indexed-memory seam ``_index_displacement_addr(prefix)`` already
serves the sibling ADD/SUB/AND/XOR/OR/CP A,(IX/IY+d) helpers, and the
ordinary 8-bit ALU helper ``_alu_a`` group 1 (``_add(A, value, C)``) already
implements ADC A,r / ADC A,(HL) / ADC A,n semantics::

    DD 8E d  ADC A,(IX+d)
    FD 8E d  ADC A,(IY+d)

This file pins the DD 8E form with one direct deterministic unit test: it
places the prefix, opcode and one signed displacement byte in RAM at PC,
seeds A, the index register and the addressed memory byte, executes exactly
one instruction, and asserts the invariants:

* A receives the sum with carry from the existing ADD/ADC helper
  (``_add(A, source, C)``); with A=0xF0, (IX+2)=0x0F and C=1 the result is
  0x00.
* F is the full S/Z/H/PV/N/C/X/Y flag set for that ADC (0x55).
* the index register is unchanged.
* the PC advances by 3 (prefix + opcode + the single displacement byte).
* WZ (MEMPTR) latches the effective address 0x4002, exactly as the indexed
  memory seam does for every (IX+d)/(IY+d) operand.
* Q latches the new F value, because ADC writes the F register.
* the instruction consumes 19 T-states, the audited indexed-memory family
  count (same as LD r,(IX/IY+d) and LD (IX/IY+d),n).

Why this file is red by design: the CPU core (src/z80/cpu.py) dispatches the
DD/FD index-prefix family through ``_execute_index``, but sub-opcode 0x8E is
not handled there yet, so it raises ``NotImplementedError``.  The unit test
below therefore fails today, because the family is unimplemented -- that is
the regression this file pins.  When the indexed ADC A memory form gets
implemented, this test flips green only if the accumulator, the full flag
register, the unchanged index register, the PC advance, the WZ latch, the Q
latch and the T-state count match the documented semantics exactly.
"""

from __future__ import annotations

import pytest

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


def _run(cpu: MemoryCPU, opcode_bytes: bytes) -> int:
    """Place ``opcode_bytes`` at ``pc``, execute, and return the T-state count.

    A ``NotImplementedError`` here is the whole point of the red regression:
    the DD/FD indexed ADC A memory form has no handler in ``_execute_index``
    yet, so the instruction fails until the CPU implements it.
    """
    start = cpu.pc
    for offset, value in enumerate(opcode_bytes):
        cpu.write_byte((start + offset) & 0xFFFF, value)
    try:
        return cpu.decode_and_execute()
    except NotImplementedError as exc:
        pytest.fail(
            f"DD/FD indexed ADC A,(IX/IY+d) is not implemented "
            f"(opcode bytes 0x{opcode_bytes.hex(' ')}): {exc}"
        )


def test_dd_8e_adc_a_mem_at_ix_plus_2() -> None:
    """DD 8E 02 ADC A,(IX+2): 0xF0 + 0x0F + 1 = 0x00, F/WZ/PC/Q/T-states."""
    cpu = MemoryCPU()
    cpu.pc = 0x2000
    cpu.ix = 0x4000
    cpu.a = 0xF0
    cpu.f = 0x01  # carry set, so ADC adds the carry bit
    cpu.write_byte(0x2000, 0xDD)
    cpu.write_byte(0x2001, 0x8E)
    cpu.write_byte(0x2002, 0x02)
    cpu.write_byte(0x4002, 0x0F)  # addressed memory operand

    tstates = _run(cpu, bytes([0xDD, 0x8E, 0x02]))

    # 0xF0 + 0x0F + 1 = 0x100 -> A=0x00 with S=0 Z=1 Y=0 H=1 X=0 PV=1 N=0 C=1
    # (F = 0x55).
    assert cpu.a == 0x00
    assert int(cpu.f) == 0x55
    assert cpu.ix == 0x4000  # index register unchanged
    assert cpu.pc == 0x2003  # prefix + opcode + displacement
    assert cpu.wz == 0x4002  # WZ (MEMPTR) latches the effective address
    assert cpu.q == 0x55  # Q latches the new F value (ADC writes F)
    assert tstates == 19
