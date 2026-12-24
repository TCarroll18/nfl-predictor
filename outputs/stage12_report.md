# Stage 12 results: weather and QB changes in the total

Tested on 2018-2022 only, on December 24, 2026. The rules were pushed first, in commit 7a17b8a:
[stage12_definitions.md](stage12_definitions.md). 2023-2026 wasn't loaded.

## The total passed

| Average miss, in points | Games | Stage 8 | New | Gain (95% range) | Seasons won |
|---|---|---|---|---|---|
| **All games (the rule)** | 1,372 | 10.97 | 10.83 | +0.14 (+0.06 to +0.22) | 5 of 5 |
| Games it is about | 361 | 10.93 | 10.47 | +0.46 (+0.21 to +0.70) | 5 of 5 |
| Every other game | 1,011 | 10.98 | 10.95 | +0.03 (-0.04 to +0.09) | 3 of 5 |

## Each input alone, for information only

| Input | Gain, all games (95% range) | Seasons won | Gain, the 361 games (95% range) |
|---|---|---|---|
| Wind | +0.04 (-0.02 to +0.10) | 4 of 5 | +0.13 (-0.09 to +0.34) |
| Rain | +0.03 (-0.01 to +0.06) | 5 of 5 | +0.17 (+0.05 to +0.28) |
| QB change | +0.07 (+0.03 to +0.12) | 5 of 5 | +0.16 (+0.05 to +0.27) |

How many points each moves the total, in the version with all three:

| Input | What it is worth | Biggest move in 2018-2022 | Games it moved a point or more |
|---|---|---|---|
| Wind | -0.43 for each mph above 10 | -9.1 | 146 |
| Rain | -0.29 for each 10% chance of rain | -2.8 | 105 |
| QB change | 1.3 for each 0.10 of rating | -4.0 | 276 |

Weights are the ones learned on 2006-2022. Moves are the ones each season would really have had.

## Rain in the player projections

| Stat | Gain (95% range) | Seasons won | Result |
|---|---|---|---|
| RB rushing yards | -0.006 (-0.030 to +0.020) | 2 of 5 | Dropped |
| WR/TE receiving yards | +0.033 (+0.010 to +0.057) | 5 of 5 | Passed, but not used |
| WR/TE receptions | +0.001 (-0.001 to +0.002) | 3 of 5 | Dropped |
| QB passing yards | +0.017 (-0.140 to +0.168) | 2 of 5 | Dropped |

The receiving gain is tiny: the average miss goes from 26.95 to 26.92 yards. In the 106 games with a
50%+ chance of rain it goes from 25.04 to 24.59. With four tests, one could pass by luck.

## Limits

- Past games use the QBs who started. Live, the starter can be wrong or unconfirmed.
- The betting market was still closer, at 10.60.
- This is one test on five seasons. It hasn't been checked on 2023-2026.

To repeat: `python -m scripts.compare_stage12` and `python -m scripts.compare_prop_rain`.

## Owner's decisions, December 24, 2026

- **Use the new total,** with step 3 on this branch.
- **Leave rain out of receiving yards,** although it passed. The gain, 0.03 yards on an average miss
  of 27, is too small to justify changing a frozen projection. No player projection uses rain.
- **The QB part of the "what moved it" line only shows for a new starter.** Otherwise the line would
  show on almost half of games. The total itself always counts the QB change.

## How it works live

- `scripts/save_rain.py`, then `scripts/log_totals.py`, run after the picks, forecasts and signals.
- `predictions/total_log.csv` holds the total we show. `predictions/score_log.csv` still has the
  stage 8 total, which the player projections keep using.
- The site puts the new total over the old one and works out the score from it
  (`src/live_totals.py`). If the log is missing, it shows the stage 8 total.
- The changeover date on the Track record page is the first row's date, so nobody has to set it.

## Where this stopped, December 24, 2026

Everything is on the branch `stage-12-weather-total`. **Nothing is merged,** so the site still shows
the stage 8 total, and rain isn't being saved yet.

- **Done:** the frozen total (`outputs/stage12_total.json`), its log, the cards, the breakdown, the
  Track record and How it works pages, tests, and screenshots with made-up examples.
- **Next:** the owner looks at the screenshots, then approves the merge. After merging, dry run
  `main`, reboot the site (it needs one when imported files change), and check that the first real
  run adds `predictions/rain_log.csv` and `predictions/total_log.csv`.

A dry run always shows 0.0 rain points until a real run has saved a rain forecast, because it saves
nothing for the total to read. Checked with a temporary rain log for Texans at Eagles: a 100% chance
of rain takes 2.6 points off. After merging, check that the first real run shows rain points.
