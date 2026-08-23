# ROM Manifest

All 8 files accepted from `galaxian.zip` or an extracted directory are verified against
MAME's `galaxian` (Namco set 1) romset.
Every CRC32 below was computed locally from the actual files and matches MAME's
reference values exactly — this is a clean, complete, correctly-dumped set.

## Program ROMs (`maincpu` region, Z80 code)

Loaded into a 16KB (`0x4000`) address space, but only the first 10KB is populated —
`0x2800`-`0x3fff` is genuinely empty on real hardware (open bus / floating reads; the
driver maps this with `unmap_value_high()`, meaning unmapped reads return `0xff`-biased
floating-bus values, not a clean `0x00`). Do not pad this region with zeros and assume
it's inert; unmapped-read behavior matters if code ever accidentally executes there
(it won't, in a correct emulator, but it's worth knowing it's not "extra ROM space").

| File | Size | CRC32 | SHA1 | Loads at |
|---|---|---|---|---|
| `galmidw.u` | 2048 | `745e2d61` | `e65f74e35b1bfaccd407e168ea55678ae9b68edf` | `0x0000`-`0x07ff` |
| `galmidw.v` | 2048 | `9c999a40` | `02fdcd95d8511e64c0d2b007b874112d53e41045` | `0x0800`-`0x0fff` |
| `galmidw.w` | 2048 | `b5894925` | `0046b9ed697a34d088de1aead8bd7cbe526a2396` | `0x1000`-`0x17ff` |
| `galmidw.y` | 2048 | `6b3ca10b` | `18d8714e5ef52f63ba8888ecc5a25b17b3bf17d1` | `0x1800`-`0x1fff` |
| `7l` | 2048 | `1b933207` | `8b44b0f74420871454e27894d0f004859f9e59a9` | `0x2000`-`0x27ff` |

(`galmidw.*` naming reflects the original board's silkscreened socket labels, not a
Midway-specific revision — this exact combination, together with the graphics/PROM
files below, is what MAME's driver comments identify as the plain "galaxian" set.)

## Graphics ROMs (`gfx1` region, tile + sprite pixel data)

Both tiles and sprites are decoded from this same 4KB region (see
[video-hardware.md](video-hardware.md) for the bit layout) — there is no separate
sprite ROM on this board.

| File | Size | CRC32 | SHA1 | Loads at |
|---|---|---|---|---|
| `1h.bin` | 2048 | `39fb43a4` | `4755609bd974976f04855d51e08ec0d62ab4bc07` | `0x0000`-`0x07ff` |
| `1k.bin` | 2048 | `7e3f56a2` | `a9795d8b7388f404f3b0e2c6ce15d713a4c5bafa` | `0x0800`-`0x0fff` |

## Color PROM (`proms` region)

A single 32-byte bipolar PROM (physically an 82S123 or equivalent, board position 6L).
Plain Galaxian has no separate color-lookup PROM (unlike Pac-Man-family hardware) —
this one PROM is the entire palette. See [video-hardware.md](video-hardware.md) for the
bit-to-RGB decode.

| File | Size | CRC32 | SHA1 | Loads at |
|---|---|---|---|---|
| `6l.bpr` | 32 | `c3ac9467` | `f382ad5a34d282056c78a5ec00c30ec43772bae2` | `0x0000`-`0x001f` |

## What's deliberately absent

- **No sound ROM** — sound is a discrete circuit (four 555 timers + latches), not
  sample or chip-based. Nothing to load. See [sound-hardware.md](sound-hardware.md).
- **No separate sprite-color lookup PROM** — sprites use the same 8-group,
  3-bit-per-tile-or-sprite color select as tiles, sharing the one 32-entry palette.
- **No second CPU** — one Z80 drives the whole board; there is no dedicated sound CPU
  on this hardware (unlike many of its Scramble/Konami-lineage derivatives).
