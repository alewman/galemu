"""Z80 CPU core: register, flag, and instruction state.

Stage 0 of the Galaxian emulator (see docs/build-approach.md): a hand-rolled
Z80 interpreter validated against the SingleStepTests/z80 JSON vectors.  The
module provides the full register file, the flag register (including the
undocumented X/Y bits), the undocumented Q flag and WZ (MEMPTR) register, the
memory-bus abstract interface, and the opcode handlers.  The 8-bit load group
is implemented (LD r,r', LD r,n, LD r,(HL), LD (HL),r, LD A,(BC)/(DE)/(nn),
LD (BC)/(DE)/(nn),A, and the ED-prefixed LD A,I / LD A,R / LD I,A / LD R,A)
and HALT (0x76, which raises the ``halted`` state flag to pause execution until
an interrupt is serviced) as is the 8-bit arithmetic and logic group
(ADD/ADC/SUB/SBC/AND/OR/XOR/CP with register, immediate and (HL) operands,
INC/DEC r, INC/DEC (HL) and DAA) and the 16-bit arithmetic group
(ADD HL,rr, ADC HL,rr, SBC HL,rr, INC/DEC rr, all with their full flag and
WZ <- HL+1 MEMPTR semantics),
together with the CB-prefixed rotate/shift group (RLC/RRC/RL/RR/SLA/SRA/SLL/
SRL on any register or (HL)), the ED-prefixed RLD/RRD, the exchange group
(EX DE,HL, EX AF,AF', EXX and EX (SP),HL), and the ED-prefixed block
transfer/search group (LDI, LDD, LDIR, LDDR, CPI, CPD, CPIR, CPDR), the
input/output group (IN A,(n), OUT (n),A, IN r,(C), IN (C), OUT (C),r,
OUT (C),0, INI, IND, INIR, INDR, OUTI, OUTD, OTIR, OTDR), and the
jump/call/return/restart group (JP nn, JP cc,nn, JP (HL), JR e, JR cc,e,
CALL nn, CALL cc,nn, RET, RET cc, RETI, RETN, RST p, with RETI/RETN
restoring IFF1 from IFF2),     together with the DD/FD index-prefix family
    (ADD IX/IY,rr, LD IX/IY,nn, LD A,IXH / LD A,IYH (DD/FD 7C),
    LD A,IXL / LD A,IYL (DD/FD 7D),
    INC/DEC IX/IY, INC/DEC (IX+d)/(IY+d), / LD (IY+d),n, ADD A,(IX+d) / ADD A,(IY+d),
SUB A,(IX+d) / SUB A,(IY+d), AND A,(IX+d) / AND A,(IY+d),
POP/PUSH
IX/IY and JP (IX/IY));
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
    * ``read_port(addr)`` / ``write_port(addr, value)`` -- abstract I/O port
      bus hooks that subclasses must implement (the input/output group reads
      and writes ports exclusively through these).
    * ``decode_and_execute()`` -- fetches the opcode at ``pc``, advances
      ``pc``, dispatches it, and returns the T-state count.  Handles the
      8-bit load, ALU, CB rotate/shift, ED RLD/RRD, exchange, block
      transfer/search, input/output and DD/FD index-prefix groups; raises
      ``NotImplementedError`` for opcodes that are not implemented yet.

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

        #: Last byte transferred by a block I/O step; the repeated block I/O
        #: instructions read it back for the post-repeat flag adjustment.
        self._io_data = 0

        #: HALT state flag: set by HALT (0x76) to pause execution until an
        #: interrupt is serviced.  The fetch of the HALT opcode itself has
        #: already advanced ``pc`` and bumped ``r``; while halted the machine
        #: loop should stop issuing instructions (the CPU re-executes the
        #: HALT cycle until an interrupt arrives).
        self.halted = False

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

    @abstractmethod
    def read_port(self, addr: int) -> int:
        """Read one byte (0-255) from the 16-bit I/O port address space.

        ``addr`` is a 16-bit value (0-65535); subclasses are responsible for
        any port decoding/mirroring and must return an int in 0..255.
        """

    @abstractmethod
    def write_port(self, addr: int, value: int) -> None:
        """Write one byte (0-255) to the 16-bit I/O port address space.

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
        excluding HALT 0x76), HALT 0x76 (which sets the ``halted`` flag so the
        machine loop pauses until an interrupt is serviced), LD r,n including
        LD (HL),n (0x06/0x0E/0x16/0x1E/
        0x26/0x2E/0x36/0x3E), LD A,(BC)/(DE) (0x0A/0x1A), LD (BC)/(DE),A
        (0x02/0x12), LD A,(nn) (0x3A), LD (nn),A (0x32), and the ED-prefixed
        LD I,A / LD R,A / LD A,I / LD A,R (ED 0x47/0x4F/0x57/0x5F) -- the
        8-bit arithmetic and logic group -- ADD/ADC/SUB/SBC/AND/XOR/OR/CP
        A, r | A, (HL) (0x80-0xBF), A, n (0xC6/0xCE/0xD6/0xDE/0xE6/0xEE/
        0xF6/0xFE), INC/DEC r (0x04/0x0C/0x14/0x1C/0x24/0x2C/0x3C and
        0x05/0x0D/0x15/0x1D/0x25/0x2D/0x3D), INC/DEC (HL) (0x34/0x35), and
        DAA (0x27) -- the CB-prefixed rotate/shift group -- RLC/RRC/RL/RR/
        SLA/SRA/SLL/SRL on B/C/D/E/H/L/(HL)/A (CB 0x00-0x3F) -- the
        ED-prefixed RLD (ED 0x6F) / RRD (ED 0x67) -- the exchange group
        (EX DE,HL 0xEB, EX AF,AF' 0x08, EXX 0xD9, EX (SP),HL 0xE3) -- the
        ED-prefixed block transfer/search group (LDI 0xA0, CPI 0xA1,
        LDD 0xA8, CPD 0xA9, LDIR 0xB0, CPIR 0xB1, LDDR 0xB8, CPDR 0xB9) --
        the input/output group (IN A,(n) 0xDB, OUT (n),A 0xD3, IN r,(C) /
        IN (C) ED 0x40-0x78, OUT (C),r / OUT (C),0 ED 0x41-0x79, INI ED 0xA2,
        IND ED 0xAA, INIR ED 0xB2, INDR ED 0xBA, OUTI ED 0xA3, OUTD ED 0xAB,
        OTIR ED 0xB3, OTDR ED 0xBB) -- and the jump/call/return/restart
        group (JR e 0x18, JR cc,e 0x20/0x28/0x30/0x38, JP nn 0xC3, JP cc,nn
        0xC2-0xFA, JP (HL) 0xE9, CALL nn 0xCD, CALL cc,nn 0xC4-0xFC, RET 0xC9,
        RET cc 0xC0-0xF8, RST p 0xC7-0xFF, RETN ED 0x45/0x55/0x65/0x75, RETI
        ED 0x4D/0x5D/0x6D/0x7D) --
        and raises ``NotImplementedError`` for everything else.
        """
        opcode = self._fetch_byte()
        if opcode == 0xCB:
            return self._execute_cb(self._fetch_byte())
        if opcode == 0xED:
            return self._execute_ed(self._fetch_byte())
        if opcode in (0xDD, 0xFD):
            return self._execute_index(opcode, self._fetch_byte())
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

    def _push_word(self, value: int) -> None:
        """Push a 16-bit value onto the stack (``SP -= 2``, high byte first).

        Matches the SingleStepTests oracle exactly: decrement SP, store the
        high byte, decrement again, store the low byte, so the low byte ends
        up at the final (lowest) SP address.
        """
        self.sp = (self.sp - 1) & 0xFFFF
        self.write_byte(self.sp, (value >> 8) & 0xFF)
        self.sp = (self.sp - 1) & 0xFFFF
        self.write_byte(self.sp, value & 0xFF)

    def _pop_word(self) -> int:
        """Pop a 16-bit value from the stack (low byte first, ``SP += 2``)."""
        low = self.read_byte(self.sp)
        self.sp = (self.sp + 1) & 0xFFFF
        high = self.read_byte(self.sp)
        self.sp = (self.sp + 1) & 0xFFFF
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

    def _read_pair(self, index: int) -> int:
        """Read a 16-bit register pair selected by a 2-bit opcode field.

        Field values 0-3 select BC/DE/HL/SP, matching the standard Z80
        ``dd``/``ss`` encoding used by ADD HL,rr / INC rr / DEC rr / etc.
        """
        if index == 0:
            return self._bc()
        if index == 1:
            return self._de()
        if index == 2:
            return self._hl()
        return self.sp

    def _write_pair(self, index: int, value: int) -> None:
        """Write a 16-bit register pair selected by a 2-bit opcode field."""
        value &= 0xFFFF
        if index == 0:
            self.b = (value >> 8) & 0xFF
            self.c = value & 0xFF
        elif index == 1:
            self.d = (value >> 8) & 0xFF
            self.e = value & 0xFF
        elif index == 2:
            self.h = (value >> 8) & 0xFF
            self.l = value & 0xFF
        else:
            self.sp = value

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

    @staticmethod
    def _parity(value: int) -> int:
        """Even parity of an 8-bit value: 1 when the bit count is even, else 0."""
        value ^= value >> 4
        value ^= value >> 2
        value ^= value >> 1
        return 0 if (value & 1) else 1

    def _set_parity(self, value: int) -> None:
        """Set the P/V flag to the even parity of an 8-bit value."""
        self.f.pv = self._parity(value)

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

    # ------------------------------------------------------------------
    # 16-bit arithmetic group (0x03/0x09/0x0B/... and ED 0x42-0x7A)
    # ------------------------------------------------------------------
    # ADD HL,rr only touches H/N/C (S/Z/PV unaffected); ADC/SBC HL,rr are
    # full 16-bit operations affecting every flag, mirroring the
    # SingleStepTests/z80 generator's 8-bit ADD/SUB formulas widened to 16
    # bits (bit 15 replaces bit 7, bit 12 replaces bit 4 for half-carry).
    # X/Y come from the high byte of the 16-bit result. All three set
    # WZ <- HL + 1 (the same MEMPTR side effect the oracle models for every
    # "HL as destination" 16-bit arithmetic op); INC/DEC rr affect no flags.

    def _add16(self, x: int, y: int, carry: int) -> int:
        """16-bit ADC core: result plus S/Z/H/PV/N/C/X/Y flags.

        The 8-bit :meth:`_add` formulas widened to 16 bits: bit 15 takes the
        role of bit 7 (sign/overflow) and bit 12 the role of bit 4
        (half-carry); X/Y are copied from the high byte of the result.
        """
        result = x + y + carry
        self.f.c = 1 if result > 0xFFFF else 0
        result &= 0xFFFF
        self.f.n = 0
        self.f.h = ((x ^ y ^ result) & 0x1000) >> 12
        self.f.pv = ((((x ^ y) ^ 0xFFFF) & (x ^ result)) & 0x8000) >> 15
        self.f.s = (result >> 15) & 1
        self.f.z = 1 if result == 0 else 0
        self.f.set_xy((result >> 8) & 0xFF)
        return result

    def _sub16(self, x: int, y: int, carry: int) -> int:
        """16-bit SBC core: result plus S/Z/H/PV/N/C/X/Y flags.

        The 8-bit :meth:`_sub` formulas widened to 16 bits (bit 15 for
        sign/overflow, bit 12 for half-carry); X/Y come from the high byte.
        """
        result = x - y - carry
        self.f.c = 1 if result < 0 else 0
        result &= 0xFFFF
        self.f.n = 1
        self.f.h = ((x ^ y ^ result) & 0x1000) >> 12
        self.f.pv = (((x ^ y) & (x ^ result)) & 0x8000) >> 15
        self.f.s = (result >> 15) & 1
        self.f.z = 1 if result == 0 else 0
        self.f.set_xy((result >> 8) & 0xFF)
        return result

    def _op_add_hl_rr(self, opcode: int) -> int:
        """ADD HL,rr (0x09/0x19/0x29/0x39): H/N/C only; S/Z/PV unaffected."""
        pair_index = (opcode >> 4) & 0x03
        hl = self._hl()
        value = self._read_pair(pair_index)
        self.wz = (hl + 1) & 0xFFFF
        result = hl + value
        self.f.c = 1 if result > 0xFFFF else 0
        result &= 0xFFFF
        self.f.n = 0
        self.f.h = ((hl ^ value ^ result) & 0x1000) >> 12
        self.f.set_xy((result >> 8) & 0xFF)
        self._write_pair(2, result)
        self._update_q(True)
        return 11

    def _op_adc_hl_rr(self, opcode: int) -> int:
        """ADC HL,rr (ED 0x4A/0x5A/0x6A/0x7A): full 16-bit add with carry."""
        pair_index = (opcode >> 4) & 0x03
        hl = self._hl()
        self.wz = (hl + 1) & 0xFFFF
        result = self._add16(hl, self._read_pair(pair_index), self.f.c)
        self._write_pair(2, result)
        self._update_q(True)
        return 15

    def _op_sbc_hl_rr(self, opcode: int) -> int:
        """SBC HL,rr (ED 0x42/0x52/0x62/0x72): full 16-bit subtract with carry."""
        pair_index = (opcode >> 4) & 0x03
        hl = self._hl()
        self.wz = (hl + 1) & 0xFFFF
        result = self._sub16(hl, self._read_pair(pair_index), self.f.c)
        self._write_pair(2, result)
        self._update_q(True)
        return 15

    def _op_inc_rr(self, opcode: int) -> int:
        """INC rr (0x03/0x13/0x23/0x33): no flags affected."""
        pair_index = (opcode >> 4) & 0x03
        self._write_pair(pair_index, (self._read_pair(pair_index) + 1) & 0xFFFF)
        self._update_q(False)
        return 6

    def _op_dec_rr(self, opcode: int) -> int:
        """DEC rr (0x0B/0x1B/0x2B/0x3B): no flags affected."""
        pair_index = (opcode >> 4) & 0x03
        self._write_pair(pair_index, (self._read_pair(pair_index) - 1) & 0xFFFF)
        self._update_q(False)
        return 6

    # ------------------------------------------------------------------
    # Rotate and shift group (CB 0x00-0x3F and ED 0x67/0x6F)
    # ------------------------------------------------------------------
    # The flag semantics mirror the SingleStepTests/z80 generator exactly
    # (z80_test_generator.js RL/RLC/RR/RRC/SLA/SLL/SRA/SRL/RLD/RRD): every
    # operation sets C, clears N and H, then recomputes P/V (even parity of
    # the result) and X/Y/S/Z from the result.  RLD/RRD additionally copy
    # WZ <- HL + 1 and preserve C.

    def _rlc(self, x: int) -> int:
        """RLC core: rotate left; result's bit 0 is the old bit 7, C is bit 0."""
        x = ((x << 1) | (x >> 7)) & 0xFF
        self.f.c = x & 1
        self.f.n = 0
        self.f.h = 0
        self._set_parity(x)
        self._set_xysz(x)
        return x

    def _rrc(self, x: int) -> int:
        """RRC core: rotate right; result's bit 7 is the old bit 0, C is bit 7."""
        x = ((x >> 1) | (x << 7)) & 0xFF
        self.f.c = (x >> 7) & 1
        self.f.n = 0
        self.f.h = 0
        self._set_parity(x)
        self._set_xysz(x)
        return x

    def _rl(self, x: int) -> int:
        """RL core: rotate left through carry (old C feeds bit 0)."""
        c = (x >> 7) & 1
        x = ((x << 1) | self.f.c) & 0xFF
        self.f.c = c
        self.f.n = 0
        self.f.h = 0
        self._set_parity(x)
        self._set_xysz(x)
        return x

    def _rr(self, x: int) -> int:
        """RR core: rotate right through carry (old C feeds bit 7)."""
        c = x & 1
        x = ((x >> 1) | (self.f.c << 7)) & 0xFF
        self.f.c = c
        self.f.n = 0
        self.f.h = 0
        self._set_parity(x)
        self._set_xysz(x)
        return x

    def _sla(self, x: int) -> int:
        """SLA core: arithmetic shift left (bit 0 becomes 0)."""
        c = (x >> 7) & 1
        x = (x << 1) & 0xFF
        self.f.c = c
        self.f.n = 0
        self.f.h = 0
        self._set_parity(x)
        self._set_xysz(x)
        return x

    def _sra(self, x: int) -> int:
        """SRA core: arithmetic shift right (bit 7 is replicated)."""
        c = x & 1
        x = (x & 0x80) | (x >> 1)
        self.f.c = c
        self.f.n = 0
        self.f.h = 0
        self._set_parity(x)
        self._set_xysz(x)
        return x

    def _sll(self, x: int) -> int:
        """SLL core: shift left and set bit 0 (undocumented opcode)."""
        c = (x >> 7) & 1
        x = ((x << 1) | 1) & 0xFF
        self.f.c = c
        self.f.n = 0
        self.f.h = 0
        self._set_parity(x)
        self._set_xysz(x)
        return x

    def _srl(self, x: int) -> int:
        """SRL core: logical shift right (bit 7 becomes 0)."""
        c = x & 1
        x = x >> 1
        self.f.c = c
        self.f.n = 0
        self.f.h = 0
        self._set_parity(x)
        self._set_xysz(x)
        return x

    def _rot_apply(self, group: int, value: int) -> int:
        """Apply one of the eight rotate/shift operations by group index."""
        if group == 0:
            return self._rlc(value)
        if group == 1:
            return self._rrc(value)
        if group == 2:
            return self._rl(value)
        if group == 3:
            return self._rr(value)
        if group == 4:
            return self._sla(value)
        if group == 5:
            return self._sra(value)
        if group == 6:
            return self._sll(value)
        return self._srl(value)

    def _op_rot(self, sub_opcode: int) -> int:
        """RLC/RRC/RL/RR/SLA/SRA/SLL/SRL r | (HL) (CB 0x00-0x3F)."""
        group = (sub_opcode >> 3) & 0x07
        dest = sub_opcode & 0x07
        if dest == 6:  # (HL)
            addr = self._hl()
            self.write_byte(addr, self._rot_apply(group, self.read_byte(addr)))
            self._update_q(True)
            return 15
        self._write_reg(dest, self._rot_apply(group, self._read_reg(dest)))
        self._update_q(True)
        return 8

    def _op_rlca(self) -> int:
        """RLCA (0x07): rotate A left circularly; S/Z/PV unaffected."""
        self.a = ((self.a << 1) | (self.a >> 7)) & 0xFF
        self.f.c = self.a & 1
        self.f.n = 0
        self.f.h = 0
        self.f.set_xy(self.a)
        self._update_q(True)
        return 4

    def _op_rrca(self) -> int:
        """RRCA (0x0F): rotate A right circularly; S/Z/PV unaffected."""
        self.f.c = self.a & 1
        self.a = ((self.a >> 1) | (self.a << 7)) & 0xFF
        self.f.n = 0
        self.f.h = 0
        self.f.set_xy(self.a)
        self._update_q(True)
        return 4

    def _op_rla(self) -> int:
        """RLA (0x17): rotate A left through carry; S/Z/PV unaffected."""
        carry_in = self.f.c
        self.f.c = (self.a >> 7) & 1
        self.a = ((self.a << 1) | carry_in) & 0xFF
        self.f.n = 0
        self.f.h = 0
        self.f.set_xy(self.a)
        self._update_q(True)
        return 4

    def _op_rra(self) -> int:
        """RRA (0x1F): rotate A right through carry; S/Z/PV unaffected."""
        carry_in = self.f.c
        self.f.c = self.a & 1
        self.a = ((self.a >> 1) | (carry_in << 7)) & 0xFF
        self.f.n = 0
        self.f.h = 0
        self.f.set_xy(self.a)
        self._update_q(True)
        return 4

    # ------------------------------------------------------------------
    # Bit test/reset/set group (CB 0x40-0xFF)
    # ------------------------------------------------------------------
    # BIT sets Z/PV to "tested bit is 0", S to the tested bit only when
    # n==7, H=1, N=0, C preserved. X/Y come from the tested register's own
    # value for the register form, but from the HIGH BYTE OF WZ (not the
    # tested byte) for the (HL) form -- the documented MEMPTR quirk (see
    # docs/z80-undocumented-behavior.md). RES/SET affect no flags at all.

    def _op_bit(self, sub_opcode: int) -> int:
        """BIT n,r | n,(HL) (CB 0x40-0x7F)."""
        bit_index = (sub_opcode >> 3) & 0x07
        src = sub_opcode & 0x07
        if src == 6:
            value = self.read_byte(self._hl())
            xy_source = (self.wz >> 8) & 0xFF
            t_states = 12
        else:
            value = self._read_reg(src)
            xy_source = value
            t_states = 8
        bit_set = (value >> bit_index) & 1
        self.f.n = 0
        self.f.h = 1
        self.f.z = 0 if bit_set else 1
        self.f.pv = self.f.z
        self.f.s = 1 if (bit_index == 7 and bit_set) else 0
        self.f.set_xy(xy_source)
        self._update_q(True)
        return t_states

    def _op_res(self, sub_opcode: int) -> int:
        """RES n,r | n,(HL) (CB 0x80-0xBF): clear bit n; no flags affected."""
        bit_index = (sub_opcode >> 3) & 0x07
        dest = sub_opcode & 0x07
        mask = ~(1 << bit_index) & 0xFF
        if dest == 6:
            addr = self._hl()
            self.write_byte(addr, self.read_byte(addr) & mask)
            t_states = 15
        else:
            self._write_reg(dest, self._read_reg(dest) & mask)
            t_states = 8
        self._update_q(False)
        return t_states

    def _op_set(self, sub_opcode: int) -> int:
        """SET n,r | n,(HL) (CB 0xC0-0xFF): set bit n; no flags affected."""
        bit_index = (sub_opcode >> 3) & 0x07
        dest = sub_opcode & 0x07
        mask = 1 << bit_index
        if dest == 6:
            addr = self._hl()
            self.write_byte(addr, self.read_byte(addr) | mask)
            t_states = 15
        else:
            self._write_reg(dest, self._read_reg(dest) | mask)
            t_states = 8
        self._update_q(False)
        return t_states

    def _execute_cb(self, sub_opcode: int) -> int:
        """Dispatch one CB-prefixed opcode (rotate/shift, bit test/reset/set groups)."""
        if sub_opcode <= 0x3F:
            return self._op_rot(sub_opcode)
        if sub_opcode <= 0x7F:
            return self._op_bit(sub_opcode)
        if sub_opcode <= 0xBF:
            return self._op_res(sub_opcode)
        return self._op_set(sub_opcode)

    def _execute_main(self, opcode: int) -> int:
        """Dispatch one non-prefixed opcode (8-bit load and ALU groups)."""
        if opcode == 0x76:
            return self._op_halt()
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
        if opcode == 0xDB:
            return self._op_in_a_n()
        if opcode == 0xD3:
            return self._op_out_n_a()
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
        if opcode == 0x07:
            return self._op_rlca()
        if opcode == 0x0F:
            return self._op_rrca()
        if opcode == 0x17:
            return self._op_rla()
        if opcode == 0x1F:
            return self._op_rra()
        if opcode in (0x09, 0x19, 0x29, 0x39):
            return self._op_add_hl_rr(opcode)
        if opcode in (0x03, 0x13, 0x23, 0x33):
            return self._op_inc_rr(opcode)
        if opcode in (0x0B, 0x1B, 0x2B, 0x3B):
            return self._op_dec_rr(opcode)
        if opcode in (0x18, 0x20, 0x28, 0x30, 0x38):
            return self._op_jr(opcode)
        if opcode in (0xC0, 0xC8, 0xD0, 0xD8, 0xE0, 0xE8, 0xF0, 0xF8):
            return self._op_ret_cc(opcode)
        if opcode == 0xC9:
            return self._op_ret()
        if opcode in (0xC2, 0xCA, 0xD2, 0xDA, 0xE2, 0xEA, 0xF2, 0xFA):
            return self._op_jp(opcode)
        if opcode == 0xC3:
            return self._op_jp(opcode)
        if opcode in (0xC4, 0xCC, 0xD4, 0xDC, 0xE4, 0xEC, 0xF4, 0xFC):
            return self._op_call(opcode)
        if opcode == 0xCD:
            return self._op_call(opcode)
        if opcode in (0xC7, 0xCF, 0xD7, 0xDF, 0xE7, 0xEF, 0xF7, 0xFF):
            return self._op_rst(opcode)
        if opcode == 0xE9:
            return self._op_jp_hl()
        if opcode == 0xEB:
            return self._op_ex_de_hl()
        raise NotImplementedError(
            f"unhandled opcode 0x{opcode:02X} at PC 0x{(self.pc - 1) & 0xFFFF:04X}"
        )

    def _execute_ed(self, opcode: int) -> int:
        """Dispatch one ED-prefixed opcode (LD I/R <-> A, RLD/RRD, block group)."""
        if opcode == 0x47:
            return self._op_ld_i_a()
        if opcode == 0x4F:
            return self._op_ld_r_a()
        if opcode == 0x57:
            return self._op_ld_a_i()
        if opcode == 0x5F:
            return self._op_ld_a_r()
        if opcode in (0x45, 0x55, 0x65, 0x75):
            return self._op_retn()
        if opcode in (0x4D, 0x5D, 0x6D, 0x7D):
            return self._op_reti()
        if opcode == 0x67:
            return self._op_rrd()
        if opcode == 0x6F:
            return self._op_rld()
        if opcode in (0x4A, 0x5A, 0x6A, 0x7A):
            return self._op_adc_hl_rr(opcode)
        if opcode in (0x42, 0x52, 0x62, 0x72):
            return self._op_sbc_hl_rr(opcode)
        if opcode == 0xA0:
            return self._op_ldi()
        if opcode == 0xA1:
            return self._op_cpi()
        if opcode == 0xA8:
            return self._op_ldd()
        if opcode == 0xA9:
            return self._op_cpd()
        if opcode == 0xB0:
            return self._op_ldir()
        if opcode == 0xB1:
            return self._op_cpir()
        if opcode == 0xB8:
            return self._op_lddr()
        if opcode == 0xB9:
            return self._op_cpdr()
        if 0x40 <= opcode <= 0x78 and (opcode & 0x07) == 0:
            return self._op_in_r_c(opcode)
        if 0x41 <= opcode <= 0x79 and (opcode & 0x07) == 1:
            return self._op_out_c_r(opcode)
        if opcode == 0xA2:
            return self._op_ini()
        if opcode == 0xAA:
            return self._op_ind()
        if opcode == 0xA3:
            return self._op_outi()
        if opcode == 0xAB:
            return self._op_outd()
        if opcode == 0xB2:
            return self._op_inir()
        if opcode == 0xBA:
            return self._op_indr()
        if opcode == 0xB3:
            return self._op_otir()
        if opcode == 0xBB:
            return self._op_otdr()
        raise NotImplementedError(
            f"unhandled ED opcode 0x{opcode:02X} at PC 0x{(self.pc - 2) & 0xFFFF:04X}"
        )

    # ------------------------------------------------------------------
    # IX/IY index-prefix group (DD/FD 09/19/29/39, 21, 23, 2B, 34, 35, 46,
    # 4E, 56, 5E, 66, 6E, 70, 75, 77, 7C, 7D, 7E, 86, 96, A6, E1, E5, E9)
    # ------------------------------------------------------------------
    # The ordinary-program DD/FD family audited by audit-index-prefix-family:
    # ADD IX/IY,rr, LD IX/IY,nn, LD A,IXH / LD A,IYH (DD/FD 7C),
    # LD A,IXL / LD A,IYL (DD/FD 7D),
    # INC/DEC IX/IY, INC/DEC (IX+d)/(IY+d),
    # LD r,(IX/IY+d) (B/C/D/E/H/L/A) and LD (IX/IY+d),r (B/L/A),
    # ADD/SUB/AND A,(IX/IY+d), POP/PUSH IX/IY and JP (IX/IY).
    # ADD mirrors ADD HL,rr (H/N/C/X/Y recomputed, S/Z/PV preserved, WZ <- old
    # index + 1, Q latches the new F) at 15 T-states; every other member only
    # touches its register/stack/PC and clears Q, except INC/DEC (IX+d)/(IY+d)
    # which read a signed displacement, leave the effective address in WZ,
    # apply the same S/Z/H/PV/N/X/Y flags as INC/DEC (HL) (C preserved) and
    # latch Q at 23 T-states.  DDCB/FDCB indexed-bit instructions and the
    # remaining DD/FD sub-opcodes stay unimplemented.

    def _get_index(self, prefix: int) -> int:
        """Return the index register selected by a DD/FD prefix."""
        return self.ix if prefix == 0xDD else self.iy

    def _set_index(self, prefix: int, value: int) -> None:
        """Write the index register selected by a DD/FD prefix (16-bit wrap)."""
        value &= 0xFFFF
        if prefix == 0xDD:
            self.ix = value
        else:
            self.iy = value

    def _index_high_byte(self, prefix: int) -> int:
        """High byte of the prefix-selected index register (IXH for DD, IYH for FD).

        Shared source helper for the DD/FD sub-opcodes that remap the H slot
        of the main 0x40-0x7F / 0x80-0xBF blocks onto the selected index
        register: ``_get_index(prefix)`` returns IX for a DD prefix and IY for
        an FD prefix, so the high byte is IXH or IYH respectively.  Read-only:
        the complete index register is never modified by these forms.
        """
        return (self._get_index(prefix) >> 8) & 0xFF

    def _index_low_byte(self, prefix: int) -> int:
        """Low byte of the prefix-selected index register (IXL for DD, IYL for FD).

        Shared source helper for the DD/FD sub-opcodes that remap the L slot
        of the main 0x40-0x7F / 0x80-0xBF blocks onto the selected index
        register: ``_get_index(prefix)`` returns IX for a DD prefix and IY for
        an FD prefix, so the low byte is IXL or IYL respectively.  Read-only:
        the complete index register is never modified by these forms.
        """
        return self._get_index(prefix) & 0xFF

    def _op_add_index_rr(self, prefix: int, sub_opcode: int) -> int:
        """ADD IX/IY,rr (DD/FD 09/19/29/39): H/N/C/X/Y only; S/Z/PV preserved."""
        pair_index = (sub_opcode >> 4) & 0x03
        index = self._get_index(prefix)
        # ADD IX,IX / ADD IY,IY is a self-add; otherwise add the BC/DE/HL pair.
        value = index if pair_index == 2 else self._read_pair(pair_index)
        self.wz = (index + 1) & 0xFFFF
        result = index + value
        self.f.c = 1 if result > 0xFFFF else 0
        result &= 0xFFFF
        self.f.n = 0
        self.f.h = ((index ^ value ^ result) & 0x1000) >> 12
        self.f.set_xy((result >> 8) & 0xFF)
        self._set_index(prefix, result)
        self._update_q(True)
        return 15

    def _op_ld_index_nn(self, prefix: int) -> int:
        """LD IX/IY,nn (DD/FD 21): load only; flags untouched, Q cleared."""
        self._set_index(prefix, self._read_operand_word())
        self._update_q(False)
        return 14

    def _op_ld_a_index_h(self, prefix: int) -> int:
        """LD A,IXH / LD A,IYH (DD/FD 7C): A <- high byte of the selected index.

        One shared prefix-selected implementation for both prefixed forms: the
        DD prefix remaps the H slot of the 0x40-0x7F block to the high byte of
        IX and the FD prefix to the high byte of IY, so the value comes from
        ``_get_index(prefix)`` (IX for DD, IY for FD).  No displacement byte
        is consumed and there is no indexed-memory access; H and the complete
        selected index register are untouched, F and WZ are preserved (LD never
        writes F, so Q is cleared).  The fetch in ``decode_and_execute`` has
        already advanced PC past both bytes and bumped R twice.  Returns the 4
        T-states of the base LD A,H register load; the 0x7C dispatch adds the 4
        T-states of the prefix fetch for 8 total.
        """
        self.a = self._index_high_byte(prefix)
        self._update_q(False)
        return 4

    def _op_ld_a_index_l(self, prefix: int) -> int:
        """LD A,IXL / LD A,IYL (DD/FD 7D): A <- low byte of the selected index.

        One shared prefix-selected implementation for both prefixed forms: the
        DD prefix remaps the L slot of the 0x40-0x7F block to the low byte of
        IX and the FD prefix to the low byte of IY, so the value comes from
        ``_index_low_byte(prefix)`` (IXL for DD, IYL for FD).  No displacement
        byte is consumed and there is no indexed-memory access; H and the
        complete selected index register are untouched, F and WZ are preserved
        (LD never writes F, so Q is cleared).  The fetch in
        ``decode_and_execute`` has already advanced PC past both bytes and
        bumped R twice.  Returns the 4 T-states of the base LD A,L register
        load; the 0x7D dispatch adds the 4 T-states of the prefix fetch for 8
        total.
        """
        self.a = self._index_low_byte(prefix)
        self._update_q(False)
        return 4

    def _op_add_a_index_h(self, prefix: int) -> int:
        """ADD A,IXH / ADD A,IYH (DD/FD 84): ADD flags, 4 T-states (8 with prefix).

        One shared prefix-selected implementation for both prefixed forms: the
        DD prefix remaps the H slot of the 0x80-0xBF ALU block to the high
        byte of IX and the FD prefix to the high byte of IY, so the operand
        comes from ``_index_high_byte(prefix)`` (IXH for DD, IYH for FD).  No
        displacement byte is consumed and there is no indexed-memory access;
        the complete selected index register and WZ are untouched, and the
        ordinary ADD helper (:meth:`_alu_a` group 0, i.e. ``_add(A, value,
        0)``) writes the full S/Z/H/PV/N/C/X/Y flag set so Q latches the new F
        value -- exactly the base ADD A,H behavior with the operand remapped.
        The fetch in ``decode_and_execute`` has already advanced PC past both
        bytes and bumped R twice.  Returns the 4 T-states of the base ADD A,H
        register ALU; the 0x84 dispatch adds the 4 T-states of the prefix fetch
        for 8 total.
        """
        self._alu_a(0, self._index_high_byte(prefix))
        self._update_q(True)
        return 4

    def _op_add_a_index_l(self, prefix: int) -> int:
        """ADD A,IXL / ADD A,IYL (DD/FD 85): ADD flags, 4 T-states (8 with prefix).

        One shared prefix-selected implementation for both prefixed forms: the
        DD prefix remaps the L slot of the 0x80-0xBF ALU block to the low byte
        of IX and the FD prefix to the low byte of IY, so the operand comes
        from ``_index_low_byte(prefix)`` (IXL for DD, IYL for FD).  No
        displacement byte is consumed and there is no indexed-memory access;
        the complete selected index register and WZ are untouched, and the
        ordinary ADD helper (:meth:`_alu_a` group 0, i.e. ``_add(A, value,
        0)``) writes the full S/Z/H/PV/N/C/X/Y flag set so Q latches the new F
        value -- exactly the base ADD A,L behavior with the operand remapped.
        The fetch in ``decode_and_execute`` has already advanced PC past both
        bytes and bumped R twice.  Returns the 4 T-states of the base ADD A,L
        register ALU; the 0x85 dispatch adds the 4 T-states of the prefix fetch
        for 8 total.
        """
        self._alu_a(0, self._index_low_byte(prefix))
        self._update_q(True)
        return 4

    def _op_adc_a_index_h(self, prefix: int) -> int:
        """ADC A,IXH / ADC A,IYH (DD/FD 8C): ADC flags, 4 T-states (8 with prefix).

        One shared prefix-selected implementation for both prefixed forms: the
        DD prefix remaps the H slot of the 0x80-0xBF ALU block to the high
        byte of IX and the FD prefix to the high byte of IY, so the operand
        comes from ``_index_high_byte(prefix)`` (IXH for DD, IYH for FD).  No
        displacement byte is consumed and there is no indexed-memory access;
        the complete selected index register and WZ are untouched, and the
        ordinary ADC helper (:meth:`_alu_a` group 1, i.e. ``_add(A, value,
        F.C)``) writes the full S/Z/H/PV/N/C/X/Y flag set so Q latches the new
        F value -- exactly the base ADC A,H behavior with the operand remapped.
        The fetch in ``decode_and_execute`` has already advanced PC past both
        bytes and bumped R twice.  Returns the 4 T-states of the base ADC A,H
        register ALU; the 0x8C dispatch adds the 4 T-states of the prefix fetch
        for 8 total.
        """
        self._alu_a(1, self._index_high_byte(prefix))
        self._update_q(True)
        return 4

    def _op_adc_a_index_l(self, prefix: int) -> int:
        """ADC A,IXL / ADC A,IYL (DD/FD 8D): ADC flags, 4 T-states (8 with prefix).

        One shared prefix-selected implementation for both prefixed forms: the
        DD prefix remaps the L slot of the 0x80-0xBF ALU block to the low byte
        of IX and the FD prefix to the low byte of IY, so the operand comes
        from ``_index_low_byte(prefix)`` (IXL for DD, IYL for FD).  No
        displacement byte is consumed and there is no indexed-memory access;
        the complete selected index register and WZ are untouched, and the
        ordinary ADC helper (:meth:`_alu_a` group 1, i.e. ``_add(A, value,
        F.C)``) writes the full S/Z/H/PV/N/C/X/Y flag set so Q latches the new
        F value -- exactly the base ADC A,L behavior with the operand remapped.
        The fetch in ``decode_and_execute`` has already advanced PC past both
        bytes and bumped R twice.  Returns the 4 T-states of the base ADC A,L
        register ALU; the 0x8D dispatch adds the 4 T-states of the prefix fetch
        for 8 total.
        """
        self._alu_a(1, self._index_low_byte(prefix))
        self._update_q(True)
        return 4

    def _op_sub_a_index_h(self, prefix: int) -> int:
        """SUB A,IXH / SUB A,IYH (DD/FD 94): SUB flags, 4 T-states (8 with prefix).

        One shared prefix-selected implementation for both prefixed forms: the
        DD prefix remaps the H slot of the 0x80-0xBF ALU block to the high
        byte of IX and the FD prefix to the high byte of IY, so the operand
        comes from ``_index_high_byte(prefix)`` (IXH for DD, IYH for FD).  No
        displacement byte is consumed and there is no indexed-memory access;
        the complete selected index register and WZ are untouched, and the
        ordinary SUB helper (:meth:`_alu_a` group 2, i.e. ``_sub(A, value,
        0)``) writes the full S/Z/H/PV/N/C/X/Y flag set so Q latches the new F
        value -- exactly the base SUB A,H behavior with the operand remapped.
        The fetch in ``decode_and_execute`` has already advanced PC past both
        bytes and bumped R twice.  Returns the 4 T-states of the base SUB A,H
        register ALU; the 0x94 dispatch adds the 4 T-states of the prefix fetch
        for 8 total.
        """
        self._alu_a(2, self._index_high_byte(prefix))
        self._update_q(True)
        return 4

    def _op_sub_a_index_l(self, prefix: int) -> int:
        """SUB A,IXL / SUB A,IYL (DD/FD 95): SUB flags, 4 T-states (8 with prefix).

        One shared prefix-selected implementation for both prefixed forms: the
        DD prefix remaps the L slot of the 0x80-0xBF ALU block to the low byte
        of IX and the FD prefix to the low byte of IY, so the operand comes
        from ``_index_low_byte(prefix)`` (IXL for DD, IYL for FD).  No
        displacement byte is consumed and there is no indexed-memory access;
        the complete selected index register and WZ are untouched, and the
        ordinary SUB helper (:meth:`_alu_a` group 2, i.e. ``_sub(A, value,
        0)``) writes the full S/Z/H/PV/N/C/X/Y flag set so Q latches the new F
        value -- exactly the base SUB A,L behavior with the operand remapped.
        The fetch in ``decode_and_execute`` has already advanced PC past both
        bytes and bumped R twice.  Returns the 4 T-states of the base SUB A,L
        register ALU; the 0x95 dispatch adds the 4 T-states of the prefix fetch
        for 8 total.
        """
        self._alu_a(2, self._index_low_byte(prefix))
        self._update_q(True)
        return 4

    def _op_sbc_a_index_h(self, prefix: int) -> int:
        """SBC A,IXH / SBC A,IYH (DD/FD 9C): SBC flags, 4 T-states (8 with prefix).

        One shared prefix-selected implementation for both prefixed forms: the
        DD prefix remaps the H slot of the 0x80-0xBF ALU block to the high
        byte of IX and the FD prefix to the high byte of IY, so the operand
        comes from ``_index_high_byte(prefix)`` (IXH for DD, IYH for FD).  No
        displacement byte is consumed and there is no indexed-memory access;
        the complete selected index register and WZ are untouched, and the
        ordinary SBC helper (:meth:`_alu_a` group 3, i.e. ``_sub(A, value,
        F.C)``) writes the full S/Z/H/PV/N/C/X/Y flag set so Q latches the new
        F value -- exactly the base SBC A,H behavior with the operand remapped.
        The fetch in ``decode_and_execute`` has already advanced PC past both
        bytes and bumped R twice.  Returns the 4 T-states of the base SBC A,H
        register ALU; the 0x9C dispatch adds the 4 T-states of the prefix fetch
        for 8 total.
        """
        self._alu_a(3, self._index_high_byte(prefix))
        self._update_q(True)
        return 4

    def _op_sbc_a_index_l(self, prefix: int) -> int:
        """SBC A,IXL / SBC A,IYL (DD/FD 9D): SBC flags, 4 T-states (8 with prefix).

        One shared prefix-selected implementation for both prefixed forms: the
        DD prefix remaps the L slot of the 0x80-0xBF ALU block to the low byte
        of IX and the FD prefix to the low byte of IY, so the operand comes
        from ``_index_low_byte(prefix)`` (IXL for DD, IYL for FD).  No
        displacement byte is consumed and there is no indexed-memory access;
        the complete selected index register and WZ are untouched, and the
        ordinary SBC helper (:meth:`_alu_a` group 3, i.e. ``_sub(A, value,
        F.C)``) writes the full S/Z/H/PV/N/C/X/Y flag set so Q latches the new
        F value -- exactly the base SBC A,L behavior with the operand remapped.
        The fetch in ``decode_and_execute`` has already advanced PC past both
        bytes and bumped R twice.  Returns the 4 T-states of the base SBC A,L
        register ALU; the 0x9D dispatch adds the 4 T-states of the prefix fetch
        for 8 total.
        """
        self._alu_a(3, self._index_low_byte(prefix))
        self._update_q(True)
        return 4

    def _op_inc_index(self, prefix: int) -> int:
        """INC IX/IY (DD/FD 23): index + 1; flags untouched, Q cleared."""
        self._set_index(prefix, self._get_index(prefix) + 1)
        self._update_q(False)
        return 10

    def _op_dec_index(self, prefix: int) -> int:
        """DEC IX/IY (DD/FD 2B): index - 1; flags untouched, Q cleared."""
        self._set_index(prefix, self._get_index(prefix) - 1)
        self._update_q(False)
        return 10

    def _op_pop_index(self, prefix: int) -> int:
        """POP IX/IY (DD/FD E1): index <- (SP); flags untouched, Q cleared."""
        self._set_index(prefix, self._pop_word())
        self._update_q(False)
        return 14

    def _op_push_index(self, prefix: int) -> int:
        """PUSH IX/IY (DD/FD E5): (SP) <- index; flags untouched, Q cleared."""
        self._push_word(self._get_index(prefix))
        self._update_q(False)
        return 15

    def _op_jp_index(self, prefix: int) -> int:
        """JP (IX/IY) (DD/FD E9): PC <- index; flags/Q/WZ untouched."""
        self.pc = self._get_index(prefix)
        self._update_q(False)
        return 8

    def _index_displacement_addr(self, prefix: int) -> int:
        """Effective address of an (IX+d)/(IY+d) operand; WZ <- effective address.

        Reads the signed displacement byte (the third instruction byte, so no
        refresh increment) and combines it with the prefix-selected index
        register, wrapping at 16 bits.  Indexed ``(IX+d)``/``(IY+d)`` forms
        leave the computed address in WZ, as the SingleStepTests oracle models.
        """
        displacement = self._read_operand_byte()
        if displacement >= 0x80:
            displacement -= 0x100
        addr = (self._get_index(prefix) + displacement) & 0xFFFF
        self.wz = addr
        return addr

    def _op_inc_index_mem(self, prefix: int) -> int:
        """INC (IX+d) / INC (IY+d) (DD/FD 34): target +1, INC flags, 23 T-states."""
        addr = self._index_displacement_addr(prefix)
        self.write_byte(addr, self._inc(self.read_byte(addr)))
        self._update_q(True)
        return 23

    def _op_dec_index_mem(self, prefix: int) -> int:
        """DEC (IX+d) / DEC (IY+d) (DD/FD 35): target -1, DEC flags, 23 T-states."""
        addr = self._index_displacement_addr(prefix)
        self.write_byte(addr, self._dec(self.read_byte(addr)))
        self._update_q(True)
        return 23

    def _op_ld_r_index_mem(self, prefix: int, sub_opcode: int) -> int:
        """LD r,(IX+d) / LD r,(IY+d) (DD/FD 46/4E/56/5E/66/7E): 19 T-states,
        flags untouched.

        The destination register is the 3-bit field shared with the 0x40-0x7F
        main block; ``_execute_index`` dispatches the 0x46 (B), 0x4E (C),
        0x56 (D), 0x5E (E), 0x66 (H), 0x6E (L) and 0x7E (A) forms.  The signed
        displacement is consumed by
        :meth:`_index_displacement_addr`, which also leaves the effective
        address in WZ, and the index register itself is never modified.
        """
        dest = (sub_opcode >> 3) & 0x07
        addr = self._index_displacement_addr(prefix)
        self._write_reg(dest, self.read_byte(addr))
        self._update_q(False)
        return 19

    def _op_ld_index_mem_r(self, prefix: int, sub_opcode: int) -> int:
        """LD (IX+d),r / LD (IY+d),r (DD/FD 70/71/72/73/75/77): 19 T-states,
        flags untouched.

        The source register is the 3-bit field shared with the 0x40-0x7F main
        block; ``_execute_index`` dispatches the 0x70 (B), 0x71 (C), 0x72 (D),
        0x73 (E), 0x75 (L) and 0x77 (A) forms.  The signed displacement is
        consumed by :meth:`_index_displacement_addr`, which also leaves the
        effective address in WZ, and neither the index register nor the source
        register is modified.
        """
        src = sub_opcode & 0x07
        addr = self._index_displacement_addr(prefix)
        self.write_byte(addr, self._read_reg(src))
        self._update_q(False)
        return 19

    def _op_ld_index_mem_n(self, prefix: int) -> int:
        """LD (IX+d),n / LD (IY+d),n (DD/FD 36): 19 T-states, flags untouched.

        The signed displacement is consumed by
        :meth:`_index_displacement_addr`, which also leaves the effective
        address in WZ; the immediate byte is then fetched via
        :meth:`_read_operand_byte` (no refresh increment, exactly like other
        immediate operands) and stored at that address.  Neither the index
        register nor the F register is modified, so Q is cleared.
        """
        addr = self._index_displacement_addr(prefix)
        value = self._read_operand_byte()
        self.write_byte(addr, value)
        self._update_q(False)
        return 19

    def _op_add_a_index_mem(self, prefix: int) -> int:
        """ADD A,(IX+d) / ADD A,(IY+d) (DD/FD 86): ADD flags, 19 T-states.

        The signed displacement is consumed by
        :meth:`_index_displacement_addr`, which also leaves the effective
        address in WZ; the addressed byte is then fed to the ordinary ADD
        helper (:meth:`_alu_a` group 0, i.e. ``_add(A, value, 0)``) exactly
        like ADD A,(HL), so the full S/Z/H/PV/N/C/X/Y flag set, the Q latch
        and the untouched index register follow the audited ADD path.
        """
        addr = self._index_displacement_addr(prefix)
        self._alu_a(0, self.read_byte(addr))
        self._update_q(True)
        return 19

    def _op_adc_a_index_mem(self, prefix: int) -> int:
        """ADC A,(IX+d) / ADC A,(IY+d) (DD/FD 8E): ADC flags, 19 T-states.

        The signed displacement is consumed by
        :meth:`_index_displacement_addr`, which also leaves the effective
        address in WZ; the addressed byte is then fed to the ordinary ADC
        helper (:meth:`_alu_a` group 1, i.e. ``_add(A, value, F.C)``) exactly
        like ADC A,(HL), so the full S/Z/H/PV/N/C/X/Y flag set, the Q latch
        and the untouched index register follow the audited ADC path.
        """
        addr = self._index_displacement_addr(prefix)
        self._alu_a(1, self.read_byte(addr))
        self._update_q(True)
        return 19

    def _op_sub_a_index_mem(self, prefix: int) -> int:
        """SUB A,(IX+d) / SUB A,(IY+d) (DD/FD 96): SUB flags, 19 T-states.

        The signed displacement is consumed by
        :meth:`_index_displacement_addr`, which also leaves the effective
        address in WZ; the addressed byte is then fed to the ordinary SUB
        helper (:meth:`_alu_a` group 2, i.e. ``_sub(A, value, 0)``) exactly
        like SUB A,(HL), so the full S/Z/H/PV/N/C/X/Y flag set, the Q latch
        and the untouched index register follow the audited SUB path.
        """
        addr = self._index_displacement_addr(prefix)
        self._alu_a(2, self.read_byte(addr))
        self._update_q(True)
        return 19

    def _op_sbc_a_index_mem(self, prefix: int) -> int:
        """SBC A,(IX+d) / SBC A,(IY+d) (DD/FD 9E): SBC flags, 19 T-states.

        The signed displacement is consumed by
        :meth:`_index_displacement_addr`, which also leaves the effective
        address in WZ; the addressed byte is then fed to the ordinary SBC
        helper (:meth:`_alu_a` group 3, i.e. ``_sub(A, value, F.C)``) exactly
        like SBC A,(HL), so the full S/Z/H/PV/N/C/X/Y flag set, the Q latch
        and the untouched index register follow the audited SBC path.
        """
        addr = self._index_displacement_addr(prefix)
        self._alu_a(3, self.read_byte(addr))
        self._update_q(True)
        return 19

    def _op_and_a_index_mem(self, prefix: int) -> int:
        """AND A,(IX+d) / AND A,(IY+d) (DD/FD A6): AND flags, 19 T-states.

        The signed displacement is consumed by
        :meth:`_index_displacement_addr`, which also leaves the effective
        address in WZ; the addressed byte is then fed to the ordinary AND
        helper (:meth:`_alu_a` group 4, i.e. ``_and(A, value)``) exactly
        like AND A,(HL), so the full S/Z/H/PV/N/C/X/Y flag set, the Q latch
        and the untouched index register follow the audited AND path.
        Because AND writes the F register, Q latches the new F value
        (``_update_q(True)``); the 19 T-states match the audited
        indexed-memory family count (LD r,(IX/IY+d), LD (IX/IY+d),r and
        ADD/SUB A,(IX/IY+d)).
        """
        addr = self._index_displacement_addr(prefix)
        self._alu_a(4, self.read_byte(addr))
        self._update_q(True)
        return 19

    def _op_xor_a_index_mem(self, prefix: int) -> int:
        """XOR A,(IX+d) / XOR A,(IY+d) (DD/FD AE): XOR flags, 19 T-states.

        The signed displacement is consumed by
        :meth:`_index_displacement_addr`, which also leaves the effective
        address in WZ; the addressed byte is then fed to the ordinary XOR
        helper (:meth:`_alu_a` group 5, i.e. ``_xor(A, value)``) exactly
        like XOR A,(HL), so the full S/Z/H/PV/N/C/X/Y flag set, the Q latch
        and the untouched index register follow the audited XOR path.
        Because XOR writes the F register, Q latches the new F value
        (``_update_q(True)``); the 19 T-states match the audited
        indexed-memory family count (LD r,(IX/IY+d), LD (IX/IY+d),r and
        ADD/SUB/AND A,(IX/IY+d)).
        """
        addr = self._index_displacement_addr(prefix)
        self._alu_a(5, self.read_byte(addr))
        self._update_q(True)
        return 19

    def _op_or_a_index_mem(self, prefix: int) -> int:
        """OR A,(IX+d) / OR A,(IY+d) (DD/FD B6): OR flags, 19 T-states.

        The signed displacement is consumed by
        :meth:`_index_displacement_addr`, which also leaves the effective
        address in WZ; the addressed byte is then fed to the ordinary OR
        helper (:meth:`_alu_a` group 6, i.e. ``_or(A, value)``) exactly
        like OR A,(HL), so the full S/Z/H/PV/N/C/X/Y flag set, the Q latch
        and the untouched index register follow the audited OR path.
        Because OR writes the F register, Q latches the new F value
        (``_update_q(True)``); the 19 T-states match the audited
        indexed-memory family count (LD r,(IX/IY+d), LD (IX/IY+d),r and
        ADD/SUB/AND/XOR A,(IX/IY+d)).
        """
        addr = self._index_displacement_addr(prefix)
        self._alu_a(6, self.read_byte(addr))
        self._update_q(True)
        return 19

    def _op_cp_a_index_mem(self, prefix: int) -> int:
        """CP A,(IX+d) / CP A,(IY+d) (DD/FD BE): CP flags, 19 T-states.

        The signed displacement is consumed by
        :meth:`_index_displacement_addr`, which also leaves the effective
        address in WZ; the addressed byte is then fed to the ordinary CP
        helper (:meth:`_alu_a` group 7, i.e. ``_cp(A, value)``) exactly
        like CP A,(HL), so the full S/Z/H/PV/N/C/X/Y flag set, the Q latch
        and the untouched index register follow the audited CP path.
        Because CP writes the F register, Q latches the new F value
        (``_update_q(True)``); the 19 T-states match the audited
        indexed-memory family count (LD r,(IX/IY+d), LD (IX/IY+d),r and
        ADD/SUB/AND/XOR/OR A,(IX/IY+d)).
        """
        addr = self._index_displacement_addr(prefix)
        self._alu_a(7, self.read_byte(addr))
        self._update_q(True)
        return 19

    def _execute_index(self, prefix: int, sub_opcode: int) -> int:
        """Dispatch one DD/FD-prefixed index-register opcode."""
        # DD 76 / FD 76 HALT: one shared implementation unit routes both
        # prefixed forms through the existing _op_halt behavior.  The prefix
        # byte and the 0x76 sub-opcode were both fetched by
        # decode_and_execute, so PC already points past both bytes and R has
        # been bumped twice; _op_halt leaves F, WZ and the index register
        # untouched, clears Q, and raises the halted flag.  No displacement
        # byte is consumed and neither form is an indexed memory store.  The
        # bare 0x76 HALT costs 4 T-states; the extra prefix-byte fetch adds
        # another 4, for 8 total (matching the dd 76 / fd 76 JSON vectors).
        if sub_opcode == 0x76:
            return self._op_halt() + 4
        # DD 78 / FD 78 LD A,B: one shared prefix-ignored path routes both
        # prefixed forms through the existing base register-load behavior
        # (_op_ld_r_r with the plain 0x78 sub-opcode, the LD A,B form of the
        # 0x40-0x7F block).  The prefix byte and the 0x78 sub-opcode were both
        # fetched by decode_and_execute, so PC already points past both bytes
        # and R has been bumped twice.  Neither form consumes a displacement
        # byte and neither is an indexed-memory form: B and the index register
        # are untouched, F and WZ are preserved (LD A,B never writes F, so Q
        # is cleared), and the 4 T-states of the base register load are added
        # to the 4 T-states of the ignored prefix fetch for 8 total.
        if sub_opcode == 0x78:
            return self._op_ld_r_r(0x78) + 4
        # DD 79 / FD 79 LD A,C: one shared prefix-ignored path routes both
        # prefixed forms through the existing base register-load behavior
        # (_op_ld_r_r with the plain 0x79 sub-opcode, the LD A,C form of the
        # 0x40-0x7F block).  The prefix byte and the 0x79 sub-opcode were both
        # fetched by decode_and_execute, so PC already points past both bytes
        # and R has been bumped twice.  Neither form consumes a displacement
        # byte and neither is an indexed-memory form: C and the index register
        # are untouched, F and WZ are preserved (LD A,C never writes F, so Q
        # is cleared), and the 4 T-states of the base register load are added
        # to the 4 T-states of the ignored prefix fetch for 8 total.
        if sub_opcode == 0x79:
            return self._op_ld_r_r(0x79) + 4
        # DD 7A / FD 7A LD A,D: one shared prefix-ignored path routes both
        # prefixed forms through the existing base register-load behavior
        # (_op_ld_r_r with the plain 0x7A sub-opcode, the LD A,D form of the
        # 0x40-0x7F block).  The prefix byte and the 0x7A sub-opcode were both
        # fetched by decode_and_execute, so PC already points past both bytes
        # and R has been bumped twice.  Neither form consumes a displacement
        # byte and neither is an indexed-memory form: D and the index register
        # are untouched, F and WZ are preserved (LD A,D never writes F, so Q
        # is cleared), and the 4 T-states of the base register load are added
        # to the 4 T-states of the ignored prefix fetch for 8 total.
        if sub_opcode == 0x7A:
            return self._op_ld_r_r(0x7A) + 4
        # DD 7B / FD 7B LD A,E: one shared prefix-ignored path routes both
        # prefixed forms through the existing base register-load behavior
        # (_op_ld_r_r with the plain 0x7B sub-opcode, the LD A,E form of the
        # 0x40-0x7F block).  The prefix byte and the 0x7B sub-opcode were both
        # fetched by decode_and_execute, so PC already points past both bytes
        # and R has been bumped twice.  Neither form consumes a displacement
        # byte and neither is an indexed-memory form: E and the index register
        # are untouched, F and WZ are preserved (LD A,E never writes F, so Q
        # is cleared), and the 4 T-states of the base register load are added
        # to the 4 T-states of the ignored prefix fetch for 8 total.
        if sub_opcode == 0x7B:
            return self._op_ld_r_r(0x7B) + 4
        # DD 7C / FD 7C LD A,IXH / LD A,IYH: one shared prefix-selected path
        # routes both prefixed forms through the new _op_ld_a_index_h helper,
        # which copies the high byte of the prefix-selected index register
        # (IX for DD, IY for FD) into A -- the H slot of the 0x40-0x7F block
        # remapped to the index register high byte.  The prefix byte and the
        # 0x7C sub-opcode were both fetched by decode_and_execute, so PC
        # already points past both bytes and R has been bumped twice.  Neither
        # form consumes a displacement byte and neither is an indexed-memory
        # form: H and the complete selected index register are untouched, F
        # and WZ are preserved (LD A,IXH/IYH never writes F, so Q is cleared),
        # and the 4 T-states of the base LD A,H register load are added to the
        # 4 T-states of the ignored prefix fetch for 8 total.
        if sub_opcode == 0x7C:
            return self._op_ld_a_index_h(prefix) + 4
        # DD 7D / FD 7D LD A,IXL / LD A,IYL: one shared prefix-selected path
        # routes both prefixed forms through the new _op_ld_a_index_l helper,
        # which copies the low byte of the prefix-selected index register
        # (IX for DD, IY for FD) into A -- the L slot of the 0x40-0x7F block
        # remapped to the index register low byte.  The prefix byte and the
        # 0x7D sub-opcode were both fetched by decode_and_execute, so PC
        # already points past both bytes and R has been bumped twice.  Neither
        # form consumes a displacement byte and neither is an indexed-memory
        # form: H and the complete selected index register are untouched, F
        # and WZ are preserved (LD A,IXL/IYL never writes F, so Q is cleared),
        # and the 4 T-states of the base LD A,L register load are added to the
        # 4 T-states of the ignored prefix fetch for 8 total.
        if sub_opcode == 0x7D:
            return self._op_ld_a_index_l(prefix) + 4
        # DD 7F / FD 7F LD A,A: one shared prefix-ignored path routes both
        # prefixed forms through the existing base register-load behavior
        # (_op_ld_r_r with the plain 0x7F sub-opcode, the LD A,A form of the
        # 0x40-0x7F block).  The prefix byte and the 0x7F sub-opcode were both
        # fetched by decode_and_execute, so PC already points past both bytes
        # and R has been bumped twice.  Neither form consumes a displacement
        # byte and neither is an indexed-memory form: A is copied into A (so
        # it is unchanged), the index register is untouched, F and WZ are
        # preserved (LD A,A never writes F, so Q is cleared), and the 4
        # T-states of the base register load are added to the 4 T-states of
        # the ignored prefix fetch for 8 total.
        if sub_opcode == 0x7F:
            return self._op_ld_r_r(0x7F) + 4
        # DD 80 / FD 80 ADD A,B: one shared prefix-ignored path routes both
        # prefixed forms through the existing base ALU behavior (_op_alu_r
        # with the plain 0x80 sub-opcode, the ADD A,B form of the 0x80-0xBF
        # ALU block).  The prefix byte and the 0x80 sub-opcode were both
        # fetched by decode_and_execute, so PC already points past both bytes
        # and R has been bumped twice.  Neither form consumes a displacement
        # byte and neither is an indexed-memory form (index 6 would be (HL),
        # which 0x80 does not select): B and the index register are untouched,
        # the ADD writes F so Q latches the new F value, WZ stays unchanged,
        # and the 4 T-states of the base ADD A,B are added to the 4 T-states
        # of the ignored prefix fetch for 8 total.
        if sub_opcode == 0x80:
            return self._op_alu_r(0x80) + 4
        # DD 81 / FD 81 ADD A,C: one shared prefix-ignored path routes both
        # prefixed forms through the existing base ALU behavior (_op_alu_r
        # with the plain 0x81 sub-opcode, the ADD A,C form of the 0x80-0xBF
        # ALU block).  The prefix byte and the 0x81 sub-opcode were both
        # fetched by decode_and_execute, so PC already points past both bytes
        # and R has been bumped twice.  Neither form consumes a displacement
        # byte and neither is an indexed-memory form (index 6 would be (HL),
        # which 0x81 does not select): C and the index register are untouched,
        # the ADD writes F so Q latches the new F value, WZ stays unchanged,
        # and the 4 T-states of the base ADD A,C are added to the 4 T-states
        # of the ignored prefix fetch for 8 total.
        if sub_opcode == 0x81:
            return self._op_alu_r(0x81) + 4
        # DD 82 / FD 82 ADD A,D: one shared prefix-ignored path routes both
        # prefixed forms through the existing base ALU behavior (_op_alu_r
        # with the plain 0x82 sub-opcode, the ADD A,D form of the 0x80-0xBF
        # ALU block).  The prefix byte and the 0x82 sub-opcode were both
        # fetched by decode_and_execute, so PC already points past both bytes
        # and R has been bumped twice.  Neither form consumes a displacement
        # byte and neither is an indexed-memory form (index 6 would be (HL),
        # which 0x82 does not select): D and the index register are untouched,
        # the ADD writes F so Q latches the new F value, WZ stays unchanged,
        # and the 4 T-states of the base ADD A,D are added to the 4 T-states
        # of the ignored prefix fetch for 8 total.
        if sub_opcode == 0x82:
            return self._op_alu_r(0x82) + 4
        # DD 83 / FD 83 ADD A,E: one shared prefix-ignored path routes both
        # prefixed forms through the existing base ALU behavior (_op_alu_r
        # with the plain 0x83 sub-opcode, the ADD A,E form of the 0x80-0xBF
        # ALU block).  The prefix byte and the 0x83 sub-opcode were both
        # fetched by decode_and_execute, so PC already points past both bytes
        # and R has been bumped twice.  Neither form consumes a displacement
        # byte and neither is an indexed-memory form (index 6 would be (HL),
        # which 0x83 does not select): E and the index register are untouched,
        # the ADD writes F so Q latches the new F value, WZ stays unchanged,
        # and the 4 T-states of the base ADD A,E are added to the 4 T-states
        # of the ignored prefix fetch for 8 total.
        if sub_opcode == 0x83:
            return self._op_alu_r(0x83) + 4
        # DD 84 / FD 84 ADD A,IXH / ADD A,IYH: one shared prefix-selected path
        # routes both prefixed forms through the new _op_add_a_index_h helper,
        # which feeds the high byte of the prefix-selected index register (IX
        # for DD, IY for FD) into the ordinary ADD A operand/flag behavior --
        # the H slot of the 0x80-0xBF ALU block remapped to the index register
        # high byte.  The prefix byte and the 0x84 sub-opcode were both fetched
        # by decode_and_execute, so PC already points past both bytes and R has
        # been bumped twice.  Neither form consumes a displacement byte and
        # neither is an indexed-memory form: the complete selected index
        # register and WZ are untouched, the ADD writes F so Q latches the new
        # F value, and the 4 T-states of the base ADD A,H are added to the 4
        # T-states of the ignored prefix fetch for 8 total.
        if sub_opcode == 0x84:
            return self._op_add_a_index_h(prefix) + 4
        # DD 85 / FD 85 ADD A,IXL / ADD A,IYL: one shared prefix-selected path
        # routes both prefixed forms through the new _op_add_a_index_l helper,
        # which feeds the low byte of the prefix-selected index register (IX
        # for DD, IY for FD) into the ordinary ADD A operand/flag behavior --
        # the L slot of the 0x80-0xBF ALU block remapped to the index register
        # low byte.  The prefix byte and the 0x85 sub-opcode were both fetched
        # by decode_and_execute, so PC already points past both bytes and R has
        # been bumped twice.  Neither form consumes a displacement byte and
        # neither is an indexed-memory form: the complete selected index
        # register and WZ are untouched, the ADD writes F so Q latches the new
        # F value, and the 4 T-states of the base ADD A,L are added to the 4
        # T-states of the ignored prefix fetch for 8 total.
        if sub_opcode == 0x85:
            return self._op_add_a_index_l(prefix) + 4
        # DD 87 / FD 87 ADD A,A: one shared prefix-ignored path routes both
        # prefixed forms through the existing base ALU behavior (_op_alu_r
        # with the plain 0x87 sub-opcode, the ADD A,A form of the 0x80-0xBF
        # ALU block).  The prefix byte and the 0x87 sub-opcode were both
        # fetched by decode_and_execute, so PC already points past both bytes
        # and R has been bumped twice.  Neither form consumes a displacement
        # byte and neither is an indexed-memory form (index 6 would be (HL),
        # which 0x87 does not select): the index register is untouched,
        # the ADD writes F so Q latches the new F value, WZ stays unchanged,
        # and the 4 T-states of the base ADD A,A are added to the 4 T-states
        # of the ignored prefix fetch for 8 total.
        if sub_opcode == 0x87:
            return self._op_alu_r(0x87) + 4
        # DD 88 / FD 88 ADC A,B: one shared prefix-ignored path routes both
        # prefixed forms through the existing base ALU behavior (_op_alu_r
        # with the plain 0x88 sub-opcode, the ADC A,B form of the 0x80-0xBF
        # ALU block).  The prefix byte and the 0x88 sub-opcode were both
        # fetched by decode_and_execute, so PC already points past both bytes
        # and R has been bumped twice.  Neither form consumes a displacement
        # byte and neither is an indexed-memory form (index 6 would be (HL),
        # which 0x88 does not select): B and the index register are untouched,
        # the ADC writes F so Q latches the new F value, WZ stays unchanged,
        # and the 4 T-states of the base ADC A,B are added to the 4 T-states
        # of the ignored prefix fetch for 8 total.
        if sub_opcode == 0x88:
            return self._op_alu_r(0x88) + 4
        # DD 89 / FD 89 ADC A,C: one shared prefix-ignored path routes both
        # prefixed forms through the existing base ALU behavior (_op_alu_r
        # with the plain 0x89 sub-opcode, the ADC A,C form of the 0x80-0xBF
        # ALU block).  The prefix byte and the 0x89 sub-opcode were both
        # fetched by decode_and_execute, so PC already points past both bytes
        # and R has been bumped twice.  Neither form consumes a displacement
        # byte and neither is an indexed-memory form (index 6 would be (HL),
        # which 0x89 does not select): C and the index register are untouched,
        # the ADC writes F so Q latches the new F value, WZ stays unchanged,
        # and the 4 T-states of the base ADC A,C are added to the 4 T-states
        # of the ignored prefix fetch for 8 total.
        if sub_opcode == 0x89:
            return self._op_alu_r(0x89) + 4
        # DD 8A / FD 8A ADC A,D: one shared prefix-ignored path routes both
        # prefixed forms through the existing base ALU behavior (_op_alu_r
        # with the plain 0x8A sub-opcode, the ADC A,D form of the 0x80-0xBF
        # ALU block).  The prefix byte and the 0x8A sub-opcode were both
        # fetched by decode_and_execute, so PC already points past both bytes
        # and R has been bumped twice.  Neither form consumes a displacement
        # byte and neither is an indexed-memory form (index 6 would be (HL),
        # which 0x8A does not select): D and the index register are untouched,
        # the ADC writes F so Q latches the new F value, WZ stays unchanged,
        # and the 4 T-states of the base ADC A,D are added to the 4 T-states
        # of the ignored prefix fetch for 8 total.
        if sub_opcode == 0x8A:
            return self._op_alu_r(0x8A) + 4
        # DD 8B / FD 8B ADC A,E: one shared prefix-ignored path routes both
        # prefixed forms through the existing base ALU behavior (_op_alu_r
        # with the plain 0x8B sub-opcode, the ADC A,E form of the 0x80-0xBF
        # ALU block).  The prefix byte and the 0x8B sub-opcode were both
        # fetched by decode_and_execute, so PC already points past both bytes
        # and R has been bumped twice.  Neither form consumes a displacement
        # byte and neither is an indexed-memory form (index 6 would be (HL),
        # which 0x8B does not select): E and the index register are untouched,
        # the ADC writes F so Q latches the new F value, WZ stays unchanged,
        # and the 4 T-states of the base ADC A,E are added to the 4 T-states
        # of the ignored prefix fetch for 8 total.
        if sub_opcode == 0x8B:
            return self._op_alu_r(0x8B) + 4
        # DD 8C / FD 8C ADC A,IXH / ADC A,IYH: one shared prefix-selected path
        # routes both prefixed forms through the new _op_adc_a_index_h helper,
        # which feeds the high byte of the prefix-selected index register (IX
        # for DD, IY for FD) into the ordinary ADC A operand/flag behavior --
        # the H slot of the 0x80-0xBF ALU block remapped to the index register
        # high byte.  The prefix byte and the 0x8C sub-opcode were both fetched
        # by decode_and_execute, so PC already points past both bytes and R has
        # been bumped twice.  Neither form consumes a displacement byte and
        # neither is an indexed-memory form: the complete selected index
        # register and WZ are untouched, the ADC writes F so Q latches the new
        # F value, and the 4 T-states of the base ADC A,H are added to the 4
        # T-states of the ignored prefix fetch for 8 total.
        if sub_opcode == 0x8C:
            return self._op_adc_a_index_h(prefix) + 4
        # DD 8D / FD 8D ADC A,IXL / ADC A,IYL: one shared prefix-selected path
        # routes both prefixed forms through the new _op_adc_a_index_l helper,
        # which feeds the low byte of the prefix-selected index register (IX
        # for DD, IY for FD) into the ordinary ADC A operand/flag behavior --
        # the L slot of the 0x80-0xBF ALU block remapped to the index register
        # low byte.  The prefix byte and the 0x8D sub-opcode were both fetched
        # by decode_and_execute, so PC already points past both bytes and R has
        # been bumped twice.  Neither form consumes a displacement byte and
        # neither is an indexed-memory form: the complete selected index
        # register and WZ are untouched, the ADC writes F so Q latches the new
        # F value, and the 4 T-states of the base ADC A,L are added to the 4
        # T-states of the ignored prefix fetch for 8 total.
        if sub_opcode == 0x8D:
            return self._op_adc_a_index_l(prefix) + 4
        # DD 8F / FD 8F ADC A,A: one shared prefix-ignored path routes both
        # prefixed forms through the existing base ALU behavior (_op_alu_r
        # with the plain 0x8F sub-opcode, the ADC A,A form of the 0x80-0xBF
        # ALU block).  The prefix byte and the 0x8F sub-opcode were both
        # fetched by decode_and_execute, so PC already points past both bytes
        # and R has been bumped twice.  Neither form consumes a displacement
        # byte and neither is an indexed-memory form (index 6 would be (HL),
        # which 0x8F does not select): the index register is untouched,
        # the ADC writes F so Q latches the new F value, WZ stays unchanged,
        # and the 4 T-states of the base ADC A,A are added to the 4 T-states
        # of the ignored prefix fetch for 8 total.
        if sub_opcode == 0x8F:
            return self._op_alu_r(0x8F) + 4
        # DD 90 / FD 90 SUB A,B: one shared prefix-ignored path routes both
        # prefixed forms through the existing base ALU behavior (_op_alu_r
        # with the plain 0x90 sub-opcode, the SUB A,B form of the 0x80-0xBF
        # ALU block).  The prefix byte and the 0x90 sub-opcode were both
        # fetched by decode_and_execute, so PC already points past both bytes
        # and R has been bumped twice.  Neither form consumes a displacement
        # byte and neither is an indexed-memory form (index 6 would be (HL),
        # which 0x90 does not select): B and the index register are untouched,
        # the SUB writes F so Q latches the new F value, WZ stays unchanged,
        # and the 4 T-states of the base SUB A,B are added to the 4 T-states
        # of the ignored prefix fetch for 8 total.
        if sub_opcode == 0x90:
            return self._op_alu_r(0x90) + 4
        # DD 91 / FD 91 SUB A,C: one shared prefix-ignored path routes both
        # prefixed forms through the existing base ALU behavior (_op_alu_r
        # with the plain 0x91 sub-opcode, the SUB A,C form of the 0x80-0xBF
        # ALU block).  The prefix byte and the 0x91 sub-opcode were both
        # fetched by decode_and_execute, so PC already points past both bytes
        # and R has been bumped twice.  Neither form consumes a displacement
        # byte and neither is an indexed-memory form (index 6 would be (HL),
        # which 0x91 does not select): C and the index register are untouched,
        # the SUB writes F so Q latches the new F value, WZ stays unchanged,
        # and the 4 T-states of the base SUB A,C are added to the 4 T-states
        # of the ignored prefix fetch for 8 total.
        if sub_opcode == 0x91:
            return self._op_alu_r(0x91) + 4
        # DD 92 / FD 92 SUB A,D: one shared prefix-ignored path routes both
        # prefixed forms through the existing base ALU behavior (_op_alu_r
        # with the plain 0x92 sub-opcode, the SUB A,D form of the 0x80-0xBF
        # ALU block).  The prefix byte and the 0x92 sub-opcode were both
        # fetched by decode_and_execute, so PC already points past both bytes
        # and R has been bumped twice.  Neither form consumes a displacement
        # byte and neither is an indexed-memory form (index 6 would be (HL),
        # which 0x92 does not select): D and the index register are untouched,
        # the SUB writes F so Q latches the new F value, WZ stays unchanged,
        # and the 4 T-states of the base SUB A,D are added to the 4 T-states
        # of the ignored prefix fetch for 8 total.
        if sub_opcode == 0x92:
            return self._op_alu_r(0x92) + 4
        # DD 93 / FD 93 SUB A,E: one shared prefix-ignored path routes both
        # prefixed forms through the existing base ALU behavior (_op_alu_r
        # with the plain 0x93 sub-opcode, the SUB A,E form of the 0x80-0xBF
        # ALU block).  The prefix byte and the 0x93 sub-opcode were both
        # fetched by decode_and_execute, so PC already points past both bytes
        # and R has been bumped twice.  Neither form consumes a displacement
        # byte and neither is an indexed-memory form (index 6 would be (HL),
        # which 0x93 does not select): E and the index register are untouched,
        # the SUB writes F so Q latches the new F value, WZ stays unchanged,
        # and the 4 T-states of the base SUB A,E are added to the 4 T-states
        # of the ignored prefix fetch for 8 total.
        if sub_opcode == 0x93:
            return self._op_alu_r(0x93) + 4
        # DD 94 / FD 94 SUB A,IXH / SUB A,IYH: one shared prefix-selected path
        # routes both prefixed forms through the new _op_sub_a_index_h helper,
        # which feeds the high byte of the prefix-selected index register (IX
        # for DD, IY for FD) into the ordinary SUB A operand/flag behavior --
        # the H slot of the 0x80-0xBF ALU block remapped to the index register
        # high byte.  The prefix byte and the 0x94 sub-opcode were both fetched
        # by decode_and_execute, so PC already points past both bytes and R has
        # been bumped twice.  Neither form consumes a displacement byte and
        # neither is an indexed-memory form: the complete selected index
        # register and WZ are untouched, the SUB writes F so Q latches the new
        # F value, and the 4 T-states of the base SUB A,H are added to the 4
        # T-states of the ignored prefix fetch for 8 total.
        if sub_opcode == 0x94:
            return self._op_sub_a_index_h(prefix) + 4
        # DD 95 / FD 95 SUB A,IXL / SUB A,IYL: one shared prefix-selected path
        # routes both prefixed forms through the new _op_sub_a_index_l helper,
        # which feeds the low byte of the prefix-selected index register (IX
        # for DD, IY for FD) into the ordinary SUB A operand/flag behavior --
        # the L slot of the 0x80-0xBF ALU block remapped to the index register
        # low byte.  The prefix byte and the 0x95 sub-opcode were both fetched
        # by decode_and_execute, so PC already points past both bytes and R has
        # been bumped twice.  Neither form consumes a displacement byte and
        # neither is an indexed-memory form: the complete selected index
        # register and WZ are untouched, the SUB writes F so Q latches the new
        # F value, and the 4 T-states of the base SUB A,L are added to the 4
        # T-states of the ignored prefix fetch for 8 total.
        if sub_opcode == 0x95:
            return self._op_sub_a_index_l(prefix) + 4
        # DD 97 / FD 97 SUB A,A: one shared prefix-ignored path routes both
        # prefixed forms through the existing base ALU behavior (_op_alu_r
        # with the plain 0x97 sub-opcode, the SUB A,A form of the 0x80-0xBF
        # ALU block).  The prefix byte and the 0x97 sub-opcode were both
        # fetched by decode_and_execute, so PC already points past both bytes
        # and R has been bumped twice.  Neither form consumes a displacement
        # byte and neither is an indexed-memory form (index 6 would be (HL),
        # which 0x97 does not select): the index register is untouched,
        # the SUB writes F so Q latches the new F value, WZ stays unchanged,
        # and the 4 T-states of the base SUB A,A are added to the 4 T-states
        # of the ignored prefix fetch for 8 total.
        if sub_opcode == 0x97:
            return self._op_alu_r(0x97) + 4
        # DD 98 / FD 98 SBC A,B: one shared prefix-ignored path routes both
        # prefixed forms through the existing base ALU behavior (_op_alu_r
        # with the plain 0x98 sub-opcode, the SBC A,B form of the 0x80-0xBF
        # ALU block).  The prefix byte and the 0x98 sub-opcode were both
        # fetched by decode_and_execute, so PC already points past both bytes
        # and R has been bumped twice.  Neither form consumes a displacement
        # byte and neither is an indexed-memory form (index 6 would be (HL),
        # which 0x98 does not select): B and the index register are untouched,
        # the SBC writes F so Q latches the new F value, WZ stays unchanged,
        # and the 4 T-states of the base SBC A,B are added to the 4 T-states
        # of the ignored prefix fetch for 8 total.
        if sub_opcode == 0x98:
            return self._op_alu_r(0x98) + 4
        # DD 99 / FD 99 SBC A,C: one shared prefix-ignored path routes both
        # prefixed forms through the existing base ALU behavior (_op_alu_r
        # with the plain 0x99 sub-opcode, the SBC A,C form of the 0x80-0xBF
        # ALU block).  The prefix byte and the 0x99 sub-opcode were both
        # fetched by decode_and_execute, so PC already points past both bytes
        # and R has been bumped twice.  Neither form consumes a displacement
        # byte and neither is an indexed-memory form (index 6 would be (HL),
        # which 0x99 does not select): C and the index register are untouched,
        # the SBC writes F so Q latches the new F value, WZ stays unchanged,
        # and the 4 T-states of the base SBC A,C are added to the 4 T-states
        # of the ignored prefix fetch for 8 total.
        if sub_opcode == 0x99:
            return self._op_alu_r(0x99) + 4
        # DD 9A / FD 9A SBC A,D: one shared prefix-ignored path routes both
        # prefixed forms through the existing base ALU behavior (_op_alu_r
        # with the plain 0x9A sub-opcode, the SBC A,D form of the 0x80-0xBF
        # ALU block).  The prefix byte and the 0x9A sub-opcode were both
        # fetched by decode_and_execute, so PC already points past both bytes
        # and R has been bumped twice.  Neither form consumes a displacement
        # byte and neither is an indexed-memory form (index 6 would be (HL),
        # which 0x9A does not select): D and the index register are untouched,
        # the SBC writes F so Q latches the new F value, WZ stays unchanged,
        # and the 4 T-states of the base SBC A,D are added to the 4 T-states
        # of the ignored prefix fetch for 8 total.
        if sub_opcode == 0x9A:
            return self._op_alu_r(0x9A) + 4
        # DD 9B / FD 9B SBC A,E: one shared prefix-ignored path routes both
        # prefixed forms through the existing base ALU behavior (_op_alu_r
        # with the plain 0x9B sub-opcode, the SBC A,E form of the 0x80-0xBF
        # ALU block).  The prefix byte and the 0x9B sub-opcode were both
        # fetched by decode_and_execute, so PC already points past both bytes
        # and R has been bumped twice.  Neither form consumes a displacement
        # byte and neither is an indexed-memory form (index 6 would be (HL),
        # which 0x9B does not select): E and the index register are untouched,
        # the SBC writes F so Q latches the new F value, WZ stays unchanged,
        # and the 4 T-states of the base SBC A,E are added to the 4 T-states
        # of the ignored prefix fetch for 8 total.
        if sub_opcode == 0x9B:
            return self._op_alu_r(0x9B) + 4
        # DD 9C / FD 9C SBC A,IXH / SBC A,IYH: one shared prefix-selected path
        # routes both prefixed forms through the new _op_sbc_a_index_h helper,
        # which feeds the high byte of the prefix-selected index register (IX
        # for DD, IY for FD) into the ordinary SBC A operand/flag behavior --
        # the H slot of the 0x80-0xBF ALU block remapped to the index register
        # high byte.  The prefix byte and the 0x9C sub-opcode were both fetched
        # by decode_and_execute, so PC already points past both bytes and R has
        # been bumped twice.  Neither form consumes a displacement byte and
        # neither is an indexed-memory form: the complete selected index
        # register and WZ are untouched, the SBC writes F so Q latches the new
        # F value, and the 4 T-states of the base SBC A,H are added to the 4
        # T-states of the ignored prefix fetch for 8 total.
        if sub_opcode == 0x9C:
            return self._op_sbc_a_index_h(prefix) + 4
        # DD 9D / FD 9D SBC A,IXL / SBC A,IYL: one shared prefix-selected path
        # routes both prefixed forms through the new _op_sbc_a_index_l helper,
        # which feeds the low byte of the prefix-selected index register (IX
        # for DD, IY for FD) into the ordinary SBC A operand/flag behavior --
        # the L slot of the 0x80-0xBF ALU block remapped to the index register
        # low byte.  The prefix byte and the 0x9D sub-opcode were both fetched
        # by decode_and_execute, so PC already points past both bytes and R has
        # been bumped twice.  Neither form consumes a displacement byte and
        # neither is an indexed-memory form: the complete selected index
        # register and WZ are untouched, the SBC writes F so Q latches the new
        # F value, and the 4 T-states of the base SBC A,L are added to the 4
        # T-states of the ignored prefix fetch for 8 total.
        if sub_opcode == 0x9D:
            return self._op_sbc_a_index_l(prefix) + 4
        if sub_opcode in (0x09, 0x19, 0x29, 0x39):
            return self._op_add_index_rr(prefix, sub_opcode)
        if sub_opcode == 0x21:
            return self._op_ld_index_nn(prefix)
        if sub_opcode == 0x23:
            return self._op_inc_index(prefix)
        if sub_opcode == 0x2B:
            return self._op_dec_index(prefix)
        if sub_opcode == 0x34:
            return self._op_inc_index_mem(prefix)
        if sub_opcode == 0x35:
            return self._op_dec_index_mem(prefix)
        if sub_opcode == 0x36:
            return self._op_ld_index_mem_n(prefix)
        if sub_opcode in (0x46, 0x4E, 0x56, 0x5E, 0x66, 0x6E, 0x7E):
            return self._op_ld_r_index_mem(prefix, sub_opcode)
        if sub_opcode in (0x70, 0x71, 0x72, 0x73, 0x74, 0x75, 0x77):
            return self._op_ld_index_mem_r(prefix, sub_opcode)
        if sub_opcode == 0x86:
            return self._op_add_a_index_mem(prefix)
        # ADC A,(IX+d) / ADC A,(IY+d): one prefix-parametric dispatch covers
        # both DD 8E and FD 8E, routing through the established indexed ADC
        # helper _op_adc_a_index_mem (the FD prefix selects IY via _get_index,
        # and _index_displacement_addr consumes the signed displacement d --
        # e.g. DD 8E 02 ADC A,(IX+2) / FD 8E 02 ADC A,(IY+2) -- leaving the
        # effective address in WZ; the seam mirrors the sibling indexed
        # ADD/SUB/AND/XOR/OR/CP helpers).
        if sub_opcode == 0x8E:
            return self._op_adc_a_index_mem(prefix)
        # SUB A,(IX+d) / SUB A,(IY+d): one prefix-parametric dispatch covers
        # both DD 96 and FD 96, routing through the established indexed SUB
        # helper _op_sub_a_index_mem (the FD prefix selects IY via _get_index,
        # exactly the seam confirmed for FD 96 SUB A,(IY+2)).
        if sub_opcode == 0x96:
            return self._op_sub_a_index_mem(prefix)
        # SBC A,(IX+d) / SBC A,(IY+d): one prefix-parametric dispatch covers
        # both DD 9E and FD 9E, routing through the established indexed SBC
        # helper _op_sbc_a_index_mem (the FD prefix selects IY via _get_index,
        # and _index_displacement_addr consumes the signed displacement d --
        # e.g. DD 9E 02 SBC A,(IX+2) / FD 9E 02 SBC A,(IY+2) -- leaving the
        # effective address in WZ; the seam mirrors the sibling indexed
        # ADD/ADC/SUB/AND/XOR/OR/CP helpers).
        if sub_opcode == 0x9E:
            return self._op_sbc_a_index_mem(prefix)
        # AND A,(IX+d) / AND A,(IY+d): one prefix-parametric dispatch covers
        # both DD A6 and FD A6, routing through the established indexed AND
        # helper _op_and_a_index_mem (the FD prefix selects IY via _get_index,
        # and _index_displacement_addr consumes the signed displacement d --
        # e.g. FD A6 02 AND A,(IY+2) -- leaving the effective address in WZ;
        # the seam was confirmed for DD A6 AND A,(IX+2) and pinned for IY by
        # the FD A6 AND A,(IY+2) regression test).
        if sub_opcode == 0xA6:
            return self._op_and_a_index_mem(prefix)
        # XOR A,(IX+d) / XOR A,(IY+d): one prefix-parametric dispatch covers
        # both DD AE and FD AE, routing through the established indexed XOR
        # helper _op_xor_a_index_mem (the FD prefix selects IY via _get_index,
        # and _index_displacement_addr consumes the signed displacement d --
        # e.g. DD AE 02 XOR A,(IX+2) -- leaving the effective address in WZ;
        # the seam was confirmed for DD AE XOR A,(IX+2) and pinned for IY by
        # the FD AE XOR A,(IY+2) regression test).
        if sub_opcode == 0xAE:
            return self._op_xor_a_index_mem(prefix)
        # OR A,(IX+d) / OR A,(IY+d): one prefix-parametric dispatch covers
        # both DD B6 and FD B6, routing through the established indexed OR
        # helper _op_or_a_index_mem (the FD prefix selects IY via _get_index,
        # and _index_displacement_addr consumes the signed displacement d --
        # e.g. DD B6 02 OR A,(IX+2) -- leaving the effective address in WZ;
        # the seam was confirmed for DD B6 OR A,(IX+2) and pinned for IY by
        # the FD B6 OR A,(IY+2) regression test).
        if sub_opcode == 0xB6:
            return self._op_or_a_index_mem(prefix)
        # CP A,(IX+d) / CP A,(IY+d): one prefix-parametric dispatch covers
        # both DD BE and FD BE, routing through the established indexed CP
        # helper _op_cp_a_index_mem (the FD prefix selects IY via _get_index,
        # and _index_displacement_addr consumes the signed displacement d --
        # e.g. DD BE 02 CP A,(IX+2) -- leaving the effective address in WZ;
        # the seam mirrors the sibling indexed ADD/SUB/AND/XOR/OR helpers).
        if sub_opcode == 0xBE:
            return self._op_cp_a_index_mem(prefix)
        if sub_opcode == 0xE1:
            return self._op_pop_index(prefix)
        if sub_opcode == 0xE5:
            return self._op_push_index(prefix)
        if sub_opcode == 0xE9:
            return self._op_jp_index(prefix)
        # Restore PC to point at the sub-opcode byte: an unimplemented DD/FD
        # prefix consumes exactly one byte, exactly as the bare 0xDD/0xFD
        # opcode did before the index family existed.
        prefix_addr = (self.pc - 2) & 0xFFFF
        self.pc = (prefix_addr + 1) & 0xFFFF
        raise NotImplementedError(
            f"unhandled DD/FD opcode 0x{sub_opcode:02X} at PC 0x{prefix_addr:04X}"
        )

    def _op_halt(self) -> int:
        """HALT (0x76): pause the CPU until an interrupt is serviced.

        Sets the ``halted`` state flag so the machine loop stops issuing
        instructions.  No register or flag is modified -- the fetch has already
        advanced ``pc`` and bumped ``r`` -- and, since the F register is left
        untouched, Q is cleared exactly as the SingleStepTests oracle does
        (every 0x76 vector ends with ``q == 0``).
        """
        self.halted = True
        self._update_q(False)
        return 4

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

    def _op_rrd(self) -> int:
        """RRD (ED 0x67): rotate the (A low nibble, (HL)) pair right by 4 bits.

        ``WZ`` becomes ``HL + 1`` (the MEMPTR behaviour the SingleStepTests
        oracle models); the new (HL) is the old (HL) high nibble followed by
        the old A low nibble, and the new A low nibble is the old (HL) low
        nibble.  Flags: S/Z/P/V/X/Y from the new A, H/N cleared, C preserved.
        """
        addr = self._hl()
        self.wz = (addr + 1) & 0xFFFF
        data = self.read_byte(addr)
        self.write_byte(addr, ((data >> 4) | (self.a << 4)) & 0xFF)
        self.a = (self.a & 0xF0) | (data & 0x0F)
        self.f.n = 0
        self.f.h = 0
        self._set_parity(self.a)
        self._set_xysz(self.a)
        self._update_q(True)
        return 18

    def _op_rld(self) -> int:
        """RLD (ED 0x6F): rotate the (A low nibble, (HL)) pair left by 4 bits.

        ``WZ`` becomes ``HL + 1``; the new (HL) is the old (HL) low nibble
        followed by the old A low nibble, and the new A low nibble is the old
        (HL) high nibble.  Flags: S/Z/P/V/X/Y from the new A, H/N cleared,
        C preserved.
        """
        addr = self._hl()
        self.wz = (addr + 1) & 0xFFFF
        data = self.read_byte(addr)
        self.write_byte(addr, ((data << 4) | (self.a & 0x0F)) & 0xFF)
        self.a = (self.a & 0xF0) | (data >> 4)
        self.f.n = 0
        self.f.h = 0
        self._set_parity(self.a)
        self._set_xysz(self.a)
        self._update_q(True)
        return 18

    # ------------------------------------------------------------------
    # Block transfer and search group (ED 0xA0-0xB9)
    # ------------------------------------------------------------------
    # Flag semantics mirror the SingleStepTests/z80 generator
    # (z80_test_generator.js LDI/LDD/CPI/CPD/LDIR/LDDR/CPIR/CPDR) exactly.
    # LDI/LDD and CPI/CPD perform one step and leave PC past the
    # instruction; their repeated variants (LDIR/LDDR/CPIR/CPDR) rewind PC
    # by two when the loop must continue, so the next ``decode_and_execute``
    # call re-executes the instruction.  This is the cycle-accurate shape of
    # the real hardware: the repeat loop is broken into instruction
    # executions, which is also where an interrupt/halt can be serviced
    # between iterations.

    def _block_ld(self, increment: bool) -> bool:
        """LDI/LDD body: ``(DE) <- (HL)``, step both pointers, ``BC -= 1``.

        Returns True when the repeated variant must loop again (BC != 0).
        Flags: H and N cleared; P/V from ``BC - 1 != 0``; the undocumented
        X/Y bits copy bits 3 and 1 of the 8-bit sum ``A + (HL)``; S, Z and C
        are preserved (as the SingleStepTests oracle does).
        """
        src = self._hl()
        data = self.read_byte(src)
        dst = self._de()
        self.write_byte(dst, data)
        if increment:
            hl = (src + 1) & 0xFFFF
            de = (dst + 1) & 0xFFFF
        else:
            hl = (src - 1) & 0xFFFF
            de = (dst - 1) & 0xFFFF
        self.h = (hl >> 8) & 0xFF
        self.l = hl & 0xFF
        self.d = (de >> 8) & 0xFF
        self.e = de & 0xFF
        self.f.n = 0
        self.f.h = 0
        bc = (self._bc() - 1) & 0xFFFF
        self.f.pv = 1 if bc else 0
        self.b = (bc >> 8) & 0xFF
        self.c = bc & 0xFF
        self.f.x = ((self.a + data) & 0x08) >> 3
        self.f.y = ((self.a + data) & 0x02) >> 1
        return bc != 0

    def _block_cp(self, increment: bool) -> bool:
        """CPI/CPD body: compare ``A - (HL)``, step HL, ``BC -= 1``.

        Returns True when the repeated variant must loop again
        (BC != 0 and the compare result is non-zero).  ``WZ`` is stepped
        in the same direction first; N is set, H is the bit-4 borrow,
        P/V is ``BC - 1 != 0``, S/Z come from the 8-bit result and X/Y
        from bits 3/1 of ``result - H``; C is preserved.
        """
        src = self._hl()
        data = self.read_byte(src)
        if increment:
            self.wz = (self.wz + 1) & 0xFFFF
            hl = (src + 1) & 0xFFFF
        else:
            self.wz = (self.wz - 1) & 0xFFFF
            hl = (src - 1) & 0xFFFF
        self.h = (hl >> 8) & 0xFF
        self.l = hl & 0xFF
        result = (self.a - data) & 0xFF
        self.f.n = 1
        bc = (self._bc() - 1) & 0xFFFF
        self.f.pv = 1 if bc else 0
        self.b = (bc >> 8) & 0xFF
        self.c = bc & 0xFF
        self.f.h = ((self.a ^ data ^ result) & 0x10) >> 4
        self.f.x = ((result - self.f.h) & 0x08) >> 3
        self.f.y = ((result - self.f.h) & 0x02) >> 1
        self._set_sz(result)
        return bc != 0 and self.f.z == 0

    def _block_repeat(self) -> None:
        """Rewind PC and update WZ/X/Y for one repeated-variant loop step.

        ``PC`` was already advanced past the two opcode bytes by the fetch;
        rewinding it by two makes the next ``decode_and_execute`` call
        re-execute the instruction.  ``WZ`` becomes the rewound PC + 1 and
        the undocumented X/Y bits copy PC bits 11 and 13, exactly as the
        SingleStepTests oracle models the repeat cycle.
        """
        self.pc = (self.pc - 2) & 0xFFFF
        self.wz = (self.pc + 1) & 0xFFFF
        self.f.x = (self.pc >> 11) & 1
        self.f.y = (self.pc >> 13) & 1

    def _op_ldi(self) -> int:
        """LDI (ED 0xA0): 16 T-states."""
        self._block_ld(True)
        self._update_q(True)
        return 16

    def _op_ldd(self) -> int:
        """LDD (ED 0xA8): 16 T-states."""
        self._block_ld(False)
        self._update_q(True)
        return 16

    def _op_cpi(self) -> int:
        """CPI (ED 0xA1): 16 T-states."""
        self._block_cp(True)
        self._update_q(True)
        return 16

    def _op_cpd(self) -> int:
        """CPD (ED 0xA9): 16 T-states."""
        self._block_cp(False)
        self._update_q(True)
        return 16

    def _op_ldir(self) -> int:
        """LDIR (ED 0xB0): 21 T-states per loop step, 16 on the last one."""
        repeat = self._block_ld(True)
        if repeat:
            self._block_repeat()
        self._update_q(True)
        return 21 if repeat else 16

    def _op_lddr(self) -> int:
        """LDDR (ED 0xB8): 21 T-states per loop step, 16 on the last one."""
        repeat = self._block_ld(False)
        if repeat:
            self._block_repeat()
        self._update_q(True)
        return 21 if repeat else 16

    def _op_cpir(self) -> int:
        """CPIR (ED 0xB1): 21 T-states per loop step, 16 on the last one."""
        repeat = self._block_cp(True)
        if repeat:
            self._block_repeat()
        self._update_q(True)
        return 21 if repeat else 16

    def _op_cpdr(self) -> int:
        """CPDR (ED 0xB9): 21 T-states per loop step, 16 on the last one."""
        repeat = self._block_cp(False)
        if repeat:
            self._block_repeat()
        self._update_q(True)
        return 21 if repeat else 16

    # ------------------------------------------------------------------
    # Input/output group (0xDB/0xD3 and ED 0x40-0x7B, 0xA2-0xBB)
    # ------------------------------------------------------------------
    # Flag and WZ semantics mirror the SingleStepTests/z80 generator
    # (z80_test_generator.js IN/IN_a_in/IN_r_ic/IN_ic/OUT_ic_r/OUT_ic/
    # INI/IND/INIR/INDR/OUTI/OUTD/OTIR/OTDR) exactly, including the
    # undocumented X/Y bits, the post-repeat PV/H adjustment, and the
    # Ares-style quirk that the block-OUT port address uses the already
    # decremented B.  IN A,(n), OUT (n),A and all OUT (C),* leave the F
    # register untouched; IN r,(C) / IN (C) and the block instructions
    # rewrite it.

    def _in_flags(self, value: int) -> None:
        """IN r,(C) / IN (C) flag core: N/H cleared, PV parity, X/Y/S/Z from value."""
        self.f.n = 0
        self.f.h = 0
        self._set_parity(value)
        self._set_xysz(value)

    def _op_in_a_n(self) -> int:
        """IN A,(n) (0xDB): WZ <- A:n, A <- (WZ), WZ++; flags unaffected."""
        self.wz = (self.a << 8) | self._read_operand_byte()
        self.a = self.read_port(self.wz)
        self.wz = (self.wz + 1) & 0xFFFF
        self._update_q(False)
        return 11

    def _op_out_n_a(self) -> int:
        """OUT (n),A (0xD3): WZ <- A:n, (WZ) <- A, WZ low byte++; flags unaffected."""
        self.wz = (self.a << 8) | self._read_operand_byte()
        self.write_port(self.wz, self.a)
        self.wz = (self.wz & 0xFF00) | ((self.wz + 1) & 0xFF)
        self._update_q(False)
        return 11

    def _op_in_r_c(self, opcode: int) -> int:
        """IN r,(C) / IN (C) (ED 0x40/0x48/.../0x78): r <- (C); WZ <- BC+1.

        The 3-bit register field follows the 0x40 + rrr*8 encoding; field 6
        (ED 0x70) is the undocumented IN (C), which discards the value.
        """
        dest = (opcode >> 3) & 0x07
        self.wz = (self._bc() + 1) & 0xFFFF
        value = self.read_port(self._bc())
        self._in_flags(value)
        if dest != 6:  # IN (C) (ED 0x70) has no destination register
            self._write_reg(dest, value)
        self._update_q(True)
        return 12

    def _op_out_c_r(self, opcode: int) -> int:
        """OUT (C),r / OUT (C),0 (ED 0x41/0x49/.../0x79): (C) <- r; WZ <- BC+1.

        The 3-bit register field follows the 0x41 + rrr*8 encoding; field 6
        (ED 0x71) is the undocumented OUT (C),0 which writes 0x00 on the NMOS
        Z80 the vectors model (CMOS parts write 0xFF instead).
        """
        src = (opcode >> 3) & 0x07
        addr = self._bc()
        value = 0 if src == 6 else self._read_reg(src)
        self.write_port(addr, value)
        self.wz = (addr + 1) & 0xFFFF
        self._update_q(False)
        return 12

    def _block_ini(self, increment: bool) -> bool:
        """INI/IND body: ``B -= 1``, ``(HL) <- (C)``, step HL.

        Returns True when the repeated variant must loop again (B != 0).
        The port is read at the original BC; ``WZ`` is stepped to BC +/- 1
        first.  Flags: C from the ``((C +/- 1) + data)`` overflow, N from
        data bit 7, PV from parity of ``(((C +/- 1) + data) & 7) ^ B``
        (with B already decremented), X/Y/S/Z from the new B and H = C.
        """
        if increment:
            self.wz = (self._bc() + 1) & 0xFFFF
            data = self.read_port((self.wz - 1) & 0xFFFF)
            adj = (self.c + 1) & 0xFF
        else:
            self.wz = (self._bc() - 1) & 0xFFFF
            data = self.read_port((self.wz + 1) & 0xFFFF)
            adj = (self.c - 1) & 0xFF
        self._io_data = data
        self.b = (self.b - 1) & 0xFF
        self.write_byte(self._hl(), data)
        hl = (self._hl() + 1) & 0xFFFF if increment else (self._hl() - 1) & 0xFFFF
        self.h = (hl >> 8) & 0xFF
        self.l = hl & 0xFF
        carry = 1 if (adj + data) > 0xFF else 0
        self.f.c = carry
        self.f.n = (data >> 7) & 1
        self._set_parity(((adj + data) & 7) ^ self.b)
        self._set_xysz(self.b)
        self.f.h = carry
        return self.b != 0

    def _block_outi(self, increment: bool) -> bool:
        """OUTI/OUTD body: ``B -= 1``, ``(C) <- (HL)``, step HL.

        Returns True when the repeated variant must loop again (B != 0).
        Matching the SingleStepTests oracle (an Ares-derived quirk), the port
        address and ``WZ`` use BC *after* B has been decremented.  Flags: C
        from the ``(L' + data)`` overflow where L' is the already stepped L,
        N from data bit 7, PV from parity of ``((L' + data) & 7) ^ B`` (B
        already decremented), X/Y/S/Z from the new B and H = C.
        """
        hl = self._hl()
        data = self.read_byte(hl)
        self._io_data = data
        hl = (hl + 1) & 0xFFFF if increment else (hl - 1) & 0xFFFF
        self.h = (hl >> 8) & 0xFF
        self.l = hl & 0xFF
        self.b = (self.b - 1) & 0xFF
        addr = self._bc()
        self.write_port(addr, data)
        self.wz = (addr + 1) & 0xFFFF if increment else (addr - 1) & 0xFFFF
        carry = 1 if (self.l + data) > 0xFF else 0
        self.f.c = carry
        self.f.n = (data >> 7) & 1
        self._set_parity(((self.l + data) & 7) ^ self.b)
        self._set_xysz(self.b)
        self.f.h = carry
        return self.b != 0

    def _post_in_o_r(self) -> None:
        """Undocumented post-repeat flag adjustment for INIR/INDR/OTIR/OTDR.

        Called after ``_block_repeat`` has rewound PC and set WZ plus the
        X/Y bits from the rewound PC.  When C is set the P/V flag is toggled
        against the parity of ``B +/- 1`` and H is recomputed from the low
        nibble of B, otherwise P/V is toggled against the parity of ``B``.
        """
        self.f.x = (self.pc >> 11) & 1
        self.f.y = (self.pc >> 13) & 1
        if self.f.c:
            if self._io_data & 0x80:
                self.f.pv ^= 1 - self._parity((self.b - 1) & 7)
                self.f.h = 1 if (self.b & 0x0F) == 0 else 0
            else:
                self.f.pv ^= 1 - self._parity((self.b + 1) & 7)
                self.f.h = 1 if (self.b & 0x0F) == 0x0F else 0
        else:
            self.f.pv ^= 1 - self._parity(self.b & 7)

    def _op_ini(self) -> int:
        """INI (ED 0xA2): 16 T-states."""
        self._block_ini(True)
        self._update_q(True)
        return 16

    def _op_ind(self) -> int:
        """IND (ED 0xAA): 16 T-states."""
        self._block_ini(False)
        self._update_q(True)
        return 16

    def _op_outi(self) -> int:
        """OUTI (ED 0xA3): 16 T-states."""
        self._block_outi(True)
        self._update_q(True)
        return 16

    def _op_outd(self) -> int:
        """OUTD (ED 0xAB): 16 T-states."""
        self._block_outi(False)
        self._update_q(True)
        return 16

    def _op_inir(self) -> int:
        """INIR (ED 0xB2): 21 T-states per loop step, 16 on the last one."""
        repeat = self._block_ini(True)
        if repeat:
            self._block_repeat()
            self._post_in_o_r()
        self._update_q(True)
        return 21 if repeat else 16

    def _op_indr(self) -> int:
        """INDR (ED 0xBA): 21 T-states per loop step, 16 on the last one."""
        repeat = self._block_ini(False)
        if repeat:
            self._block_repeat()
            self._post_in_o_r()
        self._update_q(True)
        return 21 if repeat else 16

    def _op_otir(self) -> int:
        """OTIR (ED 0xB3): 21 T-states per loop step, 16 on the last one."""
        repeat = self._block_outi(True)
        if repeat:
            self._block_repeat()
            self._post_in_o_r()
        self._update_q(True)
        return 21 if repeat else 16

    def _op_otdr(self) -> int:
        """OTDR (ED 0xBB): 21 T-states per loop step, 16 on the last one."""
        repeat = self._block_outi(False)
        if repeat:
            self._block_repeat()
            self._post_in_o_r()
        self._update_q(True)
        return 21 if repeat else 16

    # ------------------------------------------------------------------
    # Jump, call, return and restart group
    # (0x18/0x20-0x38, 0xC0-0xFF, ED 0x45/0x4D/0x55/0x5D/0x65/0x6D/0x75/0x7D)
    # ------------------------------------------------------------------
    # WZ (MEMPTR) and stack semantics mirror the SingleStepTests/z80
    # generator (z80_test_generator.js JP_c_nn/JP_rr/JR_c_e/CALL_c_nn/
    # CALL_nn/RET/RET_c/RETI/RETN/RST_o) exactly: JP and CALL always load WZ
    # from the operand even when the condition fails; JR loads WZ from the
    # target only when taken; RET/RETI/RETN load WZ from the popped return
    # address; RST loads WZ from the vector; JP (HL) leaves WZ untouched.
    # None of the group writes the F register, so Q is cleared.  RETI and
    # RETN both copy IFF2 back into IFF1 (the SingleStepTests oracle models
    # them identically); RETN is the only instruction that "returns" while
    # restoring interrupt state.

    def _cond_true(self, cond: int) -> int:
        """Evaluate a 3-bit condition-code field (0=NZ, 1=Z, 2=NC, 3=C, 4=PO, 5=PE, 6=P, 7=M)."""
        if cond == 0:
            return self.f.z == 0
        if cond == 1:
            return self.f.z == 1
        if cond == 2:
            return self.f.c == 0
        if cond == 3:
            return self.f.c == 1
        if cond == 4:
            return self.f.pv == 0
        if cond == 5:
            return self.f.pv == 1
        if cond == 6:
            return self.f.s == 0
        return self.f.s == 1

    def _op_jr(self, opcode: int) -> int:
        """JR e (0x18) and JR cc,e (0x20/0x28/0x30/0x38)."""
        displacement = self._read_operand_byte()
        if displacement >= 0x80:
            displacement -= 0x100
        if opcode == 0x18:
            taken = True
        elif opcode == 0x20:
            taken = self.f.z == 0
        elif opcode == 0x28:
            taken = self.f.z == 1
        elif opcode == 0x30:
            taken = self.f.c == 0
        else:  # 0x38
            taken = self.f.c == 1
        if not taken:
            self._update_q(False)
            return 7
        self.wz = (self.pc + displacement) & 0xFFFF
        self.pc = self.wz
        self._update_q(False)
        return 12

    def _op_jp(self, opcode: int) -> int:
        """JP nn (0xC3) and JP cc,nn (0xC2/0xCA/0xD2/0xDA/0xE2/0xEA/0xF2/0xFA)."""
        self.wz = self._read_operand_word()
        if opcode == 0xC3 or self._cond_true((opcode >> 3) & 0x07):
            self.pc = self.wz
        self._update_q(False)
        return 10

    def _op_jp_hl(self) -> int:
        """JP (HL) (0xE9): ``PC <- HL``; WZ is not affected."""
        self.pc = self._hl()
        self._update_q(False)
        return 4

    def _op_ex_de_hl(self) -> int:
        """EX DE,HL (0xEB): swap the DE and HL register pairs.

        A pure register exchange: F and WZ (MEMPTR) are untouched and no
        memory is accessed; since the instruction does not write the F
        register, Q is cleared.
        """
        de = self._de()
        self.d = self.h
        self.e = self.l
        self.h = (de >> 8) & 0xFF
        self.l = de & 0xFF
        self._update_q(False)
        return 4

    def _op_call(self, opcode: int) -> int:
        """CALL nn (0xCD) and CALL cc,nn (0xC4/0xCC/0xD4/0xDC/0xE4/0xEC/0xF4/0xFC)."""
        self.wz = self._read_operand_word()
        if opcode != 0xCD and not self._cond_true((opcode >> 3) & 0x07):
            self._update_q(False)
            return 10
        self._push_word(self.pc)
        self.pc = self.wz
        self._update_q(False)
        return 17

    def _op_ret(self) -> int:
        """RET (0xC9): pop the return address into PC/WZ."""
        self.wz = self._pop_word()
        self.pc = self.wz
        self._update_q(False)
        return 10

    def _op_ret_cc(self, opcode: int) -> int:
        """RET cc (0xC0/0xC8/0xD0/0xD8/0xE0/0xE8/0xF0/0xF8)."""
        if not self._cond_true((opcode >> 3) & 0x07):
            self._update_q(False)
            return 5
        self.wz = self._pop_word()
        self.pc = self.wz
        self._update_q(False)
        return 11

    def _ret_iff(self) -> int:
        """RETI/RETN body: pop the return address and restore IFF1 from IFF2."""
        self.wz = self._pop_word()
        self.pc = self.wz
        self.iff1 = self.iff2
        self._update_q(False)
        return 14

    def _op_retn(self) -> int:
        """RETN (ED 0x45/0x55/0x65/0x75): 14 T-states."""
        return self._ret_iff()

    def _op_reti(self) -> int:
        """RETI (ED 0x4D/0x5D/0x6D/0x7D): 14 T-states."""
        return self._ret_iff()

    def _op_rst(self, opcode: int) -> int:
        """RST p (0xC7/0xCF/0xD7/0xDF/0xE7/0xEF/0xF7/0xFF)."""
        self._push_word(self.pc)
        self.wz = ((opcode >> 3) & 0x07) << 3
        self.pc = self.wz
        self._update_q(False)
        return 11
