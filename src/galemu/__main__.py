# SPDX-License-Identifier: MIT
"""Command-line entry point for deterministic, headless Galaxian traces."""

from __future__ import annotations

import argparse
from pathlib import Path

from galemu.board import GalaxianBoard
from galemu.roms import RomValidationError
from galemu.trace import serialize_run


def main(argv: list[str] | None = None) -> int:
    """Write or print canonical evidence from a bounded headless ROM execution."""

    parser = argparse.ArgumentParser(
        prog="galemu",
        description="Run a deterministic headless Galaxian trace.",
    )
    parser.add_argument(
        "--rom-path",
        "--rom-directory",
        dest="rom_path",
        type=Path,
        required=True,
        metavar="PATH",
        help="MAME galaxian.zip archive or directory containing the extracted parent set",
    )
    parser.add_argument("--instructions", type=int, default=5_000)
    parser.add_argument("--output", type=Path)
    parser.add_argument("--display", action="store_true", help="open the optional pygame display")
    parser.add_argument("--scale", type=int, default=3, help="integer native-raster display scale")
    parser.add_argument(
        "--record",
        type=Path,
        metavar="OUTPUT.mp4",
        help="record the interactive display and synthesized sound through ffmpeg",
    )
    args = parser.parse_args(argv)

    if args.instructions < 0:
        parser.error("--instructions must be non-negative")
    if args.scale < 1:
        parser.error("--scale must be at least one")
    if args.record is not None and not args.display:
        parser.error("--record requires --display")

    try:
        board = GalaxianBoard.from_rom_source(args.rom_path, enable_vblank=args.display)
    except RomValidationError as error:
        parser.error(f"invalid ROM source: {error}")
    if args.display:
        from galemu.display import FrameComposer, run_window

        try:
            composer = FrameComposer.from_rom_source(args.rom_path)
        except RomValidationError as error:
            parser.error(f"invalid ROM source: {error}")
        try:
            run_window(
                board,
                composer,
                scale=args.scale,
                recording_path=args.record,
            )
        except RuntimeError as error:
            parser.error(str(error))
        return 0
    for _ in range(args.instructions):
        board.step()

    evidence = serialize_run(board.events, board.snapshot())
    if args.output is None:
        print(evidence)
    else:
        args.output.write_text(f"{evidence}\n", encoding="utf-8")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
