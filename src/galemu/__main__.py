"""Command-line entry point for deterministic, headless Galaxian traces."""

from __future__ import annotations

import argparse
from pathlib import Path

from galemu.board import GalaxianBoard
from galemu.roms import RomValidationError
from galemu.trace import serialize_run


def main(argv: list[str] | None = None) -> int:
    """Write or print canonical evidence from a bounded headless ROM execution."""

    parser = argparse.ArgumentParser(description="Run a deterministic headless Galaxian trace.")
    parser.add_argument("--rom-directory", type=Path, required=True)
    parser.add_argument("--instructions", type=int, default=5_000)
    parser.add_argument("--output", type=Path)
    args = parser.parse_args(argv)

    if args.instructions < 0:
        parser.error("--instructions must be non-negative")

    try:
        board = GalaxianBoard.from_rom_directory(args.rom_directory)
    except RomValidationError as error:
        parser.error(f"invalid ROM directory: {error}")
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
