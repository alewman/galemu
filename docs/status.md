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
| The suite, ROM-free (a fresh venv: z80-python 0.3.0 from PyPI, CPython 3.14.4) | `pytest -q` | 106 passed, 11 skipped (no parent set) | `8c16409` (the SPDX headers), 2026-12-02 |
| The suite with the parent set (`rom/galaxian/`): ROM identities, deep boot, the first vblank NMI, multi-frame and controlled-input runs | `pytest -q` with the set supplied | the 11 tests skipped above | no count recorded; not re-measured since the last commit that touched the code (`fa5f935`, 2026-08-23) |
| Sound against the discrete circuit (OBSERVED, by ear; a signal-level approximation, not a component-level model) | | "no known audible sound defects" (README) | `fa5f935`, 2026-08-23 |

**Python floor.** `requires-python = ">=3.12"`, above the family floor of 3.11: the code uses
PEP 695 `type` statements (`src/galemu/video.py` lines 9-10, `src/galemu/render.py` line 22),
which PyPy 3.11 cannot compile (`pypy3.11 -m compileall src tests`, 2026-12-02). Lowering the
floor needs those three aliases rewritten (`RGB: TypeAlias = ...`), a code change left for a
later pass.
