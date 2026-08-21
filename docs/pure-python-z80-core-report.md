# Pure-Python Z80 Core: Implementation and Certification Report

## Claim and scope

Galemu now contains a reusable, pure-Python Z80 **instruction core** with a strong, reproducible validation record:

> **SingleStep-complete, ZEXDOC/ZEXALL-certified pure-Python Z80 instruction core.**

The claim is deliberately narrow. `src/z80/` has no compiled execution core or native CPU dependency; `Z80CPU` delegates memory and I/O to a host subclass. It is suitable for reuse in another machine emulator. The evidence supports instruction semantics, state transitions, and long sequences of executed instructions. It does not yet certify a complete Z80 machine lifecycle, cycle-by-cycle bus signaling, contention, or external interrupt service.

No historical claim such as "the world's first pure-Python Z80 emulator" is made here. A search found incomplete Python projects and Python interfaces to native cores, but proving historical primacy would require a broader maintained research survey. The defensible distinction is the combination of pure-Python implementation and the documented validation evidence below.

## Why build a core instead of depend on one

Galemu needs to run a real Galaxian ROM. A Z80 core that is merely plausible would turn later video/input/debugging work into guesswork. The initial plan therefore treated CPU correctness as an isolated prerequisite, before the arcade memory map, Pygame, or ROM execution were introduced.

Existing options did not meet the project constraint. One public Python core described itself as incomplete; another exposed Python bindings around a C core. Instead of assuming an implementation was correct because it existed, the project used the MIT-licensed `SingleStepTests/z80` corpus as an executable oracle and implemented the core by semantic instruction families.

This architectural choice made correctness a measurable state-transition problem instead of a collection of manually chosen smoke programs.

## Core design

The public API remains intentionally small:

- `Z80CPU` owns processor state and instruction execution;
- a host provides `read_byte`, `write_byte`, `read_port`, and `write_port`; and
- the core returns T-state totals but does not emulate external bus cycles.

The implementation was split behind that stable API into focused private instruction-family modules: core state/flags, dispatch, loads, ALU, rotates, control flow, block operations, I/O, index operations, and index dispatch. This keeps the core reusable without tying it to Galaxian hardware and keeps a difficult instruction set understandable by semantic family.

The test adapters are separate as well. `VectorCPU` supplies flat 64 KiB memory and vector-directed I/O so an initial state can execute once and be compared to an oracle final state. The ZEX runner supplies a minimal CP/M harness, leaving all CP/M behavior out of the CPU itself.

## Verification ladder

### 1. One-step vector oracle

The repository carries the complete supplied `SingleStepTests/z80` vector surface: **1,604 opcode and prefix files**, each with **1,000 initial-to-final CPU-state cases**. That is **1,604,000** state transitions across base, CB, ED, DD, FD, DDCB, and FDCB instruction forms.

The final result was:

```text
1604 passed, 0 skipped, 0 failed
```

These are not only opcode-result checks. The harness verifies registers, flags, alternate registers, selected RAM effects, I/O ordering, refresh register `R`, WZ/MEMPTR, Q, interrupt-mode state, and returned T-state counts where the vector model exposes them. It deliberately does not claim a cycle-by-cycle pin/bus trace simulator.

### 2. Full-program torturers

Single-step vectors are necessary but do not show that state carries correctly through billions of instruction boundaries. The core therefore ran the classic ZEX CP/M exercisers using the real core in a headless harness:

| Exerciser | Focus | Result |
| --- | --- | --- |
| ZEXDOC | Documented instruction and flag behavior | Every printed group `OK`; `Tests complete` |
| ZEXALL | ZEXDOC coverage plus undocumented X/Y flag bits | Every printed group `OK`; `Tests complete` |

Each full run executed **5,764,169,474 instructions** and accumulated **46,734,975,782 returned T-states** under CPython. ZEXDOC took 5,716.9 seconds (95.3 minutes); ZEXALL took 5,856.6 seconds (97.6 minutes). The upstream programs compare generated checksums against real-Z80-derived expected values, so success means the long sequence reached the exerciser's own CRC-based completion checks without an error report.

Program provenance and SHA-256 hashes are preserved in the companion [core validation record](z80-core-validation.md). The GPL-licensed binaries are intentionally not vendored.

## Difficult implementation problems and their solutions

The work was not a straightforward mnemonic-to-Python translation. The highest-value discoveries were about architectural state that is easy to omit when implementing an instruction from a quick reference.

### Indexed prefix families are semantic systems

DD/FD prefixes are not simply replacing `HL` with `IX` or `IY`. Some prefixed forms are ignored by the Z80, some are true indexed forms, and DDCB/FDCB instructions contain a displacement and a fourth opcode byte with its own behavior. The implementation therefore built shared prefix dispatch and indexed helpers rather than adding isolated special cases.

The vectors exposed several non-obvious facts:

- the final DDCB/FDCB byte is an operand read, not an opcode fetch for refresh counting purposes;
- rotate/shift/RES/SET destinations in indexed CB forms are ordinary B/C/D/E/H/L/A registers, not IXH/IXL or IYH/IYL; and
- indexed `BIT` forms source undocumented X/Y flags from the high byte of WZ/MEMPTR, not from the tested value.

Those details are exactly the kind of errors a game may hide for a long time and a vector oracle identifies immediately.

### WZ/MEMPTR, Q, and undocumented X/Y flags are observable behavior

The core models the WZ/MEMPTR latch and a Q latch recording whether the prior instruction modified flags. They are not decorative state fields. They affect observable results in indexed BIT instructions, block instructions, and undocumented `SCF`/`CCF` flag behavior.

`SCF`/`CCF` illustrates the project method. Familiar flag descriptions were insufficient, so the exact generator/oracle behavior was inspected, implemented using prior Q state, and verified against actual vectors. The DD/FD-prefixed exception was explicit rather than inferred from a generic prefix rule.

The resulting guidance is recorded in [undocumented behavior notes](z80-undocumented-behavior.md), so future work does not repeatedly rediscover the same semantics through broad generator-source reads.

### Test infrastructure is part of the product's truthfulness

At the start of staged implementation, the vector runner treated an unimplemented opcode as an ordinary test failure. That made a deliberately partial stage look permanently broken and hid the real difference between "incorrect implementation" and "not implemented yet." The harness was changed to classify complete vector matches as pass, a file containing only unimplemented opcodes as skip, and any real mismatch as fail. That contract was named and unit-tested so later automated work could not plausibly revert it without a failing test.

As more instruction forms became implemented, old skeleton tests using formerly unsupported opcodes also needed adjustment to remain genuine error-path tests. Test fixtures encode an implementation boundary and must change when that boundary changes.

### ZEX required a machine adapter, not CPU compromises

ZEX programs are CP/M `.COM` files, not raw instructions that start on a zeroed bare machine. The dedicated `z80.zex` harness provides exactly the small environment the exercisers use:

- flat 64 KiB RAM and load address `0x0100`;
- CP/M warm-boot and BDOS entry conventions;
- BDOS function 2 (one console character) and function 9 (`$`-terminated string); and
- a finite instruction budget and captured output/accounting.

An initial run revealed a real startup convention: ZEX loads its stack pointer from address `0x0006`, which a zero-filled test machine had left invalid. The harness now seeds that address with a high-memory stack location. This was a harness correction, not an instruction-core semantic change. Targeted tests cover BDOS output, unsupported functions, and finite-budget failure.

## Reproduction

The normal project suite validates the carried SingleStep corpus. For the long-running optional integration tests, obtain `zexdoc.com` and `zexall.com` from the upstream `agn453/ZEXALL` distribution, place them outside the repository, point `GALEMU_ZEX_DIR` at that directory, and run:

```text
python -m pytest tests/test_zex_integration.py -m integration -q
```

The integration suite intentionally uses a finite 10,000,000,000-instruction budget. It is opt-in because both complete runs take roughly 1.5 hours each under CPython. The exact executable hashes, results, and scope statement are in [z80-core-validation.md](z80-core-validation.md).

## What the result does and does not establish

The project has strong independent evidence for the instruction core:

- exhaustive supplied single-step state vectors are clean;
- documented ZEX CRC groups are clean; and
- undocumented-flag ZEX CRC groups are clean.

That evidence is substantially stronger than "a ROM booted" or "a handful of test programs ran." It remains different from a complete machine claim. The following are outside the current certification boundary:

- external interrupt acceptance/service and full EI-delay lifecycle behavior;
- HALT wakeup due to an interrupt;
- cycle-by-cycle external bus signaling, memory contention, and device timing;
- a general CP/M implementation; and
- a complete Galaxian hardware emulator.

Those can be built on top of this core as separate, testable layers. Keeping them separate is intentional: the verified instruction engine remains useful even when a future host needs different timing, memory, I/O, or interrupt policy.

## Related records

- [Z80 core validation record](z80-core-validation.md) — exact certification data, binary hashes, and scope boundary.
- [Undocumented behavior notes](z80-undocumented-behavior.md) — Q, WZ/MEMPTR, X/Y, and vector-first research guidance.
- [Build approach](build-approach.md) — Galaxian staging and the reason this core was isolated before hardware work.
