# Gameplay Reference

Lighter-weight than the hardware docs — general facts to keep a recreation
recognizable as Galaxian. Scoring values specifically are flagged as community
consensus rather than confirmed against a disassembly; treat them as "close enough"
unless exact fidelity is a hard requirement.

## Enemy formation (46 enemies total)

- 2 **Flagships** (top row) — command the dive formations.
- 6 **red escorts** — up to 2 can pair with a diving flagship.
- 8 **purple** aliens.
- 30 **blue "rearguard"** aliens — the most numerous, slowest, bottom rows; first to
  peel off and dive at the player.

## Scoring (commonly cited values — verify against source if exactness matters)

| Enemy | In formation | Diving alone | Diving with escort(s) |
|---|---|---|---|
| Rearguard (blue) | 30 | 60 | — |
| Purple | 40 | 80 | — |
| Red escort | 50 | 100 | — |
| Flagship | 60 | 150 | 400 (1 escort) / 800 (2 escorts) |

## Controls (standard cabinet)

- Joystick left/right only (no vertical movement — the player ship moves
  horizontally along the bottom of the screen).
- One fire button.
- Only one player shot may be in flight at a time (this is a genuine hardware
  limitation from the bullet-RAM design, not just a design choice — see
  [video-hardware.md](video-hardware.md#bullets-shells-and-the-enemy-missile)).

## Attract mode

Scrolling text along the lines of "WE ARE THE GALAXIANS. MISSION: DESTROY ALIENS",
followed by each enemy type shown next to its point value(s) — the classic
"enemy showcase" screen common to shooters of this era.

## DIP-switch-configurable options (from the memory map's IN1/IN2 ports)

- Coinage (coin-to-credit ratio).
- Number of starting lives.
- Bonus-life score threshold (cited variously as 4000 or 7000 points across
  different sources/regions — it's a configurable option, not a single fixed value).
- Cabinet type (upright vs. cocktail) — affects control mirroring for player 2 on
  cocktail cabinets, not relevant if you only implement upright/single-player.
