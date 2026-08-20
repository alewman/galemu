"""Public Z80 CPU API.

Implementation details are split across private instruction-family mixins. This
module remains the stable import surface for ``Z80CPU``, ``Flags``, and flag masks.
"""

from abc import ABC, abstractmethod

from z80._alu import ALUMixin
from z80._blocks import BlockMixin
from z80._control import ControlMixin
from z80._core import CoreMixin
from z80._dispatch import DispatchMixin
from z80._flags import (
    FLAG_C,
    FLAG_H,
    FLAG_N,
    FLAG_PV,
    FLAG_S,
    FLAG_X,
    FLAG_Y,
    FLAG_Z,
    Flags,
)
from z80._index import IndexMixin
from z80._index_dispatch import IndexDispatchMixin
from z80._io import IOMixin
from z80._loads import LoadMixin
from z80._rotate import RotateBitMixin

# Preserve the historical public identity even though the implementation lives
# in a private module.
Flags.__module__ = __name__

__all__ = [
    "FLAG_C",
    "FLAG_H",
    "FLAG_N",
    "FLAG_PV",
    "FLAG_S",
    "FLAG_X",
    "FLAG_Y",
    "FLAG_Z",
    "Z80CPU",
    "Flags",
]


class Z80CPU(
    DispatchMixin,
    IndexDispatchMixin,
    IndexMixin,
    LoadMixin,
    ALUMixin,
    RotateBitMixin,
    BlockMixin,
    IOMixin,
    ControlMixin,
    CoreMixin,
    ABC,
):
    """Abstract Z80 processor with memory and I/O supplied by subclasses."""

    @abstractmethod
    def read_byte(self, addr: int) -> int:
        """Read one byte from the 16-bit memory address space."""

    @abstractmethod
    def write_byte(self, addr: int, value: int) -> None:
        """Write one byte to the 16-bit memory address space."""

    @abstractmethod
    def read_port(self, addr: int) -> int:
        """Read one byte from the 16-bit I/O port address space."""

    @abstractmethod
    def write_port(self, addr: int, value: int) -> None:
        """Write one byte to the 16-bit I/O port address space."""
