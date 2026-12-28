# Stage 25 results: a boost for replacements when the main player is out

By the rules in [stage25_definitions.md](stage25_definitions.md), committed first (d635c3c). It ran once, on 2018–2022, with each season
predicted from earlier ones. 2023–2026 wasn't loaded, and no betting lines or prop credits were used.

**All three failed, so nothing changes, live or in the background.** Replacements won't be tested again on these seasons.

## The players who get the boost (decides it)

| Average miss | Player games (games) | Now | With the boost | Gain (98% range) | Seasons better | Result |
|---|---|---|---|---|---|---|
| RB rushing yards | 266 (240) | 24.11 | 23.99 | +0.12 (−1.19 to +1.44) | 2 of 5 | Failed |
| WR/TE receiving yards | 336 (202) | 21.96 | 21.69 | +0.28 (−0.44 to +0.99) | 2 of 5 | Failed |
| WR/TE catches | 336 (202) | 1.542 | 1.534 | +0.008 (−0.054 to +0.069) | 3 of 5 | Failed |

For everyone we project, the average miss went from 26.59 to 26.52 for rushing yards and from 25.85 to 25.84 for receiving yards. For
catches it got worse by 0.0001, so catches failed that part too.

## The boost removed the lean, but the misses stayed about as big

| | Beat our number now | With the boost | Work projected now | With the boost | Real |
|---|---|---|---|---|---|
| RB rushing yards | 60% | 47% | 9.6 | 11.8 | 11.4 |
| WR/TE receiving yards | 55% | 49% | 3.5 | 4.2 | 4.1 |
| WR/TE catches | 55% | 46% | 3.5 | 4.3 | 4.0 |

Work is carries for rushing yards, and targets for the other two.

- **We are too low on these players, and the boost put their work about right on average.** It learned to add 11 to 13 percentage points of the
  team's carries, or 2 to 3 points of its targets.
- **That didn't make the projections reliably closer.** Some replacements take over the whole job and others share it. Raising all of them helps with the first
  kind and hurts with the second.
- **The pattern was found on these same seasons,** so even a pass would have been weak evidence.

## Only those below the main group's cutoff

These are the players in the site's "Expanded role" group. They beat our number 61.5% of the time for rushing yards (182 player games, 95% range
54% to 68%) and 55.8% for receiving yards (251 player games, 50% to 62%).

To repeat: `python -m scripts.compare_replacements`. The first plan, to test 2013–2022, stopped because of
[the data](stage25_data_check.md).
