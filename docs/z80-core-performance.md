# Z80 core performance record

## Method

Measured on 2026-08-21 with CPython 3.12.10 on
`Windows-11-10.0.26200-SP0`.  PyPy was checked with
`Get-Command pypy3,pypy` and neither executable was available on `PATH`; no
PyPy result is claimed.  The standard-library-only harness remains ready to run
under either interpreter.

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
