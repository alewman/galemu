# Z80 core performance record

## Method

Initial CPython measurements were taken on 2026-08-21 with CPython 3.12.10 on
`Windows-11-10.0.26200-SP0`. The standard-library-only harness can run under
either CPython or PyPy.

The benchmark programs execute only through the public `Z80CPU.step()` path.
Each sample constructs and initializes a fresh flat-memory host before starting
the timer.  A separate 50,000-instruction warmup is also excluded.  The three
programs cover ordinary base decode/ALU/load work, indexed and CB families, and
ED block I/O against deterministic bytearray-backed ports.

Baseline command, run from the repository root with `PYTHONPATH` set to `src`:

```text
python benchmarks/z80_core_benchmark.py --instructions 1000000 --repeats 7 --warmup-instructions 50000 --json $env:TEMP/galemu-z80-baseline.json
```

The JSON output records interpreter, platform, individual samples, instruction
counts, T-states, medians, and derived rates.  The human-readable baseline was:

| Workload | Individual samples (seconds) | Median | Instructions/s | T-states/s |
| --- | --- | ---: | ---: | ---: |
| `base` | 0.764861, 0.776863, 0.771726, 0.755576, 0.759385, 0.777525, 0.760429 | 0.764861 | 1,307,427 | 7,190,849 |
| `indexed_cb` | 1.455615, 1.436986, 1.445239, 1.452935, 1.447386, 1.444161, 1.450868 | 1.447386 | 690,901 | 11,227,138 |
| `block_io` | 1.121780, 1.135122, 1.132168, 1.140337, 1.128072, 1.134107, 1.148360 | 1.134107 | 881,751 | 10,581,011 |

## Cumulative profiles

Each workload was profiled independently for 500,000 instructions, with setup
outside the profiled execution loop and no warmup:

```text
python -m cProfile -o $env:TEMP/galemu-z80-<workload>.prof benchmarks/z80_core_benchmark.py --workload <workload> --instructions 500000 --repeats 1 --warmup-instructions 0
python -c "import pstats; pstats.Stats(r'<profile>').strip_dirs().sort_stats('cumulative').print_stats(18)"
```

`cProfile` instrumentation changes absolute timings, so the profile is used to
identify call concentration rather than as a throughput measurement.  The top
core entries by cumulative time were:

### `base`

| Calls | Cumulative seconds | Function |
| ---: | ---: | --- |
| 500,000 | 1.572 | `Z80CPU.step` |
| 500,000 | 1.496 | `decode_and_execute` |
| 500,000 | 1.149 | `_execute_main` |
| 125,000 | 0.401 | `_op_alu_r` |
| 500,000 | 0.205 | `_fetch_byte` |

### `indexed_cb`

| Calls | Cumulative seconds | Function |
| ---: | ---: | --- |
| 500,000 | 2.230 | `Z80CPU.step` |
| 500,000 | 2.148 | `decode_and_execute` |
| 375,000 | 1.157 | `_execute_index` |
| 125,000 | 0.377 | `_rot_apply` |
| 937,500 | 0.376 | `_fetch_byte` |

### `block_io`

| Calls | Cumulative seconds | Function |
| ---: | ---: | --- |
| 500,000 | 1.951 | `Z80CPU.step` |
| 500,000 | 1.872 | `decode_and_execute` |
| 166,666 | 0.896 | `_execute_ed` |
| 333,334 | 0.515 | `_execute_main` |
| 83,333 | 0.372 | `_op_ini` |
| 83,333 | 0.351 | `_op_outi` |

## Optimization decision

One candidate is justified for a measured trial: `_execute_ed()` constructs a
26-entry dictionary of bound methods on every ED instruction.  It accounts for
0.896 of the profiled `block_io` workload's 2.099 seconds and is far less
visible in workloads that do not execute ED opcodes.  Replacing that temporary
mapping with explicit ordinary control flow can remove repeated allocation
while keeping each opcode-to-handler relationship directly traceable.

The following ideas are deliberately rejected for this pass:

- generated or metaprogrammed dispatch tables would reduce inspectability;
- caching host bus methods would alter or obscure the subclass contract;
- changing register-pair and flag helpers lacks one small cross-workload target;
- removing the thin `step()` compatibility wrapper risks changing subclass
  override behavior for a modest profile cost; and
- optimizing `_execute_index()` as a whole has no equally narrow change whose
  readability and semantic risk are justified by this profile.

Any ED dispatch trial must be compared with the exact seven-sample baseline
conditions above across all three workloads, then pass the full vector oracle.

## Accepted optimization: explicit ED dispatch

`_execute_ed()` now uses a literal `match` whose cases call the same handlers
instead of allocating a new dictionary of bound methods for every ED opcode.
The post-change benchmark used the exact baseline command and environment:

| Workload | Individual samples (seconds) | Median | Instructions/s | Change |
| --- | --- | ---: | ---: | ---: |
| `base` | 0.755838, 0.760204, 0.765701, 0.760377, 0.755211, 0.768819, 0.751457 | 0.760204 | 1,315,436 | +0.61% |
| `indexed_cb` | 1.428506, 1.425288, 1.427251, 1.427395, 1.418017, 1.418812, 1.424921 | 1.425288 | 701,613 | +1.55% |
| `block_io` | 0.786148, 0.837550, 0.796273, 0.788616, 0.796586, 0.796452, 0.788275 | 0.796273 | 1,255,850 | +42.43% |

The percentage is the median instructions/second change.  The two workloads
without ED instructions showed no regression; their small gains should be
treated as favorable run-to-run variance, not benefits of this change.  The ED
workload improved well beyond timing noise.  Its median T-state rate rose from
10,581,011 to 15,070,200 T-states/second.

An identical 500,000-instruction `block_io` profile reduced `_execute_ed()`
self time from 0.172 to 0.045 seconds and cumulative time from 0.896 to 0.758
seconds. CPython therefore improved. PyPy was not available during this
initial profiling pass; its subsequent independent benchmark is recorded below.

The trade-off is a longer dispatch function.  It remains ordinary Python with
one visible opcode per handler, introduces no generated table or runtime
dependency, and is more directly traceable than the temporary mapping.  The
complete post-change gate passed 2,546 tests with 2 expected optional ZEX skips,
including 1,604 files / 1,604,000 vector cases, plus Ruff and `git diff --check`.

## PyPy compatibility and benchmark

PyPy 7.3.20 (Python 3.11.13, 64-bit Windows) was installed after the original
CPython-only investigation. The core runs unchanged under PyPy when `src` is
provided on `PYTHONPATH`; the full normal test/vector suite passed:

```text
2546 passed, 2 skipped in 70.55s
FILES: 1604 passed, 0 not implemented (skipped), 0 failed
TOTAL: 1604000 passed, 0 failed, 0 not implemented / 1604000 cases
```

The optional ZEX programs were intentionally not part of that normal command.
Their separate PyPy certification result belongs in the validation record.

The exact seven-sample benchmark command and 50,000-instruction excluded
warmup from the CPython baseline were then run under PyPy. PyPy is a tracing
JIT, so warmup matters: the first `base` sample was 0.033889 seconds, while the
remaining samples clustered near 0.018 seconds. Median rates are therefore the
appropriate comparison, not the first sample.

| Workload | PyPy median | PyPy instructions/s | CPython optimized instructions/s | PyPy / CPython |
| --- | ---: | ---: | ---: | ---: |
| `base` | 0.018001s | 55,551,853 | 1,315,436 | 42.23x |
| `indexed_cb` | 0.243066s | 4,114,104 | 701,613 | 5.86x |
| `block_io` | 0.017753s | 56,327,873 | 1,255,850 | 44.85x |

This is a substantial performance result without source specialization or a
native extension. It is not evidence that every Python workload will improve by
the same factor: the indexed-CB path remains comparatively less JIT-friendly,
and benchmark rates are workload-specific. The standalone release should
document PyPy as a supported, measured optional interpreter rather than making
it a required runtime.
