# Stage 10 progress

For picking this up in a new conversation. The rules are in [CLAUDE.md](../CLAUDE.md).

**Stop and ask only if:** the free plan is missing a market, anything costs money, there is
a leak, a fix would change a rule or an existing model, or a test on 2023–2026 is next.

**Working rules:** one branch and pull request per phase. Merge only when all tests and a
GitHub dry run of the branch pass. Dry run `main` after merging, and revert the merge if it
fails. Print counts only: never a key, line or price.

**Exception (owner's decision, December 23, 2026):** revert a merge only if the failure comes
from our code, not from an outside website being down. Check the failed step's log to tell
which, then repeat the dry run. This was first used for pull requests 23 and 24, when the
weather site refused connections and every other step passed.

**Credits:** a dry run only asks for paid odds on a branch where `src/prop_lines.py` or
`scripts/save_prop_lines.py` changed, and then for one game (4 credits). A dry run of `main`
is free, because the branch was already checked.

## Phases

| Phase | Status |
|---|---|
| A. Save prop lines | Done, merged (pull request 21) |
| B. Projections | Done: all 4 markets passed |
| C. Matchups | Done: 0 of 20 tests passed, so nothing was kept |
| D. Chance of going over | Tuned and frozen. Not shown until tested on real lines |
| E. Player-based game total | Frozen as a challenger. It ties the stage 8 total |
| App: Player props page | Built. Live logging is in the `props` job |
| App: Player props on the Track record page | Built. Grades games from December 24, 2026 on |

## Decisions

- **Source:** The Odds API, free plan. 4 credits a game. The code stops at 450 a month.
- **Where lines are:** `prop_lines.csv` in the private repo `nfl-props-data`.
- **When:** kickoffs from 12:30 to 2:00 PM ET are saved the evening before (from 5 PM ET) and
  again on the day (from 11 AM ET). Others are saved from noon ET, within 18 hours of kickoff,
  and again after 2 hours if there is a run, such as night games at 6:07 PM.
- **7:00 AM run (owner's decision, December 24, 2026):** updates everything except prop lines.
  The workflow skips that step by the run's own schedule, so a late one never pays either.
- **New run times (owner's decision, December 24, 2026):** 11:03 AM instead of 11:30, and 12:08 PM
  instead of 12:20. The second starts at 11:13 and waits, because GitHub can be an hour late.
  The rules for saving lines didn't change, so neither do the credits. A comment in
  `src/prop_lines.py` still names the old times, because changing that file makes a dry run cost
  credits.
- **Budget (owner's decision, December 24, 2026):** before each save, keep enough credits for
  one save of every game left this month, then for evening-before saves. Updates get what is
  left. If credits run short, updates go first, then evening-before saves, and never a game's
  only save. The Odds API doesn't say which day its monthly count resets, so the code always
  uses the count it reports. If it hasn't reset on the 1st, extra saves are skipped.
- **Baseline:** the average and the median of the player's last 8 games.

## Phase B results (2018-2022, main group)

Full numbers: `outputs/stage10_results.json`. To repeat: `python -m scripts.compare_props`.

| Market | Our average miss | Last-8 average | Last-8 median | Seasons won |
|---|---|---|---|---|
| RB rushing yards | 27.23 | 29.23 | 29.33 | 5 of 5 |
| WR/TE receiving yards | 26.95 | 28.49 | 28.44 | 5 of 5 |
| WR/TE receptions | 1.833 | 1.903 | 1.916 | 5 of 5 |
| QB passing yards | 60.86 | 67.69 | 69.24 | 5 of 5 |

- **A leak was found and fixed before merging, with the owner's approval.** The work a
  departed teammate left behind used his share after his new team's game that week, which
  could be at the same time. The fix changed the average miss by under 0.001 yards.
- **Two bugs were fixed at the same time.** The expanded role group missed players on newer
  depth charts, which move an injured player down straight away, and counted every tied
  backup. The missing-teammate number could also be far too large. The rules didn't change.
- **The QB gain is partly flattering.** A QB's last 8 games include ones where he came in as
  a backup. Against his last 8 starts, the gain was about 3 yards instead of 7, still in all
  5 seasons. That was an extra check, not part of the rule.
- Expected yards (`load_ff_opportunity`) weren't tried, because it isn't confirmed which
  seasons its own model learned from.

## Phase C results

All five ideas were dropped in all four markets: [stage10_matchups.md](stage10_matchups.md).
Tests with planted effects show that the code does find real ones. The closest was yards
allowed to RBs, which won 4 of 5 seasons, but its range included zero.

**Two leaks were found after merging, and fixed.** Both were in inputs to ideas that had
been dropped, so nothing live used them.

- **Coaches:** a coach we hadn't seen started from an average that could include games on the
  same day. It now uses the average from the start of the day.
- **Styles:** a game with no close plays got the average passing rate of every season through
  2022. It now uses earlier days only.

| Gain in average miss | Before | After |
|---|---|---|
| Coaches, RB rushing yards | -0.0849 | -0.0850 |
| Coaches, WR/TE receiving yards | +0.0055 | +0.0055 |
| Coaches, WR/TE receptions | +0.0005 | +0.0005 |
| Coaches, QB passing yards | -0.1749 | -0.1706 |
| Styles, RB rushing yards | -0.0463 | -0.0442 |
| Styles, WR/TE receiving yards | -0.0667 | -0.0680 |
| Styles, WR/TE receptions | -0.0039 | -0.0039 |
| Styles, QB passing yards | -0.1787 | -0.1787 |

The other three ideas didn't change, and all 20 decisions are the same: dropped. The frozen
projections use neither input, and refitting them gave the same numbers, apart from rounding
in the 14th digit. Every other running average was checked by scrambling all results from a
given day on, for 4 days: no player row or team rating from that day or before changed.

The projections are frozen in `outputs/stage10_models.json`, trained on 2017-2022.

## Phase D results

Three shapes were compared on 2018-2022, with practice lines (the last-8 median, set to a
half number). "History", the shape of past misses, was best in all four markets, and is
frozen in `outputs/stage10_chances.json`. It beat the usual share of overs in 5 of 5 seasons
in every market. High chances were a little too high: for receiving yards, 71% happened 66%
of the time. Real lines are harder than practice lines, so expect less from the real test.

## Phase E results

Average miss on 2018-2022: players 10.97, stage 8 10.97, average of all earlier seasons
11.23, last 267 games 11.21, market 10.60. The gain over stage 8 is -0.001 points (95% range
-0.153 to +0.158). The stage 8 total stays the default. Frozen in `outputs/stage10_total.json`.

## Matchup labels and reasons

For showing only: no model, projection or pick changes. The code is `src/prop_reasons.py`.

- **Reasons:** start with everything ordinary except the player's role, then put back
  injuries, game script, opponent and wind, in that order, with the frozen model. They add up
  to the projection for all 24,576 projections in 2018-2022, before and after rounding.
- **Labels:** the opponent's step as a share of the projection before it. For each market,
  the top 10% of the main group in 2018-2022 are Strong plus and the next 15% Plus. Minus is
  the same. Cutoffs: `outputs/stage10_matchup_cutoffs.json`, set once by
  `python -m scripts.set_matchup_cutoffs`. A single week can have more or fewer of each.
- The labels haven't been tested on their own, and the pages say so.

## Live grading (owner's decision, December 24, 2026)

Live projections are graded on the Track record page, for games from December 24, 2026 on. This
never changes the frozen models. The rules are in CLAUDE.md, and the code is `src/prop_record.py`.

- **Results:** the last step of the `props` job saves public stats in
  `predictions/prop_results.json`, again on every run, so corrections count. A game waits for its
  score, stats and snap counts.
- **Lines:** the website joins them in when the page opens. Nothing that uses a line is saved.
- **Gap sizes:** set before any result, at about 20% and 40% of each stat's usual miss on
  2018-2022. That is about the same scale as 2 and 4 points are for the spread.
- **Not graded:** a player missing from a game's last saved lines has no line. A player who
  dropped out of our log before kickoff is left out.

## Next step: the one-time test on 2023-2026

**On hold (owner's decision, December 23, 2026).** The owner is waiting on the $59 plan and
this test. It only covers games through December 21, 2026. Until the owner approves the test, all
stage 10 models stay frozen and no chance of going over is shown.

**Ask the owner first.** Nothing from 2023 to December 21, 2026 has been scored. The test needs:

- the $59 Odds API plan for one month, for about 1,080 games of past lines (41 credits each,
  roughly 44,000). `MOST_CREDITS` in `src/prop_lines.py` counts all credits used that month,
  so live saves would stop unless the cap is handled first.
- each past line taken at the time the live run would have saved it
- to compare projections with the last-8 figures and the line, check the chances, compare our
  side with the break-even rate at the saved prices, and test the player-based total

The injury data for 2025 and 2026 doesn't say when it was posted. Nothing is changed because
of the test.

## Done by the owner

- `PROPS_READ_TOKEN` is in Streamlit's secrets and works: on December 24, 2026 the live Player
  props page showed all 22 lines for HOU at PHI.
