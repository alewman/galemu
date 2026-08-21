# Z80 instruction-core API

The runtime surface is deliberately small: `Z80CPU` and `Flags` are available
from both `z80` and the historical `z80.cpu` module.  The existing flag-mask
constants remain exported for compatibility.  Private modules whose names begin
with an underscore are implementation details, and `z80_test_utils` is vector
test support rather than runtime API.

## Minimal host

[`examples/minimal_z80_host.py`](../examples/minimal_z80_host.py) is an
executable example.  It subclasses `Z80CPU`, supplies flat 64 KiB memory and
deliberately inert 64 KiB I/O storage, loads `LD A,2Ah; INC A`, executes two
instructions, and observes both `A` and each returned T-state count.  Its four
host methods demonstrate the required masking:

- `read_byte(addr)` and `read_port(addr)` mask addresses to 16 bits and return
  byte values;
- `write_byte(addr, value)` and `write_port(addr, value)` mask addresses to 16
  bits and values to 8 bits.

Real hosts may map addresses to devices instead of bytearrays, but the same
contract applies.  Exceptions raised by host methods propagate to the caller.

## State and execution

Construction initializes processor registers and internal modeled state to
zero, with interrupt flip-flops and `halted` false.  This includes alternate
registers, `R`, WZ/MEMPTR, and Q because the validation oracle observes them.
The host owns memory, devices, and reset policy.  There is intentionally no
method that silently resets only part of a host-plus-CPU system; construct a new
host instance for the package-defined initial state or explicitly restore the
state required by the host.

`step()` executes one instruction and returns its documented T-state total.
T-states are instruction-level accounting, not a claim of cycle-accurate bus
signals.  `decode_and_execute()` remains a supported historical compatibility
name and has identical behavior.  Public state remains directly readable and
writable; no snapshot object was added because the existing contract is clear
and an additional state abstraction was not required by a current consumer.

External interrupt acceptance and service, the EI-delay lifecycle, HALT wakeup,
bus-cycle callbacks, memory contention, and device scheduling remain outside
this instruction-core package.

## Compatibility decisions

The pre-change import audit found runtime code and tests importing
`z80.cpu.Z80CPU`, `z80.cpu.Flags`, and flag constants, while `z80.__init__`
already re-exported the same objects.  It also found the validation suite
importing `z80_test_utils`.  Therefore:

- both `z80` and `z80.cpu` import paths are preserved;
- existing flag-mask exports are preserved;
- `step()` is additive, and `decode_and_execute()` is not renamed or removed;
- direct state access remains supported; and
- the vector harness remains test support and is not re-exported by `z80`.

The existing named regression tests directly witness Q-sensitive `SCF`/`CCF`,
WZ-high-byte X/Y flags for indexed `BIT`, DDCB/FDCB register destinations,
opcode-fetch versus operand-read effects on `R`, intentionally ignored DD/FD
forms, and the ZEX runner's narrow startup and BDOS 2/9 boundary.  Those tests
were retained rather than duplicated.
