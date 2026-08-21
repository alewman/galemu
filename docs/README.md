# Galaxian Hardware Documentation

Technical reference for building `galemu` — a Python/pygame Galaxian emulator/recreation.
This directory exists specifically so an autonomous coding agent (afk-developer) has
source-backed hardware facts to build from, instead of guessing from general training
knowledge. An LLM coder cannot reliably invent a correct Z80 memory map, palette decode,
or starfield algorithm from scratch; those facts are captured here.

## ROM identification (confirmed)

The dump in `rom/galaxian/` is a **byte-for-byte, CRC32-verified match** for MAME's
`galaxian` parent set:

> `GAME( 1979, galaxian, 0, galaxian, galaxian, galaxian_state, init_galaxian, ROT90,
> "Namco", "Galaxian (Namco set 1)", MACHINE_SUPPORTS_SAVE )`

This is the original 1979 Namco board — not Midway's later license variant (which uses
a different, larger ROM split), not a bootleg, not Moon Cresta/Scramble-derived hardware.
Every fact in these docs is specific to *this* board. See [rom-manifest.md](rom-manifest.md)
for the full file-by-file verification.

## Documents in this directory

| File | Contents |
|---|---|
| [rom-manifest.md](rom-manifest.md) | Every ROM file: size, CRC32/SHA1, which memory region/offset it loads at |
| [memory-map.md](memory-map.md) | Full Z80 address map: RAM, video RAM, sprite RAM, I/O ports, sound registers |
| [video-hardware.md](video-hardware.md) | Resolution/timing, tilemap layout, sprite layout, palette decode, starfield algorithm, bullet rendering |
| [sound-hardware.md](sound-hardware.md) | The discrete (non-chip) sound circuit, its register map, and a practical pygame equivalent |
| [gameplay-reference.md](gameplay-reference.md) | Enemy formation, scoring, controls, attract-mode text |
| [build-approach.md](build-approach.md) | **Read this before writing any code.** True Z80 emulation vs. native recreation, staged build plan, risk notes |
| [pure-python-z80-core-report.md](pure-python-z80-core-report.md) | Implementation narrative, hard semantic problems, and certification scope for the reusable Z80 instruction core |
| [z80-core-validation.md](z80-core-validation.md) | Exact SingleStepTests and ZEXDOC/ZEXALL validation record, hashes, reproduction, and boundaries |
| [z80-core-api.md](z80-core-api.md) | Public CPU/host contract, minimal executable host example, state lifecycle, and compatibility decisions |
| [z80-core-performance.md](z80-core-performance.md) | Reproducible benchmark methodology, CPython/PyPy availability, profiles, and evidence-driven optimization record |
| [z80-standalone-publication-plan.md](z80-standalone-publication-plan.md) | Extraction, cleanup, licensing, validation, and release plan for a standalone reference core |
| [sol-z80-core-refactor-handoff.md](sol-z80-core-refactor-handoff.md) | Executable refactor, benchmarking, profiling, and recertification handoff for Sol |

## Sourcing and confidence

Facts here come primarily from MAME's own source (`mamedev/mame`,
`src/mame/galaxian/galaxian.cpp` and `galaxian_v.cpp`), which documents this exact
board from real schematics — re-derived and paraphrased in original wording here, not
copied verbatim (MAME's source is GPL-licensed; these docs restate the underlying
factual/interface information rather than reproduce its text). A few gameplay-only
facts (exact scoring values) are marked as community-consensus rather than
source-verified — call those out explicitly if you need them to be exact.

## A note on scope

This is real, non-trivial arcade hardware: a Z80 CPU executing 14 years of tightly
timed 8-bit code, a hand-built discrete sound board with four 555 timers, a bit-exact
resistor-weighted color PROM, and an LFSR-driven starfield. Building a genuinely
accurate emulator is a substantially bigger undertaking than a simple pygame game —
see [build-approach.md](build-approach.md) for a realistic, staged plan.
