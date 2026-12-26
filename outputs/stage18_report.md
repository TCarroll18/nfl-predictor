# Stage 18 results: missing players in the total

**Result: failed. The owner chose to use it anyway** (see the end). No other setting is tried.

Tested once, on 2018-2022 only, on December 26, 2026. The rules were committed first, in 73fa1da:
[stage18_definitions.md](stage18_definitions.md). 2023-2026 wasn't loaded.

| Average miss, in points | Games | Current | New | Gain (95% range) | Seasons won |
|---|---|---|---|---|---|
| **All games (the rule)** | 1,372 | 10.83 | 10.77 | +0.06 (-0.01 to +0.12) | 4 of 5 |
| Games it moved a point or more | 517 | 10.74 | 10.67 | +0.07 (-0.10 to +0.24) | 3 of 5 |

| Rule, fixed beforehand | Met? |
|---|---|
| Lower average miss | yes |
| Better in at least 4 of 5 seasons | yes (4) |
| 95% range excludes zero | **no** |
| Above zero in 20 of 20 other draws | **no** (0 of 20) |

Gain by season: 2018 +0.03, 2019 +0.08, 2020 +0.14, 2021 -0.01, 2022 +0.06.

## Each input alone, for information only

| Input | Gain, all games (95% range) | Seasons won | Other draws above zero |
|---|---|---|---|
| Missing offense | +0.02 (-0.00 to +0.04) | 4 of 5 | 2 of 20 |
| Missing defense | -0.00 (-0.06 to +0.06) | 3 of 5 | 0 of 20 |

## What each player is worth

Learned on 2016-2022, a full-time player newly missing moves the total by -0.86 points on offense and
+1.00 on defense. Both go the expected way. The offense number wasn't steady: learned from 2016-2017 alone
it was -0.07, and it grew each season as more games were added.

## These seasons weren't fresh

A separate check, made before the rules, had already seen these seasons. It found about +1.05 points for
each missing defender and -0.90 for each missing offensive player in 2018-2022, but nothing in 2013-2017.
So the idea was partly suggested by the seasons it was tested on, and it still didn't pass.

## Limits

- 2018 had only two seasons to learn from, because older rosters don't show reserve lists.
- Failing doesn't show that injuries never matter to totals. The gain was too small to tell from luck.

## Owner's decision, December 26, 2026

- **Use the injury-adjusted total live, even though it failed its rule.** The gain was 0.06 points a game,
  with a 95% range of -0.01 to +0.12, and it was better in 4 of 5 seasons. The rule and the result haven't
  changed. It becomes `total-v3`, with the weights above, in [stage18_total.json](stage18_total.json).
- The decision was made after seeing this result and this week's before-and-after totals. No week 16
  game with the new total had been played.
- **The previous total is still logged** in the background, and the Track record page compares the two.
- **The way back, set before any live result:** after its first 100 finished live games, by kickoff, if the
  injury version has the higher average miss on those games, we switch back to the previous total.

To repeat: `python -m scripts.compare_stage18`.
