# Standalone Z80 Reference Core: Publication Plan

## Decision

Before beginning Galaxian hardware integration, turn `src/z80/` into a standalone, pure-Python Z80 **reference instruction core**. Publish the core first without requiring a general CP/M machine, RC2014 emulator, terminal, Pygame, ROM set, or device model.

This is the right boundary because the strongest completed work is the CPU's validation story:

- 1,604 complete `SingleStepTests/z80` opcode/prefix vector files, 1,000 state transitions each;
- ZEXDOC completed with every reported group `OK`; and
- ZEXALL completed with every reported group `OK`.

A machine wrapper would be useful later, but it is a different concern. Bundling one into the first public release would add interrupt, UART, timing, disk, or CP/M policy questions and weaken the simple statement of what is already certified.

## Intended release identity

The repository should describe itself as:

> A readable, pure-Python Z80 instruction-core reference implementation, validated against the complete local SingleStepTests corpus and the ZEXDOC/ZEXALL CRC exercisers.

It should not claim:

- to be the first pure-Python Z80 implementation;
- to be a cycle-accurate Z80 bus simulator;
- to implement a complete Z80 machine, CP/M system, RC2014, or Galaxian board; or
- that passing ZEX alone proves every external interrupt, HALT wakeup, contention, or device-timing behavior.

The existing [core validation record](z80-core-validation.md) is the canonical evidence and scope statement. The [achievement report](pure-python-z80-core-report.md) is the implementation narrative.

## What to publish

### Runtime package

Publish only the reusable processor package:

```text
src/<final_package_name>/
    __init__.py
    cpu.py                 # Stable public API
    _core.py               # Private implementation families
    _flags.py
    _dispatch.py
    _loads.py
    _alu.py
    _rotate.py
    _control.py
    _blocks.py
    _io.py
    _index.py
    _index_dispatch.py
```

The public package needs one explicit, documented contract:

- `Z80CPU` is an abstract processor whose host implements byte memory and I/O
  reads/writes;
- executing one instruction returns its T-state count;
- no external bus-cycle callback, contention policy, interrupt-acknowledgment
  bus cycle, or device scheduler is implied; and
- WZ/MEMPTR, Q, undocumented X/Y flags, and refresh state are intentionally
  part of the core state model because the validation corpus observes them.

Before extraction, give the one-instruction entry point a publication-quality
public name such as `step()`. If `decode_and_execute()` is retained for
compatibility, make it a documented alias or clearly mark it as the historical
name. Do not force consumers to call private helpers such as `_pop_word()` or
`_hl()`.

### Validation kit, separate from runtime

Keep these outside the package runtime surface:

```text
tests/
    vectors/               # test harness, not necessarily vector payloads
    test_cpu_*.py
    test_zex_runner.py
validation/
    zex_runner.py          # minimal CP/M convention and BDOS 2/9 adapter
scripts/
    fetch_test_vectors.py  # pinned upstream revision and integrity check
    fetch_zex.py           # optional: download directions/checksum verification
```

The ZEX runner is worth publishing because it makes the certification claim
reproducible. Its documentation must say precisely that it implements only the
ZEX-used CP/M startup/BDOS surface, not CP/M itself.

A tiny in-memory `ExampleMachine` may be included only as executable API
example/test support. It must not become a competing generic computer model.

## Cleanup and refactor sequence

Refactor in Galemu first, under the existing full oracle. Extract only after a
clean, stable snapshot exists. Each change below must preserve the full vector
result before the next begins.

### Phase 0: Freeze a known-good baseline

1. Tag the current certified core commit before refactoring.
2. Preserve [z80-core-validation.md](z80-core-validation.md), including the
   executable hashes, exact results, and scope limits.
3. Record the exact SingleStepTests upstream revision used by the local corpus.
4. Keep the historical full ZEXDOC/ZEXALL console transcripts or a compact
   signed/hashed result artifact outside the distributable package.

**Gate:** `python -m pytest -q`, Ruff, and `git diff --check` are clean; the
suite's local vector result remains 1,604 files / 1,604,000 cases.

### Phase 1: Define and test the consumer-facing API

1. Add a concise top-level package README example with a small concrete
   bytearray-backed machine.
2. Document initialization, reset semantics, the public state fields, one-step
   execution, T-state return values, memory/I/O address masking, and errors.
3. Decide whether state mutation remains direct attribute access or gains an
   explicit `CPUState` snapshot/restore value object. A snapshot is useful for
   debuggers and host tests, but only add it if it has a small, unambiguous
   contract.
4. Add a typed `Protocol` or explicit documentation for the bus boundary only
   if it clarifies rather than complicates the existing abstract-subclass API.
5. Ensure package exports are intentional. Private implementation modules must
   remain private; validation helpers must not become runtime API by accident.

**Gate:** focused public-API tests plus the complete vector suite remain green.

### Phase 2: Refactor for readability without semantic churn

The existing mixin split is already a strong starting point. The next pass is
not a rewrite of opcode logic. Prefer small mechanical improvements:

- remove duplicated decode/index-dispatch decisions only where tests show the
  behavior remains identical;
- replace unexplained integer selector values with local named constants or
  narrow typed helpers where that improves instruction-family readability;
- standardize docstrings around fetch versus operand-read behavior, especially
  refresh-register effects;
- document the few intentional private escape hatches used by the validation
  harness, then eliminate them from examples; and
- turn especially subtle semantics into direct named tests in addition to their
  vector coverage: Q-sensitive `SCF`/`CCF`, WZ-sourced indexed `BIT` X/Y,
  DDCB/FDCB destination registers, and `R` update behavior.

Do not replace proven straightforward dispatch code with a clever generated
opcode table unless it reduces real duplication and preserves debuggability.
The current value is inspectability plus oracle evidence, not code golf.

**Gate:** after every commit, all vectors pass. After a coherent refactor batch,
run both optional ZEX programs again; no change to the documented certification
result is acceptable.

### Phase 3: Make validation reproducible and legally clean

1. Adopt an explicit license for code written in this project. MIT is the
   pragmatic default for a reference core, but this is a release-owner decision
   and must be made before publication.
2. Add `LICENSE`, `NOTICE`/third-party attribution, `SECURITY.md`,
   `CONTRIBUTING.md`, and a small changelog.
3. State that `SingleStepTests/z80` is an external MIT-licensed test corpus;
   record its source URL, pinned revision, fetch procedure, and license.
4. State that ZEXDOC/ZEXALL binaries are GPL-licensed external artifacts and
   are intentionally not bundled. Preserve their source URL, executable
   SHA-256 values, and opt-in reproduction steps.
5. Do not publish Galaxian ROMs or any ROM-derived artifacts in the standalone
   repository.
6. Move the vector harness from `src/z80_test_utils.py` to test/validation
   support during extraction so the installable runtime has no test-only module.

**Gate:** a clean clone can run fast unit tests without external downloads;
fetching the documented vector corpus enables the complete vector gate; fetching
ZEX separately enables the optional long integration gate.

### Phase 4: Create the standalone repository and package release

Create a new repository from the cleaned snapshot rather than making Galemu's
entire history and arcade assets the public package history. Preserve provenance
in the README and release notes, linking back to the originating Galemu commit
and validation record.

The initial repository should contain:

```text
README.md
LICENSE
NOTICE
pyproject.toml
src/<final_package_name>/
tests/
docs/validation.md
docs/undocumented-behavior.md
docs/ai-assisted-development.md
scripts/
```

Use a package/repository name selected only after checking PyPI and GitHub
availability. Avoid a generic name already associated with an existing Z80
project. Keep the first release version conservative, such as `0.1.0`, while
external API feedback arrives.

**Gate:** build a wheel and source distribution, install each into a clean
virtual environment, run a small documented host example, and run the fast test
suite. Publish only after the standalone checkout reproduces the validation
instructions exactly.

### Phase 5: Continuous verification

A normal CI job should run lint, type checking if adopted, unit tests, and the
full vector corpus when it can be fetched/cached legally and reproducibly.

ZEXDOC and ZEXALL are too slow for an ordinary pull-request gate under CPython.
Keep them as a manually dispatched or scheduled certification workflow with:

- finite instruction budget;
- recorded binary hashes;
- captured result artifact; and
- an explicit statement of platform and interpreter version.

The full long runs should be repeated for release candidates and semantic-core
changes, not for documentation-only changes.

## The AI origin story

Include a short, factual page such as `docs/ai-assisted-development.md`. It
should be neither an apology nor a marketing claim. It should explain:

1. an agentic runner decomposed the original staged task and surfaced real
   runner/test-harness failures under a long live workload;
2. the final implementation was developed against an independent vector oracle,
   with direct human-supervised correction when agent retries were no longer
   productive; and
3. the resulting code is not trusted because AI produced it. It is trusted only
   to the stated extent because reproducible independent tests passed.

That is more interesting and more credible than a generic "AI wrote this"
statement. The validation architecture is the story.

## Deferred examples

Do **not** block publication on any of these:

- RC2014 or generic CP/M machine;
- UART/terminal emulator;
- disk controller;
- interrupt-driven monitor;
- performance optimization through Cython, Rust, PyPy, or C extensions;
- Galaxian memory map, video, sound, ROM, or input work.

After the reference core is released, a minimal `examples/` machine or a
separate RC2014/CP-M companion can show integration. It should consume the
published core as a user would, which is better evidence that the API is usable
than hiding the example inside the core's validation harness.

## Recommended immediate next action

Start **Phase 0 and Phase 1**, not Galaxian stage 1: tag the certified baseline,
write the intended public API contract, and add a tiny host example plus focused
API tests. Then perform small, oracle-preserving cleanup commits. Only split to
a new standalone repository after the API and validation-kit boundaries are
stable.
