<!-- SPDX-License-Identifier: MIT -->
# Status

Every check, its command, its count, and the commit and date it was measured (charter
methodology, "Documents"). Tier: `x-python`, the reference Galaxian board, on z80-python
(pinned `==0.3.0` from PyPI). The README's "Validation" section describes the checks but records
no counts or dates, so this file has only what was run for it; nothing else here is re-measured.
z80-wasm transcribes this board (`src/galaxian/`) and checks its sound against it sample for
sample (z80-wasm's own status).

## Checks

| Check | Command | Count | Commit, date |
| --- | --- | --- | --- |
| The suite, ROM-free (a fresh venv: z80-python 0.3.0 from PyPI, CPython 3.14.4) | `pytest -q` | 106 passed, 11 skipped (no parent set) | `ea434a9` (the 3.11 floor), 2026-12-02 |
| The suite, ROM-free (a fresh venv: z80-python 0.3.0 from PyPI, PyPy 3.11.15) | `PYPY_GC_NURSERY=1M pytest -q` | 106 passed, 11 skipped (no parent set) | `ea434a9`, 2026-12-02 |
| Compiles on the floor | `pypy3.11 -m compileall src tests` | succeeds | `ea434a9`, 2026-12-02 |
| The suite with the parent set (`rom/galaxian/`): ROM identities, deep boot, the first vblank NMI, multi-frame and controlled-input runs | `pytest -q` with the set supplied | the 11 tests skipped above | no count recorded; not re-measured since the last commit that touched the code (`fa5f935`, 2026-08-23) |
| Sound against the discrete circuit (OBSERVED, by ear; a signal-level approximation, not a component-level model) | | "no known audible sound defects" (README) | `fa5f935`, 2026-08-23 |

**Python floor.** `requires-python = ">=3.11"`, the family floor (PyPy's newest, 3.11), since
`ea434a9` (2026-12-02): the three PEP 695 `type` statements that held it at 3.12
(`src/galemu/video.py` `RGB` and `PixelRows`, `src/galemu/render.py` `RGBRows`) are now
`TypeAlias` assignments. CI runs on 3.11. `ruff format --check` reports one file
(`src/galemu/roms.py`) it would reformat, before and after this change; CI does not run it.
