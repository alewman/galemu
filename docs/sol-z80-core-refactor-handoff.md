# Sol Handoff: Standalone Z80 Core Refactor and Evidence-Driven Performance Pass

## Mission

Prepare Galemu's certified Z80 instruction core for later extraction as a standalone, readable, pure-Python reference implementation.

There are two deliberately separate goals:

1. **Publication-boundary cleanup:** make the public CPU/bus contract, runtime/package boundary, examples, names, and direct semantic witnesses clear without changing Z80 behavior.
2. **Measured performance work:** establish reproducible CPython and, when locally available, PyPy benchmarks and profiles; optimize only demonstrated hot paths while preserving readability and certification evidence.

Do not begin Galaxian hardware integration. Do not build an RC2014, a general CP/M machine, terminal, UART, disk controller, Pygame frontend, ROM loader, interrupt-driven monitor, compiled extension, or generated opcode engine.

This is a reference-core pass, not a machine-emulator pass.

## Repository and baseline

- Repository: `D:\dev\galemu`
- Branch: `main`
- Required clean starting HEAD: `ad77051` — `Plan standalone Z80 core publication`
- Python: 3.12+
- Normal development checks:

```powershell
Set-Location D:\dev\galemu
python -m pytest -q
python -m ruff check .
git diff --check
git status --short
```

The baseline full suite is:

```text
2541 passed, 2 skipped
```

The two skips are expected optional ZEX integration tests when `GALEMU_ZEX_DIR`
is absent. The normal suite runs the locally cached SingleStepTests corpus:

```text
FILES: 1604 passed, 0 not implemented (skipped), 0 failed
TOTAL: 1604000 passed, 0 failed, 0 not implemented / 1604000 cases
```

Before the first source change, create a local annotated tag:

```powershell
git tag -a z80-core-refactor-baseline -m "Certified Z80 core refactor baseline" ad77051
```

If the tag already exists, verify that it resolves to `ad77051`; do not move it.

## Evidence and claim boundary

Read these before touching source:

1. [Standalone publication plan](z80-standalone-publication-plan.md)
2. [Core validation record](z80-core-validation.md)
3. [Pure-Python core report](pure-python-z80-core-report.md)
4. [Undocumented behavior notes](z80-undocumented-behavior.md)

The permitted claim is:

> SingleStep-complete, ZEXDOC/ZEXALL-certified pure-Python Z80 instruction core.

Do not claim historical firstness. Do not turn returned T-states into a claim
of cycle-accurate bus timing. Do not describe the ZEX adapter as a full CP/M
implementation.

The current design is intentional:

- [public `Z80CPU` API](../src/z80/cpu.py) is abstract and hosts memory/I/O;
- private instruction-family modules hold CPU implementation details;
- [the vector harness](../src/z80_test_utils.py) is test support, not runtime API;
- [the ZEX runner](../src/z80/zex.py) is a narrow CP/M/BDOS certification adapter;
- `WZ`, `Q`, `R`, undocumented X/Y flags, and alternate registers are real
  modeled behavior because the oracle observes them.

## Non-negotiable rules

1. **Oracle first.** A vector mismatch is a regression, regardless of whether
   a refactor looks cleaner or a benchmark is faster.
2. **No semantic rewrite without a reason.** The earlier large split into
   instruction-family mixins is complete. Do not repeat it or collapse it into
   a generated table/monolith.
3. **Small, coherent commits.** One intent per commit. Never use `git add -A`.
4. **No test weakening.** Do not reduce vector coverage, replace the complete
   vector test with samples, loosen assertions, or suppress a failure.
5. **No speculative optimization.** Every runtime-code optimization must cite
   benchmark and profiler evidence, report interpreter/platform, and explain
   why the changed code is hot.
6. **No dependency or native-runtime expansion** without an explicit need.
   The published runtime should remain pure Python with no external runtime
   dependency.
7. **Do not run a 1.5-hour ZEX program casually.** Run both only after the
   complete CPU-execution refactor/optimization batch. Documentation, tests,
   and benchmark-only changes do not require recertification.
8. **Do not manufacture PyPy results.** PyPy was not found on the current PATH
   at handoff creation. If it remains unavailable, document the skipped
   comparison and leave the benchmark harness ready for it; do not claim a
   PyPy measurement.

## Phase A — Publication-boundary cleanup

### A1. Audit the actual public surface

Inspect every import of `z80`, `z80.cpu`, and `z80_test_utils` in the repository
before changing names. Preserve existing public imports unless a compatibility
alias and migration note make the change safe.

Define the intended runtime API explicitly:

- public `Z80CPU` and `Flags` exports;
- the four required host methods: `read_byte`, `write_byte`, `read_port`, and
  `write_port`;
- how host implementations should mask addresses/values;
- initialization/reset behavior;
- one-instruction execution and T-state return value; and
- the statement that external interrupt acceptance/service, EI-delay lifecycle,
  HALT wakeup, bus-cycle callbacks, and contention are outside this package.

Add a public `step()` method only if it is a thin, well-tested, behavior-
preserving public entry point for existing `decode_and_execute()`. Retain
`decode_and_execute()` as an alias or supported compatibility name for the
current project. Do not rename a behaviorally central entry point and update
all callers in one unexplained mechanical sweep.

### A2. Add one minimal host example

Add a small, documented bytearray-backed host example and tests for it. It may
live in an example, documentation, or test helper, but must demonstrate the
actual abstract bus contract without introducing a general machine abstraction.

It should show:

- subclassing `Z80CPU`;
- 64 KiB `bytearray` memory;
- masking memory and I/O reads/writes;
- loading a few instruction bytes;
- calling `step()` or the documented execution method; and
- observing a register result and returned T-states.

Keep I/O behavior deliberately minimal and explicit. An example must not use
private CPU helpers such as `_pop_word()`, `_hl()`, or `_de()`.

### A3. Make subtle behavior directly legible

The vectors remain the ground truth, but add or improve direct named regression
tests where they explain a behavior a future maintainer otherwise might erase:

- Q-sensitive `SCF`/`CCF` behavior;
- WZ-high-byte X/Y behavior for indexed `BIT`;
- DDCB/FDCB rotate/RES/SET register destinations;
- refresh-register behavior distinguishing opcode fetches and operand reads;
- DD/FD prefix forms that intentionally ignore the prefix; and
- the ZEX runner's deliberately narrow CP/M startup and BDOS 2/9 boundary.

Do not duplicate thousands of vector cases in hand-authored unit tests. Each
named test must witness one rule that is difficult to infer from an opcode
file name.

### A4. Readability-only cleanup

Make only changes that reduce demonstrated confusion or duplication:

- replace opaque selector literals with local named constants or narrow helpers
  where that genuinely improves a reader's ability to follow dispatch;
- standardize terminology and docstrings around opcode fetch versus operand
  read, especially `R` effects;
- keep private implementation modules private and avoid accidental exports;
- document, rather than expose, validation-only escape hatches; and
- avoid a second hierarchy or unnecessary protocol/base-class layer.

Do not use dispatch-table generation, metaprogramming, enum-heavy abstraction,
or a large object model merely because it appears "cleaner." This core's value
is that a reader can trace a semantic family into ordinary Python code and
then into its oracle evidence.

### Phase A validation and commit gates

After each commit that changes source behavior or test behavior:

```powershell
python -m pytest -q
python -m ruff check .
git diff --check
```

Required deliverables:

- public API documentation and minimal host example;
- focused API and semantic-witness tests;
- a concise record of every intentional compatibility decision; and
- small commits with a final summary of changed API, if any.

Stop and report rather than guessing if a proposed cleanup would change vector
semantics or if source is already clearer than the proposed abstraction.

## Phase B — Build a reproducible benchmark and profile baseline

Do not change hot CPU execution code until the benchmark and profile baseline
exist.

### B1. Benchmark harness requirements

Add a standard-library-only benchmark script or test-support module. It must:

- provide a small concrete bytearray-backed CPU host;
- execute fixed instruction counts with setup excluded from timed loops;
- report Python implementation/version, platform, benchmark name, executed
  instruction count, elapsed seconds, instructions/second, and T-states/second;
- run each benchmark several times and report at least median plus individual
  samples or a clear spread; and
- emit stable human-readable output and optionally JSON suitable for comparing
  CPython and PyPy results.

Use at least three deterministic workloads:

1. a base-opcode-heavy sequence that exercises ordinary fetch/decode/ALU/load
   work without a host device;
2. an indexed/CB-heavy sequence that exercises DD/FD/DDCB/FDCB dispatch and
   memory access; and
3. a block or I/O-related sequence that exercises a semantically different
   path without requiring a real peripheral.

The benchmark need not model a full Z80 program. It must be valid enough that
all work is performed through the real `Z80CPU` execution path, not by calling
private arithmetic helpers directly.

Do not use the multi-hour ZEX runs as the only microbenchmark. Record ZEX timing
as a separate end-to-end certification performance observation.

### B2. Profile before optimizing

Use standard `cProfile` and deterministic workload runs to identify cumulative
hot spots. Preserve a short written profile report with:

- command used;
- interpreter/version and platform;
- workload and instruction count;
- top cumulative-time functions; and
- proposed optimization candidates, if any.

Likely candidates may include opcode dispatch, host bus method dispatch,
register-pair helpers, and flag updates. They are hypotheses, not permission
to optimize them without the profile.

Run the harness under CPython. Also run it under PyPy only if `pypy` or `pypy3`
is installed and can execute this project. Do not install, configure, or claim
a PyPy runtime without reporting it. If unavailable, state exactly that.

**Phase B gate:** no changes to CPU execution semantics. Tests, documentation,
benchmark harness, and profile report must be committed separately from any
future optimization.

## Phase C — Profiled optimization only

Enter this phase only if Phase B identifies a reproducible bottleneck and a
small targeted change is likely to help.

Permitted optimization style:

- cache repeatedly accessed instance fields or method references in a genuinely
  hot local execution path only when profiling warrants it;
- reduce redundant masking/temporary allocation only when semantics remain
  obvious and tests cover the boundary;
- use predictable, ordinary Python control flow that CPython and PyPy can both
  optimize; and
- retain comments where an optimization interacts with `R`, `WZ`, `Q`, flags,
  timing, prefix handling, or I/O ordering.

Not permitted:

- Cython, Rust, C/C++ extensions, `ctypes`, JIT-specific APIs, or platform-
  specific code;
- specializing the core to Galaxian's memory map or devices;
- changing the external bus contract to avoid virtual calls without a separate
  compatibility design;
- opaque code generation or a dense generated opcode table; or
- accepting a regression in another workload merely to improve NOP throughput.

For each optimization commit, include:

1. baseline and post-change benchmark output from identical conditions;
2. percentage change per workload; and
3. a statement of whether CPython and PyPy each improved, regressed, or were
   not measured.

Reject an optimization if it is within ordinary timing noise, makes the code
substantially less inspectable, or hurts a materially different workload.

## Final certification gate

If any change in this handoff modifies CPU execution code or instruction
semantics, complete all of the following before declaring it done:

```powershell
Set-Location D:\dev\galemu
python -m pytest -q
python -m ruff check .
git diff --check
```

Then rerun ZEXDOC and ZEXALL through the existing optional integration suite.
The binaries are external GPL artifacts and must not be added to the repository.
When they are available, set `GALEMU_ZEX_DIR` and run:

```powershell
$env:GALEMU_ZEX_DIR = '<directory containing zexdoc.com and zexall.com>'
python -m pytest tests/test_zex_integration.py -m integration -q
```

Use the finite 10,000,000,000-instruction budget already encoded in the test.
Record wall times, interpreter/version, the expected program hashes, and the
final `Tests complete`/`OK` result. The known hashes are in
[z80-core-validation.md](z80-core-validation.md).

If the external binaries are unavailable, do not falsify certification. Report
that full recertification remains pending and leave the optional test skipped.

## Repository hygiene

- Do not touch `rom/` or add ROM assets.
- Do not vendor `tests/z80_test_vectors/`; it is an external MIT-licensed corpus
  and currently git-ignored.
- Do not vendor ZEX binaries; they are external GPL artifacts.
- Do not change the package/repository name or create the standalone repository
  in this task.
- Do not add a project license without an explicit release-owner decision.
- Preserve current documentation's scoped language; correct a factual count if
  a verification command proves it wrong.
- Commit only files created or edited for this handoff; never `git add -A`.

## Completion report

Return a concise report containing:

1. starting and ending commit IDs;
2. every commit created and its intent;
3. public API additions/compatibility decisions;
4. source refactors accepted and deliberately rejected;
5. exact test/vector/lint results;
6. benchmark and profiler methodology/results for each available interpreter;
7. each optimization's evidence and trade-off, or why none was justified;
8. ZEXDOC/ZEXALL recertification result, or the exact reason it remains pending;
9. confirmation that no Galaxian hardware, ROM, CP/M machine, RC2014, native
   extension, or standalone repository extraction was added; and
10. recommended next action toward standalone release.
