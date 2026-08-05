"""Z80 CPU core: register and flag state skeleton.

Stage 0 of the Galaxian emulator (see docs/build-approach.md): a hand-rolled
Z80 interpreter that will be validated against the SingleStepTests/z80 JSON
vectors.  This module contains only the *skeleton*: the full register file,
the flag register (including the undocumented X/Y bits), the undocumented Q
flag and WZ (MEMPTR) register, the memory-bus abstract interface, and a
``decode_and_execute`` stub.  Actual opcode implementations are added in
later tasks.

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
      ``pc``, and dispatches it.  Raises ``NotImplementedError`` until
      opcodes are implemented.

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

        Returns the number of T-states consumed once opcodes are implemented.
        The skeleton implements no opcodes yet, so every call raises
        ``NotImplementedError`` after advancing ``pc``.
        """
        opcode = self.read_byte(self.pc)
        self.pc = (self.pc + 1) & 0xFFFF
        raise NotImplementedError(
            f"unhandled opcode 0x{opcode:02X} at PC 0x{(self.pc - 1) & 0xFFFF:04X}"
        )
