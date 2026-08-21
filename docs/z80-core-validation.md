# Z80 Core Validation Record

The pure-Python `z80` package under `src/z80/` is deliberately isolated from
Galaxian hardware. Its public `Z80CPU` API delegates memory and I/O to a host
subclass, allowing the same instruction core to be reused in another machine.

## Proven instruction-level coverage

The repository carries the complete expected
[SingleStepTests/z80](https://github.com/SingleStepTests/z80) file surface:
1,604 opcode and prefix variants, each containing 1,000 initial-to-final CPU
state vectors. The normal test suite verifies every supplied case, including
base, CB, ED, DD, FD, DDCB, and FDCB forms.

These vectors verify architectural state and instruction effects, including
registers, flags, RAM effects, I/O ordering, `R`, WZ/MEMPTR, Q, alternate
registers, and returned T-state counts. They do **not** make the core a
cycle-by-cycle external-bus simulator.

## ZEXDOC certification — 2026-08-21

The core also completed the upstream ZEXDOC CP/M exerciser with no reported
CRC errors. ZEXDOC validates long, stateful instruction sequences against CRCs
obtained from a real Z80 and checks documented flags.

| Field | Result |
| --- | --- |
| Upstream distribution | [agn453/ZEXALL](https://github.com/agn453/ZEXALL) |
| Program | `zexdoc.com` |
| Binary SHA-256 | `34923A7ED82285D3038B2D54BD64899E12173EEBB61F9D07B4FC72E78AF2AE8F` |
| Result | `Tests complete`; every printed test group reported `OK` |
| Executed instructions | 5,764,169,474 |
| Returned T-states | 46,734,975,782 |
| Wall time | 5,716.9 seconds (95.3 minutes) under CPython |

## ZEXALL certification — 2026-08-21

The same core completed the upstream ZEXALL companion exerciser with no
reported CRC errors. ZEXALL extends the documented checks to the Z80's
undocumented X/Y flag bits.

| Field | Result |
| --- | --- |
| Upstream distribution | [agn453/ZEXALL](https://github.com/agn453/ZEXALL) |
| Program | `zexall.com` |
| Binary SHA-256 | `6E2DA55147A04F28D303D5DA6A1E6B771557AC244653590A0F24A2D39C8537E8` |
| Result | `Tests complete`; every printed test group reported `OK` |
| Executed instructions | 5,764,169,474 |
| Returned T-states | 46,734,975,782 |
| Wall time | 5,856.6 seconds (97.6 minutes) under CPython |

The GPL-2.0 upstream binaries are intentionally not vendored. The test runner
in `z80.zex` supplies only the CP/M startup convention plus the ZEX-used BDOS
console services; it is not a general CP/M implementation.

## Reproducing ZEX runs

Download `zexdoc.com` and `zexall.com` from the upstream distribution into an
external directory, set `GALEMU_ZEX_DIR` to that directory, and run:

    python -m pytest tests/test_zex_integration.py -m integration -q

The tests use a finite 10,000,000,000-instruction budget. They are opt-in
because each full run is deliberately long under CPython.

## Post-refactor recertification — 2026-08-21

After the publication-boundary cleanup and the profiled ED dispatch
optimization at commit `52f94cf`, both external programs were rerun together
through the optional integration suite:

```text
python -m pytest tests/test_zex_integration.py -m integration -q --durations=2
```

Environment: CPython 3.12.10 on `Windows-11-10.0.26200-SP0`.  The suite kept
its encoded 10,000,000,000-instruction budget.  The executable hashes matched
the certified programs above exactly:

- ZEXDOC: `34923A7ED82285D3038B2D54BD64899E12173EEBB61F9D07B4FC72E78AF2AE8F`
- ZEXALL: `6E2DA55147A04F28D303D5DA6A1E6B771557AC244653590A0F24A2D39C8537E8`

Result: `2 passed in 11028.71s (3:03:48)`.  ZEXDOC took 5,465.39 seconds and
ZEXALL took 5,563.26 seconds.  Each test passed only after its runner observed
the exerciser's `Tests complete` result with no `ERROR ****` report, preserving
the documented all-`OK` certification boundary.

## PyPy recertification — 2026-08-21

The same unmodified core and certified executable hashes were independently
rerun through the same optional integration suite under PyPy 7.3.20 (Python
3.11.13, 64-bit Windows). `PYTHONPATH` was set to `src`, and
`GALEMU_ZEX_DIR` pointed to the external directory containing the two hashed
upstream binaries:

```text
pypy -m pytest tests/test_zex_integration.py -m integration -q --durations=2
```

Result: `2 passed in 677.50s (0:11:17)`. ZEXDOC took 345.50 seconds and
ZEXALL took 331.88 seconds. As in the CPython run, each test completed only
after observing `Tests complete` with no `ERROR ****` report. This confirms the
complete long-sequence certification boundary on both CPython and PyPy; it does
not change the scope limits below.

## Remaining scope boundary

This evidence supports calling the package a **SingleStep-complete,
ZEXDOC/ZEXALL-certified pure-Python Z80 instruction core**. It does not yet
certify a complete Z80 machine subsystem: external interrupt acceptance and
service, EI-delay behavior, HALT wakeup, and cycle-by-cycle bus
signaling/contention are separate CPU-lifecycle or machine-layer work.