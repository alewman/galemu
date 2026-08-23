# Galemu

A deterministic Python emulator for the original 1979 Namco **Galaxian** arcade board.
It executes the original Z80 program ROMs, models the board's video and input hardware,
and presents a playable pygame window. The emulator can also record an MP4 with its
synthesized sound.

> **Legal notice:** This repository contains emulator source code only. It does not
> include Galaxian ROMs, graphics ROMs, PROMs, or gameplay recordings. Supply a legally
> obtained, verified parent ROM set locally; do not commit or redistribute those assets.

## Features

- Real-ROM Z80 execution using the released [z80-python](https://pypi.org/project/z80-python/) core.
- Deterministic board timing at $2000/33$ Hz, snapshots, and structured events.
- Hardware-oriented tile, sprite, bullet, palette, starfield, and input handling.
- Playable pygame display with keyboard controls.
- Deterministic, circuit-structured approximation of the discrete sound board.
- FFmpeg-backed H.264/AAC MP4 recording.

## Quick start

Requires Python 3.12 or newer. Clone the repository, create an environment, and install
the display extra:

```text
python -m venv .venv
.venv\Scripts\activate
python -m pip install --upgrade pip
python -m pip install -e ".[display]"
```

Place a legally obtained, verified Galaxian parent set at `rom/galaxian/`, then run:

```text
python -m galemu --rom-directory rom/galaxian --display --scale 3
```

On Windows, `run-galemu.bat` launches the same command when double-clicked.
On its first launch, it creates `.venv` and installs the pinned dependencies, including
`z80-python==0.3.0`; this prevents an unrelated system-wide Z80 package from being used.

### Controls

| Key | Action |
| --- | --- |
| Left / Right | Move player 1 |
| Space | Fire |
| 5 | Insert coin |
| 1 / 2 | Start one / two players |
| Escape | Close the window |

## Recording

Install [FFmpeg](https://ffmpeg.org/) so `ffmpeg` is on `PATH`, then add `--record`:

```text
python -m galemu --rom-directory rom/galaxian --display --scale 3 --record demo.mp4
```

`record-demo.bat` provides the same Windows workflow. Close the window or press Escape
to finish the MP4. The generated recording is ignored by Git because it is derived from
proprietary ROM content.

## Current accuracy scope

Video, timing, controls, and gameplay are the project focus. The discrete audio path is
recognizable and synchronized, but remains an approximation: component tolerances,
exact analog filtering, and intra-frame write timing are not yet fully emulated. This is
a known limitation rather than a claim of exact sound reproduction.

Read [docs/README.md](docs/README.md) for hardware documentation, verified ROM identity,
installation details, and the fuller implementation scope.

## License

Galemu's original source code is licensed under the [MIT License](LICENSE). This license
does not grant rights to Galaxian ROMs, game artwork, audio, trademarks, or other
proprietary assets.
