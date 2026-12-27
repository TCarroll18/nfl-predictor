# Stage 20 results: backup running backs, and easier matchups

By the rules in [stage20_definitions.md](stage20_definitions.md), committed first (bb88627). Only 2018-2022 was scored, each
season predicted from earlier ones. 2023-2026 wasn't loaded, and no prop lines were used.

- **A, backup running backs: failed.**
- **B, easier matchups: 6 of 7 stats failed.** RB receiving yards passed, by lowering projections, which is the
  opposite of the idea.

**Nothing is live. The owner decides.**

## A. Backup running backs

**We do run a little low for the next back, but the correction didn't make projections more accurate.** With the lead back out, the
next back beat our number 55.7% of the time (95% range 50.0% to 61.5%). The other backs didn't (45.9%).

| Games with the lead back out | Now | With the correction |
|---|---|---|
| Average miss, all remaining backs (406) | 25.38 | 25.39 |
| Carries projected (10.9 real) | 10.2 | 11.1 |
| Beat our number | 52.5% | 46.8% |

- The gain was -0.01 yards (-0.50 to +0.47), better in 2 of 5 seasons. It needed 4 and a range above zero.
- The model learned that the next back picks up about 14% to 21% of the lead back's usual share, on top of the missing
  work it already gives him. That moved him from slightly too low to slightly too high.
- For the next back alone (271), the miss went from 27.19 to 27.10: +0.09 (-0.59 to +0.78), 3 of 5 seasons.
- All projected backs together went from 26.96 to 26.94, so that part of the rule was met.

## B. Easier matchups

An earlier test hadn't answered this. Stage 10 tested new matchup inputs, not the label.

| Stat | Easier players who beat us | Gain (95% range) | Seasons won | Result |
|---|---|---|---|---|
| RB rushing yards | 54.7% (50.9% to 58.6%) | +0.106 (-0.425 to +0.637) | 3 of 5 | Failed |
| WR/TE receiving yards | 51.5% (49.2% to 53.8%) | -0.100 (-0.217 to +0.014) | 3 of 5 | Failed |
| WR/TE receptions | 51.6% (49.1% to 54.1%) | -0.005 (-0.010 to +0.001) | 2 of 5 | Failed |
| QB passing yards | 49.9% (45.6% to 54.3%) | -0.629 (-1.316 to +0.066) | 1 of 5 | Failed |
| RB receptions | 48.8% (45.3% to 52.3%) | -0.004 (-0.010 to +0.001) | 1 of 5 | Failed |
| RB receiving yards | 45.0% (41.7% to 48.2%) | +0.061 (+0.003 to +0.119) | 4 of 5 | Passed |
| QB rushing yards | 44.8% (41.8% to 47.8%) | +0.005 (-0.100 to +0.109) | 3 of 5 | Failed |

- **Only RB rushing yards showed the pattern we were looking for,** and correcting it didn't lower the miss reliably.
- **RB receiving yards passed the other way.** Easier players beat us only 45.0% of the time, so the correction lowers them
  by 2% to 8%. Tougher players beat us just as rarely (45.3%), so this looks like stage 19's known problem, that
  the stat runs slightly high for everyone, and not a matchup effect.
- The gain is 0.06 yards on an average miss of 13.4, for about a quarter of these players. All 20 other random draws were above zero,
  but with seven tests one can pass by luck.

## Checks

- Scrambling every carry from week 9 of 2021 on changed none of the 419 missing lead backs known by then.
- Every starting point matched the version in use.
- B's first run stopped on a bug before scoring anything: repeated row numbers mixed up the weights. The fix didn't change
  the method, and a test now covers it.

To repeat: `python -m scripts.compare_stage20 A`, or `B`.
