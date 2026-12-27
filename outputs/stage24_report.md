# Stage 24 results: a separate bump when a star is out

By the rules in [stage24_definitions.md](stage24_definitions.md), committed first (cd09e1a). Only 2018-2022 was scored,
each season predicted from earlier ones. 2023-2026 wasn't loaded, and no betting lines or prop credits were used.

**All three failed, so nothing changes.** Rushing yards came close.

## Everyone we project with a star out (decides it)

| Average miss | Player games (games) | Now | With the bump | Gain (95% range) | Seasons won | Other draws above zero | Result |
|---|---|---|---|---|---|---|---|
| RB rushing yards | 153 (132) | 27.52 | 26.91 | +0.61 (-0.20 to +1.40) | 4 of 5 | 0 of 20 | Failed |
| WR/TE receiving yards | 512 (156) | 25.17 | 25.09 | +0.08 (-0.04 to +0.21) | 3 of 5 | 0 of 20 | Failed |
| WR/TE receptions | 512 (156) | 1.800 | 1.813 | -0.012 (-0.025 to +0.000) | 2 of 5 | 0 of 20 | Failed |

## The teammate with the biggest part of his work

| | Beat our number now (95% range) | With the bump | Work projected now | With the bump | Real |
|---|---|---|---|---|---|
| RB rushing yards | 60.7% (52.6% to 68.7%) | 53.3% | 10.8 | 11.9 | 12.5 |
| WR/TE receiving yards | 57.1% (49.7% to 64.8%) | 55.3% | 7.1 | 7.3 | 7.2 |
| WR/TE receptions | 45.3% (37.9% to 53.0%) | 42.9% | 7.1 | 7.3 | 7.3 |

Work is carries for rushing yards, and targets for the other two.

## How to read this

- **Running backs: a real sign of a weak spot, but not proven.** When a back averaging 15 or more carries is out, the main backup
  beat our number 60.7% of the time, and got about 1.7 more carries than we projected. The bump helped in 4 of 5 seasons, but there are only
  132 games, and the range for the gain includes zero.
- **Receiving yards: a small gain that could be luck.** It won only 3 of 5 seasons.
- **Catches: no weak spot found.** The top remaining target beat our number 45.3% of the time, and our targets were already
  close. The bump made catches slightly worse.
- **What the model learned** for a star's work, against the one fraction it uses now. Rushing: 2018 13% to 19%, 2019 16% to 26%, 2020 15% to 26%, 2021 17% to 31%, 2022 19% to 34%. Receiving yards:
  2018 8% to 7%, 2019 10% to 21%, 2020 9% to 19%, 2021 8% to 21%, 2022 9% to 25%.
- No other cutoff or version was tried, and none should be on these seasons.

To repeat: `python -m scripts.compare_star_out`.
