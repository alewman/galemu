<!-- SPDX-License-Identifier: MIT -->
# Notices

Galemu is MIT (see `LICENSE`). Its board, inputs, video and sound follow facts and models
read in MAME's Galaxian driver files, which are BSD-3-Clause; the comments in the code and
[docs/provenance.md](docs/provenance.md) name them. Their notice travels with this
repository below. MAME's binary (GPL-2.0-or-later as a whole) is only ever run as a closed
box, and nothing of it is carried here.

## MAME files the code follows

MAME (https://www.mamedev.org). Each file starts `// license:BSD-3-Clause`; its copyright
holders are those of its `copyright-holders` line (checked at 0.285).

| MAME file | Copyright holders | Used for (code here) |
| --- | --- | --- |
| `src/mame/galaxian/galaxian.cpp` | Aaron Giles, Couriersud, Stephane Humbert, Robbbert | the memory map and address decode, the parent `galaxian` input-port definition and DIP defaults, the vblank NMI (`src/galemu/board.py`, `devices.py`) |
| `src/mame/galaxian/galaxian_v.cpp` | Aaron Giles, Couriersud, Robbbert | the colour-PROM decode and its resistor weights, the star palette (`build_star_palette`, expression for expression), the 17-bit star LFSR, shell and missile rendering (`video.py`) |
| `src/mame/galaxian/galaxian_a.cpp` | Couriersud | the discrete sound board's component values and signal graph, the LFSR reset (`synth.py`) |

## MAME's BSD-3-Clause licence

The text of MAME's `docs/legal/BSD-3-Clause`, applying to the files above with the
copyright holders named in the table:

```text
Copyright (c) the copyright holders named above

Redistribution and use in source and binary forms, with or without
modification, are permitted provided that the following conditions are
met:

1. Redistributions of source code must retain the above copyright
   notice, this list of conditions and the following disclaimer.

2. Redistributions in binary form must reproduce the above copyright
   notice, this list of conditions and the following disclaimer in the
   documentation and/or other materials provided with the distribution.

3. Neither the name of the copyright holder nor the names of its
   contributors may be used to endorse or promote products derived from
   this software without specific prior written permission.

THIS SOFTWARE IS PROVIDED BY THE COPYRIGHT HOLDERS AND CONTRIBUTORS "AS
IS" AND ANY EXPRESS OR IMPLIED WARRANTIES, INCLUDING, BUT NOT LIMITED
TO, THE IMPLIED WARRANTIES OF MERCHANTABILITY AND FITNESS FOR A
PARTICULAR PURPOSE ARE DISCLAIMED.  IN NO EVENT SHALL THE COPYRIGHT
HOLDER OR CONTRIBUTORS BE LIABLE FOR ANY DIRECT, INDIRECT, INCIDENTAL,
SPECIAL, EXEMPLARY, OR CONSEQUENTIAL DAMAGES (INCLUDING, BUT NOT LIMITED
TO, PROCUREMENT OF SUBSTITUTE GOODS OR SERVICES; LOSS OF USE, DATA, OR
PROFITS; OR BUSINESS INTERRUPTION) HOWEVER CAUSED AND ON ANY THEORY OF
LIABILITY, WHETHER IN CONTRACT, STRICT LIABILITY, OR TORT (INCLUDING
NEGLIGENCE OR OTHERWISE) ARISING IN ANY WAY OUT OF THE USE OF THIS
SOFTWARE, EVEN IF ADVISED OF THE POSSIBILITY OF SUCH DAMAGE.
```

Namco's ROMs, PROMs and artwork are not part of this repository and are not covered by any
licence here: the player supplies their own set.
