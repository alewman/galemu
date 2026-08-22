# Sound Hardware

Galaxian predates programmable sound chips on most boards of its era — there is
**no AY-3-8910, no SN76489, no sample ROM**. All sound comes from a discrete circuit
built from four 555 timer ICs, entirely driven by the same Z80 that runs the game,
writing to a handful of latched registers.

## Register map (recap from [memory-map.md](memory-map.md))

| Write address | Meaning |
|---|---|
| `0x6004` | Select 1 MΩ resistor for the background-drone 555 timer (at board position 9R) |
| `0x6005` | Select 470 kΩ resistor for the same timer |
| `0x6006` | Select 220 kΩ resistor for the same timer |
| `0x6007` | Select 100 kΩ resistor for the same timer |
| `0x6800` | FS1 — enable tone generator 555 timer at 8R |
| `0x6801` | FS2 — enable tone generator 555 timer at 8S |
| `0x6802` | FS3 — enable tone generator 555 timer at 8T |
| `0x6803` | HIT trigger (percussive/noise-like burst — alien or player destroyed) |
| `0x6805` | FIRE trigger (short blip — player shot launched) |
| `0x6806` / `0x6807` | VOL1 / VOL2 — coarse volume control |
| `0x7800` | Pitch latch (feeds a chip at board position 9J) |

## What this sounds like in practice

- A continuous background **drone/oscillator** whose pitch is set by which of the
  four `0x6004`-`0x6007` resistor values is currently selected — classically used to
  make the pitch rise as gameplay intensifies (e.g. as aliens dive), rather than
  playing a fixed note.
- Three additional 555-driven **tone generators** (FS1/FS2/FS3), enabled independently
  — layered together these produce the game's various alien-movement/dive tones.
  There's no requirement to model them as three literally-separate oscillators in a
  recreation; the audible effect is close enough with one or two representative tones.
- A dedicated **HIT** trigger — a short noisy/percussive burst for destroying an alien
  or losing a life.
- A dedicated **FIRE** trigger — a short, sharp blip for the player's shot.
- Coarse **volume** control (2 bits), not fine-grained.

## Practical recommendation for a pygame recreation

Emulating four real 555 astable/monostable circuits with exact RC time constants is
not a productive use of effort for a "functional, not crazy" recreation, and it isn't
what actually matters perceptually. Follow the same approach already proven on the
pygame-pinball project in this workspace: **synthesize a small number of placeholder
`.wav` files programmatically** (stdlib `wave`/`struct`, or `numpy` if available) that
capture the *character* of each discrete event rather than its exact circuit output:

- `fire.wav` — a short (~30-60 ms), sharp, rising or high-pitched blip.
- `hit.wav` — a short (~100-150 ms) noisy/percussive burst (filtered white noise or a
  quick descending buzz reads as "explosion" well enough).
- `drone_low.wav` / `drone_high.wav` (optional) — one or two short looping tones at
  different pitches, swapped based on which resistor register was last written, to
  approximate the rising background tension without modeling the oscillator circuit
  directly.

Map the four register-driven behaviors (background pitch select, three tone-generator
enables, HIT, FIRE) down to these few concrete trigger points in your game loop
(alien-dies, player-shot-fired, formation-speed-increased) rather than trying to
faithfully replicate the register interface itself — the interface is CPU-facing
plumbing from the original hardware's perspective, not something a player perceives
directly, and a true emulator only needs to reproduce it if it's actually executing
the original Z80 sound-trigger code (see [build-approach.md](build-approach.md) for
that distinction). As with the pinball project, make audio initialization failures
non-fatal (catch `pygame.error` around `pygame.mixer.init()`) so the game still runs
without sound in a headless/no-audio-device environment.

## Deterministic synthesis boundary

The implementation uses a pure PCM16 approximation before touching pygame. At 48 kHz,
the exact $2{,}000/33$ Hz board frame rate produces exactly 792 samples per frame,
avoiding accumulated fractional-frame drift. Immutable state carries the CPU-visible
pitch, background/tone/volume latches, oscillator position, and active fire/hit
envelopes. A frame consumes decoded semantic writes and returns updated state plus one
fixed-size PCM buffer. This retains deterministic, ROM-free tests while deliberately
leaving 555 RC transfer functions and intra-frame write timing out of scope.
