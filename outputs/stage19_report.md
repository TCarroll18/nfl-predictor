# Stage 19 results: three new player props

**All three passed on 2018-2022, by the rules in [stage19_definitions.md](stage19_definitions.md),** which were
committed first (e939667). 2023-2026 wasn't loaded for the test. **The owner
approved all three on December 26, 2026, to go live that evening.**

| Stat | Player games | Our average miss | Last-8 average | Last-8 median | Seasons won |
|---|---|---|---|---|---|
| RB receptions | 3,679 | 1.524 | 1.624 | 1.604 | 5 of 5 against each |
| RB receiving yards | 3,679 | 14.10 | 15.68 | 15.07 | 5 of 5 against each |
| QB rushing yards | 2,611 | 11.05 | 11.61 | 11.61 | 5 of 5 against each |

| Stat | Gain over the average (95% range) | Gain over the median (95% range) |
|---|---|---|
| RB receptions | 0.100 (0.078 to 0.123) | 0.080 (0.057 to 0.103) |
| RB receiving yards | 1.58 (1.30 to 1.85) | 0.97 (0.73 to 1.21) |
| QB rushing yards | 0.56 (0.36 to 0.77) | 0.56 (0.35 to 0.77) |

All 20 other random draws were above zero in every comparison.

## The QB test was run twice, because of a bug

**The first run failed, but it didn't test the QB method in the rules.** The test sends each stat to
another process, and a check there wrongly decided it wasn't the QB stat. So it projected QB rushing as
pass attempts x yards per carry. That missed by 12.35 yards and lost in 5 of 5 seasons.

It was found because that report had no numbers for designed runs, scrambles or kneel-downs. The fix
(82f0609) changed only that check, not the method, settings or rules. The second run was the first time
the committed method ran. The running back results didn't change. Both runs are listed here so anyone
can judge that.

## How to read this

- **Our numbers run slightly high as a middle estimate.** Players beat them 46.5% of the time for RB
  receptions, 46.6% for RB receiving yards and 46.1% for QB rushing, where 50% is ideal. For receptions, part of
  that could be that real results are whole numbers.
- **The bar is a player's recent average, not a betting line.** Nothing here shows we'd beat a line.
- **QB rushing against his last 8 starts:** the gain was 0.64 yards (0.43 to 0.87), in 5 of 5 seasons. So
  relief appearances don't explain it.
- **QB rushing is hard to predict.** An average miss of 11 yards is large next to an average of 16.
- **The parts were close on average:** 1.31 designed runs projected and 1.40 real, 1.56 and 1.55 scrambles, and
  0.70 and 0.65 kneel-downs. A kneel-down averages about -1.1 yards, and sportsbooks count them.
- **Expanded role running backs** (205, not part of the rule): 1.45 against 1.53 and 1.63 for receptions, and
  12.3 against 12.9 and 13.6 for yards.
- These seasons have been used to test many ideas, so a pass is weaker evidence than on fresh ones.

## Leaks

Before scoring, every result from week 9 of 2021 on was scrambled. None of the 11,056 rows through that week
changed.

## Lines

All three are already in the lines we save, because those markets cover every position. In the first 4
games of week 16, 14 running backs had receiving lines and 8 QBs had rushing lines. No new market or
credit is needed.

## Preview for week 16

[stage19_preview.csv](stage19_preview.csv) has this week's projections, pushed before Bengals at Colts kicked
off. **They are not live and not graded.** The models are frozen in [stage19_models.json](stage19_models.json),
learned on 2017-2022. The script that made it was removed once `scripts/predict_new_props.py` replaced it.

## Live rules, set on December 26, 2026, before any result

- They are graded for games from December 26, 2026 on. The date was first December 27, and was moved before that
  night's 8:00 PM kickoff, when an earlier merge let that game be covered. Bengals at Colts, earlier that day, doesn't
  count: its projections were only in the preview, and were never logged.
- Gap sizes are about 20% and 40% of each stat's usual miss, with both ends in Medium: 0.3 to 0.6 catches, 3 to 6
  receiving yards and 2 to 4 QB rushing yards.
- Matchup labels use the same 10% and 25% cutoffs as the other stats, from 2018-2022
  ([stage19_matchup_cutoffs.json](stage19_matchup_cutoffs.json)). For QBs, the opponent is rated by the yards it
  allows starting QBs on designed runs and scrambles.

To repeat: `python -m scripts.compare_new_props`.
