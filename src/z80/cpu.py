"""Z80 CPU core: register, flag, and instruction state.

Stage 0 of the Galaxian emulator (see docs/build-approach.md): a hand-rolled
Z80 interpreter validated against the SingleStepTests/z80 JSON vectors.  The
module provides the full register file, the flag register (including the
undocumented X/Y bits), the undocumented Q flag and WZ (MEMPTR) register, the
memory-bus abstract interface, and the opcode handlers.  The 8-bit load group
is implemented (LD r,r', LD r,n, LD r,(HL), LD (HL),r, LD A,(BC)/(DE)/(nn),
LD (BC)/(DE)/(nn),A, and the ED-prefixed LD A,I / LD A,R / LD I,A / LD R,A)
as is the 8-bit arithmetic and logic group (ADD/ADC/SUB/SBC/AND/OR/XOR/CP
with register, immediate and (HL) operands, INC/DEC r, INC/DEC (HL) and DAA);
all other opcodes raise ``NotImplementedError`` until later tasks.

Public interface
----------------
``Z80CPU`` (abstract base class)
    * Registers -- ``a``, ``f``, ``b``, ``c``, ``d``, ``e``, ``h``, ``l``
      (8-bit), ``ix``, ``iy``, ``sp``, ``pc``, ``wz`` (16-bit), ``i``, ``r``
      (8-bit), shadow pairs ``af_``, ``bc_``, ``de_``, ``hl_`` (16-bit
      combined; named after the SingleStepTests vector fields), interrupt
      state ``iff1``, ``iff2``, ``im``, and the undocumented ``q`` flag.
    * ``read_byte(addr)`` / ``write_byte(addr, value)`` -- abstract memory
      bus hooks that subclasses must implement.
    * ``decode_and_execute()`` -- fetches the opcode at ``pc``, advances
      ``pc``, dispatches it, and returns the T-state count.  Handles the
      8-bit load and ALU groups; raises ``NotImplementedError`` for opcodes
      that are not implemented yet.

``Flags``
    The F register as an object: documented flags ``s``, ``z``, ``h``,
    ``pv``, ``n``, ``c`` plus the undocumented ``x`` (bit 3) and ``y``
    (bit 5), exposed as 0/1 properties with whole-byte access via ``byte``
    and result-copying via ``set_xy()``.
"""

from __future__ import annotations

from abc import ABC, abstractmethod

FLAG_S = 0b1000_0000  # Sign
FLAG_Z = 0b0100_0000  # Zero
FLAG_Y = 0b0010_0000  # Undocumented: copy of result bit 5
FLAG_H = 0b0001_0000  # Half-carry
FLAG_X = 0b0000_1000  # Undocumented: copy of result bit 3
FLAG_PV = 0b0000_0100  # Parity/overflow
FLAG_N = 0b0000_0010  # Add/subtract
FLAG_C = 0b0000_0001  # Carry


class Flags:
    """The Z80 F (flag) register, including the undocumented X/Y bits.

    Bit layout (7..0): S sign, Z zero, Y undocumented (bit 5), H half-carry,
    X undocumented (bit 3), P/V parity/overflow, N add/subtract, C carry.
    Bits 3 and 5 are undocumented but observable: most ALU operations copy
    the corresponding bits of their 8-bit result into them (``set_xy``).
    """

    __slots__ = ("_byte",)

    def __init__(self, value: int = 0) -> None:
        self._byte = value & 0xFF

    def __int__(self) -> int:
        return self._byte

    def __repr__(self) -> str:
        return f"Flags(0x{self._byte:02X})"

    @property
    def byte(self) -> int:
        """The whole F register as an 8-bit value (0-255)."""
        return self._byte

    @byte.setter
    def byte(self, value: int) -> None:
        self._byte = value & 0xFF

    @property
    def s(self) -> int:
        """Sign flag (bit 7)."""
        return (self._byte >> 7) & 1

    @s.setter
    def s(self, value: int) -> None:
        self._byte = (self._byte & ~FLAG_S) | ((value & 1) << 7)

    @property
    def z(self) -> int:
        """Zero flag (bit 6)."""
        return (self._byte >> 6) & 1

    @z.setter
    def z(self, value: int) -> None:
        self._byte = (self._byte & ~FLAG_Z) | ((value & 1) << 6)

    @property
    def y(self) -> int:
        """Undocumented Y flag (bit 5)."""
        return (self._byte >> 5) & 1

    @y.setter
    def y(self, value: int) -> None:
        self._byte = (self._byte & ~FLAG_Y) | ((value & 1) << 5)

    @property
    def h(self) -> int:
        """Half-carry flag (bit 4)."""
        return (self._byte >> 4) & 1

    @h.setter
    def h(self, value: int) -> None:
        self._byte = (self._byte & ~FLAG_H) | ((value & 1) << 4)

    @property
    def x(self) -> int:
        """Undocumented X flag (bit 3)."""
        return (self._byte >> 3) & 1

    @x.setter
    def x(self, value: int) -> None:
        self._byte = (self._byte & ~FLAG_X) | ((value & 1) << 3)

    @property
    def pv(self) -> int:
        """Parity/overflow flag (bit 2)."""
        return (self._byte >> 2) & 1

    @pv.setter
    def pv(self, value: int) -> None:
        self._byte = (self._byte & ~FLAG_PV) | ((value & 1) << 2)

    @property
    def n(self) -> int:
        """Add/subtract flag (bit 1)."""
        return (self._byte >> 1) & 1

    @n.setter
    def n(self, value: int) -> None:
        self._byte = (self._byte & ~FLAG_N) | ((value & 1) << 1)

    @property
    def c(self) -> int:
        """Carry flag (bit 0)."""
        return self._byte & 1

    @c.setter
    def c(self, value: int) -> None:
        self._byte = (self._byte & ~FLAG_C) | (value & 1)

    def set_xy(self, value: int) -> None:
        """Copy result bits 3 and 5 into the undocumented X and Y flags."""
        self._byte = (self._byte & ~(FLAG_X | FLAG_Y)) | (value & (FLAG_X | FLAG_Y))


class Z80CPU(ABC):
    """Z80 processor state and instruction-dispatch skeleton.

    Public state mirrors the SingleStepTests/z80 JSON field names so that
    stage-0 validation against the vectors can load and compare state
    directly: 8-bit registers ``a``/``b``/``c``/``d``/``e``/``f``/``h``/``l``,
    16-bit ``ix``/``iy``/``sp``/``pc``/``wz`` (MEMPTR), ``i``/``r``,
    combined 16-bit shadow pairs ``af_``/``bc_``/``de_``/``hl_``, interrupt
    state ``iff1``/``iff2``/``im``, and the undocumented ``q`` flag.

    Memory access is delegated to the abstract ``read_byte``/``write_byte``
    hooks so the core stays independent of the Galaxian memory map.  A
    concrete subclass must implement both; the CPU never touches memory
    directly otherwise.
    """

    def __init__(self) -> None:
        # 8-bit main registers.
        self.a = 0
        self.f = Flags()
        self.b = 0
        self.c = 0
        self.d = 0
        self.e = 0
        self.h = 0
        self.l = 0

        # 16-bit registers.
        self.ix = 0
        self.iy = 0
        self.sp = 0
        self.pc = 0
        self.wz = 0  # WZ register, a.k.a. MEMPTR (16-bit)

        # Interrupt and refresh state.
        self.i = 0
        self.r = 0
        self.iff1 = False
        self.iff2 = False
        self.im = 0

        # Shadow registers, stored as combined 16-bit pairs to match the
        # SingleStepTests vector fields af_/bc_/de_/hl_.
        self.af_ = 0
        self.bc_ = 0
        self.de_ = 0
        self.hl_ = 0

        # Undocumented Q flag: 0 when the previous instruction did not modify
        # the F register, otherwise the F value left behind by that
        # instruction.  Some instructions (e.g. CCF/SCF) read Q to reproduce
        # undocumented flag behaviour.
        self.q = 0

    @abstractmethod
    def read_byte(self, addr: int) -> int:
        """Read one byte (0-255) from the 16-bit address space.

        ``addr`` is a 16-bit value (0-65535); subclasses are responsible for
        any mirroring/decoding and must return an int in 0..255.
        """

    @abstractmethod
    def write_byte(self, addr: int, value: int) -> None:
        """Write one byte (0-255) to the 16-bit address space.

        ``addr`` is a 16-bit value (0-65535); ``value`` is masked to 8 bits
        by the subclass before storage.
        """

    def _inc_r(self) -> None:
        """Increment the refresh register, preserving bit 7 (as hardware does)."""
        self.r = (self.r & 0x80) | ((self.r + 1) & 0x7F)

    def _update_q(self, flags_modified: bool) -> None:
        """Track the undocumented Q flag after executing an instruction.

        Opcode handlers must call this once per executed instruction: pass
        ``True`` when the instruction wrote the F register (Q latches the new
        F value) and ``False`` otherwise (Q is cleared).  This mirrors the
        SingleStepTests/z80 oracle, where Q drives the undocumented behaviour
        of CCF/SCF.
        """
        self.q = self.f.byte if flags_modified else 0

    def decode_and_execute(self) -> int:
        """Fetch the opcode at ``pc``, advance ``pc``, and execute it.

        Returns the number of T-states consumed by the instruction.  Handles
        the 8-bit load group -- LD r,r' / LD r,(HL) / LD (HL),r (0x40-0x7F,
        excluding HALT 0x76), LD r,n including LD (HL),n (0x06/0x0E/0x16/0x1E/
        0x26/0x2E/0x36/0x3E), LD A,(BC)/(DE) (0x0A/0x1A), LD (BC)/(DE),A
        (0x02/0x12), LD A,(nn) (0x3A), LD (nn),A (0x32), and the ED-prefixed
        LD I,A / LD R,A / LD A,I / LD A,R (ED 0x47/0x4F/0x57/0x5F) -- and
        the 8-bit arithmetic and logic group -- ADD/ADC/SUB/SBC/AND/XOR/OR/CP
        A, r | A, (HL) (0x80-0xBF), A, n (0xC6/0xCE/0xD6/0xDE/0xE6/0xEE/
        0xF6/0xFE), INC/DEC r (0x04/0x0C/0x14/0x1C/0x24/0x2C/0x3C and
        0x05/0x0D/0x15/0x1D/0x25/0x2D/0x3D), INC/DEC (HL) (0x34/0x35), and
        DAA (0x27) -- and raises ``NotImplementedError`` for everything else.
        """
        opcode = self._fetch_byte()
        if opcode == 0xED:
            return self._execute_ed(opcode)
        return self._execute_main(opcode)

    def _fetch_byte(self) -> int:
        """Fetch one opcode byte from ``pc``, advance ``pc``, and bump ``r``.

        The Z80 increments the refresh register once per *opcode* byte fetched
        (never for immediate operand reads), which is why operands go through
        :meth:`_read_operand_byte` / :meth:`_read_operand_word` instead.
        """
        value = self.read_byte(self.pc)
        self.pc = (self.pc + 1) & 0xFFFF
        self._inc_r()
        return value

    def _read_operand_byte(self) -> int:
        """Read one immediate operand byte from ``pc`` (no refresh increment)."""
        value = self.read_byte(self.pc)
        self.pc = (self.pc + 1) & 0xFFFF
        return value

    def _read_operand_word(self) -> int:
        """Read a little-endian 16-bit immediate operand from ``pc``."""
        low = self._read_operand_byte()
        high = self._read_operand_byte()
        return (high << 8) | low

    def _hl(self) -> int:
        """The 16-bit HL register pair."""
        return (self.h << 8) | self.l

    def _bc(self) -> int:
        """The 16-bit BC register pair."""
        return (self.b << 8) | self.c

    def _de(self) -> int:
        """The 16-bit DE register pair."""
        return (self.d << 8) | self.e

    def _read_reg(self, index: int) -> int:
        """Read an 8-bit register selected by a 3-bit opcode field.

        Field values 0-5 select B/C/D/E/H/L, 7 selects A; index 6 is the
        (HL) pseudo-register and must be resolved by the caller.
        """
        if index == 0:
            return self.b
        if index == 1:
            return self.c
        if index == 2:
            return self.d
        if index == 3:
            return self.e
        if index == 4:
            return self.h
        if index == 5:
            return self.l
        if index == 7:
            return self.a
        raise ValueError("register index 6 ((HL)) has no direct register backing")

    def _write_reg(self, index: int, value: int) -> None:
        """Write an 8-bit register selected by a 3-bit opcode field."""
        value &= 0xFF
        if index == 0:
            self.b = value
        elif index == 1:
            self.c = value
        elif index == 2:
            self.d = value
        elif index == 3:
            self.e = value
        elif index == 4:
            self.h = value
        elif index == 5:
            self.l = value
        elif index == 7:
            self.a = value
        else:
            raise ValueError("register index 6 ((HL)) has no direct register backing")

    # ------------------------------------------------------------------
    # 8-bit arithmetic and logic group
    # ------------------------------------------------------------------
    # The flag semantics below mirror the SingleStepTests/z80 generator
    # (z80_test_generator.js ADD/SUB/AND/OR/XOR/CP/INC/DEC/DAA) exactly so
    # the per-opcode JSON vectors validate bit-for-bit, including the
    # undocumented X/Y bits and the CP quirk of copying X/Y from the
    # operand (not the result).

    def _set_sz(self, value: int) -> None:
        """Set the S and Z flags from an 8-bit result."""
        self.f.s = (value >> 7) & 1
        self.f.z = 1 if value == 0 else 0

    def _set_xysz(self, value: int) -> None:
        """Set X, Y, S and Z from an 8-bit result."""
        self.f.set_xy(value)
        self._set_sz(value)

    def _set_parity(self, value: int) -> None:
        """Set the P/V flag to the even parity of an 8-bit value."""
        value ^= value >> 4
        value ^= value >> 2
        value ^= value >> 1
        self.f.pv = 0 if (value & 1) else 1

    def _add(self, x: int, y: int, carry: int) -> int:
        """ADD/ADC core: result plus S/Z/H/PV/N/C/X/Y flags."""
        z = x + y + carry
        self.f.c = 1 if z > 0xFF else 0
        z &= 0xFF
        self.f.n = 0
        self.f.pv = ((((x ^ y) ^ 0xFF) & (x ^ z)) & 0x80) >> 7
        self.f.h = ((x ^ y ^ z) & 0x10) >> 4
        self._set_xysz(z)
        return z

    def _sub(self, x: int, y: int, carry: int) -> int:
        """SUB/SBC core: result plus S/Z/H/PV/N/C/X/Y flags."""
        z = (x - y - carry) & 0x1FF
        self.f.c = 1 if z > 0xFF else 0
        z &= 0xFF
        self.f.n = 1
        self.f.pv = (((x ^ y) & (x ^ z)) & 0x80) >> 7
        self.f.h = ((x ^ y ^ z) & 0x10) >> 4
        self._set_xysz(z)
        return z

    def _and(self, x: int, y: int) -> int:
        """AND core: result plus S/Z/H/PV/N/C/X/Y flags."""
        z = x & y
        self.f.c = 0
        self.f.n = 0
        self._set_parity(z)
        self.f.h = 1
        self._set_xysz(z)
        return z

    def _or(self, x: int, y: int) -> int:
        """OR core: result plus S/Z/H/PV/N/C/X/Y flags."""
        z = x | y
        self.f.c = 0
        self.f.n = 0
        self.f.h = 0
        self._set_parity(z)
        self._set_xysz(z)
        return z

    def _xor(self, x: int, y: int) -> int:
        """XOR core: result plus S/Z/H/PV/N/C/X/Y flags."""
        z = x ^ y
        self.f.c = 0
        self.f.n = 0
        self.f.h = 0
        self._set_parity(z)
        self._set_xysz(z)
        return z

    def _cp(self, x: int, y: int) -> None:
        """CP core: flags as SUB but A untouched; X/Y copy the operand."""
        z = (x - y) & 0x1FF
        self.f.c = 1 if z > 0xFF else 0
        z &= 0xFF
        self.f.n = 1
        self.f.set_xy(y)
        self._set_sz(z)
        self.f.pv = (((x ^ y) & (x ^ z)) & 0x80) >> 7
        self.f.h = ((x ^ y ^ z) & 0x10) >> 4

    def _inc(self, x: int) -> int:
        """INC core: S/Z/H/PV/N/X/Y flags; C preserved."""
        z = (x + 1) & 0xFF
        self.f.n = 0
        self.f.pv = 1 if z == 0x80 else 0
        self._set_xysz(z)
        self.f.h = 1 if (z & 0x0F) == 0 else 0
        return z

    def _dec(self, x: int) -> int:
        """DEC core: S/Z/H/PV/N/X/Y flags; C preserved."""
        z = (x - 1) & 0xFF
        self.f.n = 1
        self.f.pv = 1 if z == 0x7F else 0
        self._set_xysz(z)
        self.f.h = 1 if (z & 0x0F) == 0x0F else 0
        return z

    def _op_alu_r(self, opcode: int) -> int:
        """ADD/ADC/SUB/SBC/AND/XOR/OR/CP A, r | A, (HL) (0x80-0xBF)."""
        group = (opcode >> 3) & 0x07
        src = opcode & 0x07
        if src == 6:
            value = self.read_byte(self._hl())
            t_states = 7
        else:
            value = self._read_reg(src)
            t_states = 4
        self._alu_a(group, value)
        self._update_q(True)
        return t_states

    def _op_alu_n(self, opcode: int) -> int:
        """ADD/ADC/SUB/SBC/AND/XOR/OR/CP A, n (0xC6/0xCE/0xD6/0xDE/0xE6/0xEE/0xF6/0xFE)."""
        group = {
            0xC6: 0,
            0xCE: 1,
            0xD6: 2,
            0xDE: 3,
            0xE6: 4,
            0xEE: 5,
            0xF6: 6,
            0xFE: 7,
        }[opcode]
        value = self._read_operand_byte()
        self._alu_a(group, value)
        self._update_q(True)
        return 7

    def _alu_a(self, group: int, value: int) -> None:
        """Apply an 8-bit ALU operation on the accumulator."""
        if group == 0:
            self.a = self._add(self.a, value, 0)
        elif group == 1:
            self.a = self._add(self.a, value, self.f.c)
        elif group == 2:
            self.a = self._sub(self.a, value, 0)
        elif group == 3:
            self.a = self._sub(self.a, value, self.f.c)
        elif group == 4:
            self.a = self._and(self.a, value)
        elif group == 5:
            self.a = self._xor(self.a, value)
        elif group == 6:
            self.a = self._or(self.a, value)
        else:
            self._cp(self.a, value)

    def _op_inc_r(self, opcode: int) -> int:
        """INC r (0x04/0x0C/0x14/0x1C/0x24/0x2C/0x3C)."""
        dest = (opcode >> 3) & 0x07
        self._write_reg(dest, self._inc(self._read_reg(dest)))
        self._update_q(True)
        return 4

    def _op_dec_r(self, opcode: int) -> int:
        """DEC r (0x05/0x0D/0x15/0x1D/0x25/0x2D/0x3D)."""
        dest = (opcode >> 3) & 0x07
        self._write_reg(dest, self._dec(self._read_reg(dest)))
        self._update_q(True)
        return 4

    def _op_inc_hl(self) -> int:
        """INC (HL) (0x34)."""
        addr = self._hl()
        self.write_byte(addr, self._inc(self.read_byte(addr)))
        self._update_q(True)
        return 11

    def _op_dec_hl(self) -> int:
        """DEC (HL) (0x35)."""
        addr = self._hl()
        self.write_byte(addr, self._dec(self.read_byte(addr)))
        self._update_q(True)
        return 11

    def _op_daa(self) -> int:
        """DAA (0x27): decimal adjust the accumulator after BCD add/sub.

        Mirrors the SingleStepTests oracle: first adjust 0x60 on carry
        (or A > 0x99), then adjust 0x06 on half-carry (or low nibble > 9),
        reading N to choose add/subtract.  H is recomputed from the change
        between the original and final accumulator.
        """
        original = self.a
        if self.f.c or self.a > 0x99:
            self.a = (self.a + (-0x60 if self.f.n else 0x60)) & 0xFF
            self.f.c = 1
        if self.f.h or (self.a & 0x0F) > 0x09:
            self.a = (self.a + (-0x06 if self.f.n else 0x06)) & 0xFF
        self._set_parity(self.a)
        self._set_xysz(self.a)
        self.f.h = ((self.a ^ original) & 0x10) >> 4
        self._update_q(True)
        return 4

    def _execute_main(self, opcode: int) -> int:
        """Dispatch one non-prefixed opcode (8-bit load and ALU groups)."""
        if 0x40 <= opcode <= 0x7F and opcode != 0x76:
            return self._op_ld_r_r(opcode)
        if opcode in (0x06, 0x0E, 0x16, 0x1E, 0x26, 0x2E, 0x36, 0x3E):
            return self._op_ld_r_n(opcode)
        if opcode in (0x0A, 0x1A):
            return self._op_ld_a_irr(self._bc() if opcode == 0x0A else self._de())
        if opcode in (0x02, 0x12):
            return self._op_ld_irr_a(self._bc() if opcode == 0x02 else self._de())
        if opcode == 0x3A:
            return self._op_ld_a_inn()
        if opcode == 0x32:
            return self._op_ld_inn_a()
        if 0x80 <= opcode <= 0xBF:
            return self._op_alu_r(opcode)
        if opcode in (0xC6, 0xCE, 0xD6, 0xDE, 0xE6, 0xEE, 0xF6, 0xFE):
            return self._op_alu_n(opcode)
        if opcode in (0x04, 0x0C, 0x14, 0x1C, 0x24, 0x2C, 0x3C):
            return self._op_inc_r(opcode)
        if opcode in (0x05, 0x0D, 0x15, 0x1D, 0x25, 0x2D, 0x3D):
            return self._op_dec_r(opcode)
        if opcode == 0x34:
            return self._op_inc_hl()
        if opcode == 0x35:
            return self._op_dec_hl()
        if opcode == 0x27:
            return self._op_daa()
        raise NotImplementedError(
            f"unhandled opcode 0x{opcode:02X} at PC 0x{(self.pc - 1) & 0xFFFF:04X}"
        )

    def _execute_ed(self, opcode: int) -> int:
        """Dispatch one ED-prefixed opcode (LD I/R <-> A group only)."""
        if opcode == 0x47:
            return self._op_ld_i_a()
        if opcode == 0x4F:
            return self._op_ld_r_a()
        if opcode == 0x57:
            return self._op_ld_a_i()
        if opcode == 0x5F:
            return self._op_ld_a_r()
        raise NotImplementedError(
            f"unhandled ED opcode 0x{opcode:02X} at PC 0x{(self.pc - 2) & 0xFFFF:04X}"
        )

    def _op_ld_r_r(self, opcode: int) -> int:
        """LD r,r' / LD r,(HL) / LD (HL),r for the 0x40-0x7F block (not 0x76)."""
        dest = (opcode >> 3) & 0x07
        src = opcode & 0x07
        t_states = 4
        if src == 6:  # LD r,(HL)
            value = self.read_byte(self._hl())
            t_states = 7
        else:
            value = self._read_reg(src)
        if dest == 6:  # LD (HL),r
            self.write_byte(self._hl(), value)
            t_states = 7
        else:
            self._write_reg(dest, value)
        self._update_q(False)
        return t_states

    def _op_ld_r_n(self, opcode: int) -> int:
        """LD r,n / LD (HL),n (0x06/0x0E/0x16/0x1E/0x26/0x2E/0x36/0x3E)."""
        value = self._read_operand_byte()
        dest = (opcode >> 3) & 0x07
        if dest == 6:  # LD (HL),n
            self.write_byte(self._hl(), value)
            t_states = 10
        else:
            self._write_reg(dest, value)
            t_states = 7
        self._update_q(False)
        return t_states

    def _op_ld_a_irr(self, reg16: int) -> int:
        """LD A,(BC) / LD A,(DE) (0x0A/0x1A): WZ <- pair, A <- (WZ), WZ++."""
        self.wz = reg16
        self.a = self.read_byte(self.wz)
        self.wz = (self.wz + 1) & 0xFFFF
        self._update_q(False)
        return 7

    def _op_ld_irr_a(self, reg16: int) -> int:
        """LD (BC),A / LD (DE),A (0x02/0x12): WZ <- pair, (WZ) <- A, WZ <- A:(WZ+1)L."""
        self.wz = reg16
        self.write_byte(self.wz, self.a)
        self.wz = ((self.a << 8) | ((self.wz + 1) & 0xFF)) & 0xFFFF
        self._update_q(False)
        return 7

    def _op_ld_a_inn(self) -> int:
        """LD A,(nn) (0x3A): WZ <- nn, A <- (WZ), WZ++."""
        self.wz = self._read_operand_word()
        self.a = self.read_byte(self.wz)
        self.wz = (self.wz + 1) & 0xFFFF
        self._update_q(False)
        return 13

    def _op_ld_inn_a(self) -> int:
        """LD (nn),A (0x32): WZ <- nn, (WZ) <- A, WZ <- A:(WZ+1)L."""
        self.wz = self._read_operand_word()
        self.write_byte(self.wz, self.a)
        self.wz = ((self.a << 8) | ((self.wz + 1) & 0xFF)) & 0xFFFF
        self._update_q(False)
        return 13

    def _op_ld_i_a(self) -> int:
        """LD I,A (ED 0x47): no flags affected."""
        self.i = self.a
        self._update_q(False)
        return 9

    def _op_ld_r_a(self) -> int:
        """LD R,A (ED 0x4F): no flags affected."""
        self.r = self.a
        self._update_q(False)
        return 9

    def _op_ld_a_i(self) -> int:
        """LD A,I (ED 0x57): S/Z/X/Y from I, PV <- IFF2, N/H <- 0, C preserved."""
        value = self.i
        self.a = value
        self.f.n = 0
        self.f.h = 0
        self.f.pv = 1 if self.iff2 else 0
        self.f.set_xy(value)
        self.f.s = (value >> 7) & 1
        self.f.z = 1 if value == 0 else 0
        self._update_q(True)
        return 9

    def _op_ld_a_r(self) -> int:
        """LD A,R (ED 0x5F): S/Z/X/Y from R, PV <- IFF2, N/H <- 0, C preserved."""
        value = self.r
        self.a = value
        self.f.n = 0
        self.f.h = 0
        self.f.pv = 1 if self.iff2 else 0
        self.f.set_xy(value)
        self.f.s = (value >> 7) & 1
        self.f.z = 1 if value == 0 else 0
        self._update_q(True)
        return 9
