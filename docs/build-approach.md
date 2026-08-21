# Build Approach — Read This First

## Decision (confirmed)

**Option A — true emulator.** A Z80 CPU interpreter executes the actual ROM bytes in
`rom/galaxian/`, driven through the exact memory map in [memory-map.md](memory-map.md).
Video RAM, sprite RAM, and I/O ports are read/written by that real code, the same way
MAME does it. Not cycle-accurate, not a goal to reproduce exact bus timing — the bar
is a correct, playable game loop. Two specific areas are explicitly approved for
pragmatic simulation rather than faithful circuit-level emulation, per direct
instruction:

- **Starfield** — the LFSR table-and-scroll-offset approach in
  [video-hardware.md](video-hardware.md) already *is* a simulation, not a scanline-
  exact replica of the hardware's twinkle-gate timing, and that's fine as-is.
- **Sound** — the discrete 555-timer circuit is approximated with synthesized
  placeholder `.wav` triggers (see [sound-hardware.md](sound-hardware.md)), not
  simulated at the RC-circuit level.

Everything else the CPU actually touches (memory map, video RAM/sprite RAM layout,
palette, input ports) should be correct, since the whole point of running the real
ROM is that the game logic comes along for free *only if* the plumbing around the CPU
is right.

## CPU core: hand-roll it, validated against a real test oracle

Originally the plan was "use an existing pure-Python Z80 library" to avoid the risk
of a hand-written interpreter having subtle flag/opcode bugs. That was checked
directly against what's actually available, and the honest result changed the
recommendation:

- Searched GitHub for pure-Python Z80 emulators. Found exactly two: `deadsy/py_z80`
  (GPL-3.0, single contributor, its own README says *"The Z80 instruction set is
  mostly complete. Some instructions remain unimplemented"* — an explicitly
  incomplete hobby project) and `devfred78/Z80` (a wrapper around a **C** Z80 core,
  not pure Python — reintroduces exactly the kind of native/compiled dependency this
  workspace has deliberately avoided elsewhere, e.g. rejecting pymunk/Box2D for the
  pinball project's physics).
- Neither is a trustworthy foundation to silently depend on and trust.
- However, a genuinely excellent Z80 test oracle does exist and is real:
  [`SingleStepTests/z80`](https://github.com/SingleStepTests/z80) (MIT licensed) —
  exhaustive per-opcode JSON test vectors (1000 cases per opcode variant, including
  all `CB`/`ED`/`DD`/`FD`/`DDCB`/`FDCB` prefixed forms), each with full initial/final
  register state, RAM contents, and cycle-by-cycle bus activity. This is a far
  stronger correctness bar than almost any hand-rolled interpreter would get tested
  against otherwise.

**Net recommendation: hand-roll the Z80 core, built and tested as its own isolated
subsystem against the SingleStepTests vectors, before any video/sound/input code
exists.** This avoids taking on an untrustworthy dependency, matches this workspace's
existing no-native-dependency preference, and turns "did we get the CPU right" into an
objective pass/fail question instead of a guess. It also happens to be exactly the
kind of large, cleanly-decomposable, long-running backlog (one task per opcode group:
8-bit loads, 16-bit loads, 8-bit arithmetic, 16-bit arithmetic, rotate/shift, bit
ops, jump/call/return, `CB`-prefixed, `ED`-prefixed, `DD`/`FD`-prefixed IX/IY forms,
interrupt modes) that's well suited to a long, autonomous, many-hours afk-developer
run — register/RAM-state checks only; the cycle-by-cycle bus-state field in the test
vectors can be ignored since exact bus timing isn't a goal here.

That isolated core is now complete against the supplied SingleStepTests corpus and
has completed both long-running ZEXDOC and ZEXALL CP/M exercisers without CRC
errors. See [z80-core-validation.md](z80-core-validation.md) for reproducible
evidence and exact scope boundaries, and
[pure-python-z80-core-report.md](pure-python-z80-core-report.md) for the
implementation and validation narrative.

Practical note on the test data: each JSON file in the repo's `v1/` directory covers
one opcode (or one prefixed-opcode variant), named after its hex byte(s) — e.g.
`00.json`, `cb 00.json`, `ed 40.json`, `dd cb __ 00.json` (the `__` is a placeholder
for the displacement byte in indexed bit operations). There are 1000 test cases per
file and roughly 1500+ files covering the full base + `CB`/`ED`/`DD`/`FD`/`DDCB`/`FDCB`
opcode space — plenty to gate a genuinely thorough implementation without needing
every single one to pass on the first attempt.

## Staged plan

0. **Z80 CPU core, in complete isolation.** No memory map, no ROM, no pygame — just
   the interpreter (registers, flags, all opcode tables) validated against the
   [`SingleStepTests/z80`](https://github.com/SingleStepTests/z80) JSON vectors until
   it passes cleanly. Decomposes naturally into one task per opcode group (see above).
   This is the single highest-risk stage and the hard gate before stage 1.
   **Before implementing any flag-affecting opcode, read
   [z80-undocumented-behavior.md](z80-undocumented-behavior.md) first** — it covers
   the Q register, WZ/MEMPTR, and undocumented X/Y flag rules (and the reusable
   helpers in the private instruction-family modules under `src/z80/`) so you
   don't have to re-derive them from `z80_test_generator.js` from scratch.
1. **Tracer bullet — CPU + real memory map, no video, no sound.** Load the actual ROM
   from `rom/galaxian/`, execute it against the memory map in
   [memory-map.md](memory-map.md), and confirm it behaves sanely for a few thousand
   instructions (doesn't crash, doesn't jump into unmapped program space, IRQ enable
   gets written, video/sprite RAM gets written to with plausible-looking values).
   Entirely headless — no pygame window yet.
2. **Video: tiles + palette only.** Decode video RAM + the column-attribute scheme
   into a rendered frame using the palette formula in
   [video-hardware.md](video-hardware.md). At this point the attract-mode title
   screen and scrolling text should be visible and recognizable, even with no
   sprites, no stars, and no input handling yet.
3. **Sprites, bullets, starfield.** Layer these on top of stage 2's tilemap renderer.
4. **Input wiring.** Map real keyboard events onto the IN0/IN1/IN2 bits from
   [memory-map.md](memory-map.md) so coin-insert, start, joystick, and fire actually
   reach the running program.
5. **Sound triggers.** Watch writes to the discrete-sound registers
   (`0x6004`-`0x6807`, `0x7800`) and map them to the placeholder `.wav` events
   described in [sound-hardware.md](sound-hardware.md).
6. **Polish (optional, low priority).** DIP switch configuration, cocktail/flip
   support, exact watchdog behavior (skippable — see memory-map.md).

Each stage should have its own automated tests where that's meaningful (opcode-group
tests against SingleStepTests vectors for stage 0; palette-decode and tilemap-layout
unit tests for stage 2 that don't require a real display) — matching this workspace's
existing convention (from `AGENTS.md`) that pygame's actual render loop itself is not
the target of automated tests, but the pure logic feeding it is.
