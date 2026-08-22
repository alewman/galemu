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

## Practical emulation model

The implementation follows the circuit's signal graph without attempting a
transistor-level simulation:

- `0x6004`-`0x6007` form a persistent four-bit resistor DAC. Its slow modulation
  oscillator sweeps from approximately 5.7 Hz to 0.8 Hz.
- FS1-FS3 gate three independently tuned, non-harmonic 555 pulse trains sharing that
  sweep. Their approximate ranges are 121-239 Hz, 165-334 Hz, and 231-488 Hz.
- The pitch latch preloads a 1.536 MHz divider. Counter bits 0, 2, and 3 are mixed as
  square waves; `VOL1` and `VOL2` switch additional resistor branches rather than
  acting as a scalar two-bit volume.
- FIRE is a noise-modulated pulse train with an approximately 100 ms RC envelope.
- HIT uses sampled 17-bit LFSR noise through a resonant approximation of the board's
  roughly 168 Hz filter. Each positive noise pulse charges immediately and decays
  through the 378 ms RC path; the HIT latch gates this already-shaped signal, giving
  explosions an immediate attack rather than a slow fade-in. Its final channel gain is
  deliberately much higher than an individual tone channel, reflecting the final
  mixer's low HIT input resistance and compensating for the narrow low-frequency filter.

Pygame receives four-frame PCM chunks from a bounded software FIFO. Playback starts
only after both the playing and queued chunks are ready, maintaining one full chunk of
scheduling margin. Every emulated catch-up frame advances synthesis, but audio never
blocks or controls game time. If the sink falls far behind, stale complete frames are
discarded rather than slowing the board. Audio initialization remains non-fatal.

The mixer format is verified after initialization as **48 kHz, signed 16-bit, stereo**.
The pure synthesizer remains mono, but the adapter duplicates every PCM sample into
equal left and right values because the real Windows audio path did not audibly present
pygame's mono mode. Pygame's default is commonly 44.1 kHz stereo; feeding an unexpanded
mono buffer into that format makes each adjacent pair of samples one stereo frame,
nearly halves playback duration, raises apparent pitch, creates regular FIFO gaps, and
can skip short effects entirely. The adapter therefore reopens incompatible formats
and performs explicit mono-to-stereo expansion.

## Deterministic synthesis boundary

The implementation uses a pure PCM16 approximation before touching pygame. At 48 kHz,
the exact $2{,}000/33$ Hz board frame rate produces exactly 792 samples per frame,
avoiding accumulated fractional-frame drift. Immutable state carries the CPU-visible
pitch, background/tone/volume latches, oscillator position, and active fire/hit
envelopes, divider state, filter state, and oscillator phases. A frame consumes decoded
semantic writes and returns updated state plus one fixed-size PCM buffer. This retains
deterministic, ROM-free tests while deliberately leaving exact component tolerances and
intra-frame write timing out of scope.
