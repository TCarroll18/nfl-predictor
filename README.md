# NFL Game Predictor

**🏈 Live website: [tcarrnflpicks.streamlit.app](https://tcarrnflpicks.streamlit.app)**

Predicts the home team's chance of winning each NFL game, using only
information available before kickoff. Betting lines are used as a benchmark,
never as a model input.

The roadmap and modeling rules are in [CLAUDE.md](CLAUDE.md). Results from each
stage are in [outputs/](outputs/).

## Setup

```
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt
python -m pytest
```

One test downloads real play-by-play data, so the tests need the internet.

## Dashboard

```
streamlit run app.py
```

It opens on this week's picks, with pages for the track record, ratings and how it
works. It only reads saved files and final scores.

`python -m scripts.save_ratings` updates the Ratings page. Automatic runs do this too.

## Automatic runs

[One workflow](.github/workflows/update.yml) decides when to run on GitHub, and
[another](.github/workflows/run.yml) does the update. It logs win and score predictions for this week's games that haven't kicked off, updates the ratings,
final scores and final lines, and pushes to `main`. Its **Run workflow** button (Actions tab, "Update
predictions") starts as a dry run, which saves nothing.

Updates are planned for 7:00 AM, 11:03 AM and 12:08 PM Eastern every day, 2:47 PM on Saturday and
Sunday, and 6:07 PM from Thursday to Monday. The 7:00 AM run updates everything except prop lines, which it never asks for.

GitHub can start a run up to an hour late. The noon injury data comes out just after 12:00, so
a run planned for after that could miss the 1:00 PM games. The 12:08 PM update therefore starts
at 11:13 AM and waits. If the new injury file isn't out by 12:08, it checks again every two
minutes until 12:20, then uses the latest one and shows a notice. Other runs can go ahead while
it waits. Two updates never overlap: one that is ready while another is running waits its turn,
and none is cancelled.

If last night's snap counts aren't out in the morning, nothing is logged and the run still
counts as a success. It only fails if they are still missing at 12:08 PM.

The website loads its saved files from GitHub's `main` branch, and checks for new ones about
every 5 minutes, so it doesn't need a restart after a run. Each check is one download from a
single commit, using no key. If GitHub can't be reached, it uses the last download or the
copies that came with the app, and says so. If a run has saved only some of its files, every
page says "Update in progress". To use the files on your own computer instead, start it with
`SITE_DATA=local streamlit run app.py`.

**To set another player's status,** such as after the inactive lists come out, add a row to
[player_status_overrides.csv](player_status_overrides.csv) and push it to `main`, then run an update:

```
season,week,team,player,status,reason
2026,16,CIN,Chase Brown,Out,"Inactive, ankle"
```

The status is Out or Active. It changes the missing regulars, the total, the player projections and the
injury report, for that week only and never after kickoff. A row with a mistake is ignored with a
warning, and the update goes on.

**To show a player projection set by hand,** add a row to
[hand_projections.csv](hand_projections.csv) before kickoff and push it to `main`. It needs no update:

```
season,week,team,player,market,projection,reason
2026,16,SF,Jordan Watkins,receptions,2.3,"Halfway between the model and his average in 2 games without Evans and Deebo (3.5 catches)"
```

It changes only the Player props page, which shows the model's number beside it. The model's number is
still the one that is logged, graded and used in Quick picks.

**To correct a quarterback,** add a row to [qb_overrides.csv](qb_overrides.csv) and
push it to `main`:

```
season,week,team,qb,reason
2026,16,NO,Spencer Rattler,Expected Week 16 starter
```

- Use the QB's full name. Put the reason in quotes if it has a comma. It is shown on
  the website.
- A row only applies to its own week, and stops mattering once the game kicks off.
- A row with a mistake is ignored, the card shows "QB unconfirmed", and the run
  shows as failed. Everything else is still logged.
- If a corrected QB is later Out, Doubtful or on reserve, the first available QB on
  the depth chart is used instead, and shown as unconfirmed.

**A run fails** if the data is stale or missing, a logged prediction was edited, a
correction has a mistake, or anything couldn't be saved. The update times on the
website only change after a run with no problems.

**Wind forecasts** for outdoor games in the next 36 hours are saved last, in
`predictions/forecast_log.csv`. They come from Iowa State University's free archive of
National Weather Service forecasts. The win and margin models don't use them. If
the weather site is down, the run tries again three times, then leaves the forecast out and
shows a warning. It only shows as failed once a game has gone 24 hours without a forecast.
Either way, the picks, scores, final results and prop lines aren't affected.

**The total we show** is logged after the signals, in `predictions/total_injury_log.csv`. It is the total
below, adjusted for missing players on both teams. That adjustment
[failed its test](outputs/stage18_report.md): the gain was 0.06 points a game (95% range −0.01 to +0.12). The
owner chose to use it anyway on December 26, 2026. If it has the higher average miss after 100 live games,
we switch back.

**The previous total** is still logged in the background, in `predictions/total_log.csv`. It is the
stage 8 total from `predictions/score_log.csv`, adjusted for forecast wind, forecast rain
(`predictions/rain_log.csv`) and QB changes. On 2018–2022 it cut the average miss from 10.97 to
10.83 points: [outputs/stage12_report.md](outputs/stage12_report.md). If this step fails, the
picks aren't affected, and the site keeps the last total.

**Tracked signals** are logged after the wind forecasts, in `predictions/signal_log.csv`: four ideas
about where the betting market might be off, defined in
[outputs/stage9_definitions.md](outputs/stage9_definitions.md). They are separate from
the models and aren't advice. A row is added when a signal turns on or off, or its line
moves, so the first row has the early line. The last row before kickoff counts. After
each game, the final lines are saved in `predictions/signal_final_lines.csv`.

**Player props** come after all of that, in a second job that can't affect the first. If
it fails, the picks are still logged. It does three things:

- **Saves prop lines** from [The Odds API](https://the-odds-api.com) in a private repo,
  because its terms ban sharing the data as raw files. It needs two Actions secrets:
  `ODDS_API_KEY`, and `PROPS_DATA_TOKEN` (which can write to that repo). Times are Eastern:
  - Every game is saved twice, with all four stats each time. The early save is by the 6:07 PM
    run the evening before. If there wasn't one, as for Thursday games, it is at noon that day.
  - The late save depends on kickoff: the 12:08 PM run for games up to 3:30 PM, after the 1:00 PM
    games' inactive players are out, the 2:47 PM one up to 6:45 PM, and the 6:07 PM one after that. On weekdays, which have
    no 2:47 PM run, games from 3:30 to 6:45 PM use the noon one. If a run is missed, the next one saves it.
    Nothing is saved after kickoff: a game whose late save never happened is marked as missing it.
  - Games before 12:30 PM, such as in London, are saved once, the day before.
  - A save costs 4 credits, and it stops at 450 a month. The count resets on the 1st. If credits run short, early saves are
    skipped first, to keep enough for every game's late one.
  - A dry run costs 4 credits on a branch where this code changed, and otherwise none.
- **Logs player projections** in `predictions/props_log.csv`, and a game total built from
  them in `predictions/props_total_log.csv`. A row is added when a projection changes or a
  player drops out. The last row before kickoff counts. What drives each one (recent
  workload and efficiency, injuries, game script, opponent and wind) is saved after that, in
  `predictions/props_details.json`, for the matchup labels. The labels don't change a
  projection or a pick. Receiving yards and catches use the stage 17 version, and rushing
  yards the stage 23 one.
  WRs and TEs get a small boost when the opponent is missing two or more starting cornerbacks. That was the owner's
  decision, not a tested result, and the unboosted number is logged in `predictions/props_unboosted_log.csv`.
  A second one, when a team's top receiver has just gone out, also changes its QB's passing yards, and the number with
  neither is logged in `predictions/props_unadjusted_log.csv`.
  The version each used before is still logged in `predictions/props_old_log.csv`, for comparison only.
  Expanded role receivers with too few recent targets show "Not enough history" from December 31, 2026 on, by the
  [rules](outputs/not_enough_history_rules.md). The choice is saved before kickoff in `predictions/props_hidden_log.csv`.
- **Saves the quick picks** for the first page in `predictions/quick_picks_log.csv`: the most
  confident winners, and the biggest gaps from the market divided by each number's usual miss on
  2018–2022. The rules were set before the first list (`outputs/quick_picks_rules.md`). The public
  file never holds a prop's line, price, gap or rank.
- **Logs the newer projections,** RB receptions, RB receiving yards and QB rushing yards, in
  `predictions/props_new_log.csv`, with their reasons in `predictions/props_new_details.json`. This is
  its own step, so it can't affect the others. A quarterback who isn't confirmed gets no projection.
- **Rates player props** from 1 to 5 stars, or Skip, by [rules fixed first](outputs/star_rules.md). The ratings are worked out from
  lines, so they are only saved in the private repo, in `star_log.csv`. This step asks for no lines and changes no projection.
- **Saves player results,** from public stats, in `predictions/prop_results.json` (and
  `predictions/prop_new_results.json` for the newer ones). They are
  saved again on every run, so late stat corrections count. The Track record page compares them
  with the projections and lines when someone opens it, so no line is ever saved here.

For the website to show lines, Streamlit's secrets need `PROPS_READ_TOKEN`, a token that can
only read the private repo. Without it, the pages show projections and results only.

**The picks page shows the next update time,** read from the workflow file. To change
the times, edit only that file. "Update running late" means no run has finished
without problems within 45 minutes of a scheduled time, so check the Actions tab: the
run may be late, or it may have failed.

**A run logs nothing, and still succeeds,** if the next game is over a week away or
the new week's rosters aren't out. Missing rosters fail the run once the week's first
game is less than 48 hours away.

Run `git pull` before working on your own copy, because GitHub adds commits.

## Live predictions

```
python -m scripts.predict_live --dry-run    # show everything, save nothing
python -m scripts.predict_live              # confirm the QBs, then save and push
python -m scripts.predict_live --auto       # ask nothing, as the workflow does
```

This downloads fresh data and predicts every game this week that hasn't kicked
off. It lists each assumed starting quarterback, with doubtful cases first, and
saves nothing until they are confirmed. It stops if the data is stale or missing.

Run it after the final injury reports are in. The injury, roster and depth chart
data updates at about 2 AM and noon Eastern each day.

Once the predictions are on GitHub, it saves the reasons and missing players
behind them in `predictions/live_details.json`, for the injury report and reasons on each
card. If that fails, the
predictions stand, but the run is reported as failed. To try again, run
`python -m scripts.save_live_details`.

Last, it logs a predicted margin, total and score for each game in
`predictions/score_log.csv`. This is a separate, add-only file, and it works the same
way: the predictions stand, but the run is reported as failed. To try again before kickoff, run
`python -m scripts.save_live_scores`.

Predictions go in `predictions/live_log.csv`:

- **Three models are logged:** the chosen model from stage 5 (logistic regression with
  seven inputs), the earlier default (original Elo + QB change) and the stage 4
  challenger. Their weights are frozen from seasons before 2023, in
  [outputs/final_model.json](outputs/final_model.json) and
  [outputs/live_settings.json](outputs/live_settings.json).
- **Rows are only added**, never edited or deleted. The last one logged before
  kickoff counts.
- **Each run is pushed to GitHub straight away**, to show it came before kickoff.
- **Betting lines are saved as a benchmark only.**
- **No accuracy is shown** by this script.

`python -m scripts.check_live_inputs` checks that the live code gives the same
inputs and predictions as the stage 5 code on past games.

## Player props

Projections for RB rushing yards, WR/TE receiving yards, WR/TE receptions and QB passing
yards. Each is volume times efficiency. On 2018–2022, predicting each season from earlier
ones, all four beat a player's last 8 games in 5 of 5 seasons:

| Average miss | Ours | Last 8 average | Last 8 median |
|---|---|---|---|
| RB rushing yards | 27.23 | 29.23 | 29.33 |
| WR/TE receiving yards | 26.95 | 28.49 | 28.44 |
| WR/TE receptions | 1.83 | 1.90 | 1.92 |
| QB passing yards | 60.86 | 67.69 | 69.24 |

Three more were tested later, by [rules fixed first](outputs/stage19_definitions.md), and also won 5 of 5
seasons ([results](outputs/stage19_report.md)):

| Average miss | Ours | Last 8 average | Last 8 median |
|---|---|---|---|
| RB receptions | 1.52 | 1.62 | 1.60 |
| RB receiving yards | 14.10 | 15.68 | 15.07 |
| QB rushing yards | 11.05 | 11.61 | 11.61 |

They run slightly high: players beat them about 46% of the time, not half. They are graded for games from
December 26, 2026 on, a date set before that night's 8:00 PM kickoff. Bengals at Colts, earlier that day,
doesn't count, because its projections were never logged.

- **Stars rank how strong the case is for one side of a line.** They come from how far our projections missed on 2018–2022
  ([rules](outputs/star_rules.md)). On stand-in lines, the chances behind them held up within 4 points in every group but three: passing
  yards at 70% or more (4 points too high), and two for QB rushing yards (5 to 6), which aren't rated. No chance is shown.
- **A Role Score for running backs passed** on 2018–2022, cutting the rushing yards miss from 27.23 to 26.85
  ([results](outputs/stage23_report.md)). Those seasons had already been used to study backups.
- **No matchup idea helped.** Five ideas were tested in four markets, and
  [none of the 20 tests passed](outputs/stage10_matchups.md).
- **The game total built from players ties the main one:** both miss by 10.97 points.
- **Not tested yet on 2023–2026,** so no chance of going over a line is shown. Games from
  December 24, 2026 on are graded against real prop lines on the Track record page.

Progress and decisions are in [outputs/stage10_progress.md](outputs/stage10_progress.md).
`python -m scripts.check_live_props` checks that the live code matches the tested code.

## Player-value injuries (stage 11)

We also tested rating each missing player by how good he is. It didn't beat the current
model on 2018 to 2022, so we don't use it. Its log loss was 0.6251 against 0.6242, and it
won 1 of 5 seasons. The test is closed, and the results are in
[outputs/stage11_report.md](outputs/stage11_report.md).

## Compared with the betting market

The market was the better forecaster in both periods. The gap is clear in
2018–2022. In 2023–2026 it is smaller, and the 95% range just includes zero.
Lower log loss is better.

| Seasons | Games | Model log loss | Market log loss | Model accuracy | Market accuracy | Model's gain (95% range) |
|---|---|---|---|---|---|---|
| 2018–2022 | 1,340 | 0.6242 | 0.6093 | 64.1% | 65.1% | −0.0148 (−0.0246 to −0.0054) |
| 2023–2026 | 1,046 | 0.6176 | 0.6086 | 66.7% | 67.7% | −0.0090 (−0.0191 to +0.0009) |

- **When they disagreed by 5 points or more, the market was closer on average.**
  At 10+ points in 2023–2026, the range includes zero.
- **Under 5 points, the results conflict.** The market was slightly closer in
  2018–2022 and the model in 2023–2026, so this isn't a reliable edge.
- **Blending in the model adds nothing measurable.** The best blend on 2018–2022
  was 3% model and 97% market. On 2023–2026 its gain over the market alone was
  +0.0001 (−0.0002 to +0.0004).
- **All 10 of the biggest disagreements were in the last week of the regular
  season**, when some teams rest players. The model doesn't know which teams will.

This compares forecasts. It isn't evidence that anyone could make money betting.

Charts: [calibration](outputs/stage6_calibration.png) and
[size of disagreement](outputs/stage6_disagreement_size.png). Tables:
[overall](outputs/stage6_comparison.csv), [by size](outputs/stage6_by_gap.csv),
[calibration](outputs/stage6_calibration.csv) and
[the 10 biggest disagreements](outputs/stage6_disagreements.csv).

```
python -m scripts.save_stage6_predictions   # rebuild 2018-2022, checked against stage 5
python -m scripts.compare_market fit        # fit the blend on 2018-2022
python -m scripts.compare_market final      # report on 2023-2026, which runs once
python -m scripts.explain_disagreements     # look for reasons, using what happened
python -m scripts.plot_market               # draw the charts and tables
```

## Margin, total and score

The margin comes from the chosen model's win chance, so it always favors the pick.
The total is a small ridge regression. Both were frozen on 2016–2022, then tested
once on 1,079 games from 2023 to December 21, 2026.

| Average miss in points | Margin | Total |
|---|---|---|
| Ours | 9.89 | 10.54 |
| Average of all earlier seasons | 11.02 | 10.85 |
| Average of previous 267 games | 11.06 | 10.81 |
| Betting line | 9.69 | 10.18 |

Both beat the simple averages, the total only slightly. The betting lines were more
accurate than both. The 8-in-10 ranges held 78% of margins and 82% of totals.

**Against the line,** we checked which side of the market's number ours was on, and
whether the result landed on that side. This backtest ran once on the same 1,079 games.
Records are wins-losses-pushes, and pushes are left out of the percentage.

| Gap from the market | Spread | Total |
|---|---|---|
| All games | 536-517-26, 50.9% (48% to 54%) | 544-528-7, 50.7% (48% to 54%) |
| Under 2 points | 302-297-17, 50.4% (46% to 54%) | 288-248-6, 53.7% (49% to 58%) |
| 2 to 4 points | 175-160-8, 52.2% (47% to 58%) | 147-170-0, 46.4% (41% to 52%) |
| More than 4 points | 59-60-1, 49.6% (41% to 58%) | 109-110-1, 49.8% (43% to 56%) |

The ranges are 95% ranges. At standard -110 odds, 52.4% is needed to break even. No
group's range is entirely above that, and wider gaps didn't do better, so there is no
sign that our numbers beat the market's. The Track record page shows the same results
for live games, with the groups labeled Toss-up, Lean and Strong, using the line saved with each prediction, plus how the line moved.

```
python -m scripts.compare_stage8          # 2018-2022: check the rule and freeze
python -m scripts.run_stage8_test final   # 2023-2026, which runs once
python -m scripts.run_line_backtest final # against the line, which runs once
python -m scripts.check_live_scores       # check the live totals match the test
python -m scripts.check_hidden_props      # grade the "Not enough history" numbers
python -m scripts.compare_stars           # 2019-2022: test the ranges behind the stars
```

## Limitations

- **The data doesn't say when the betting lines were recorded.** If they are from
  close to kickoff, the market may have known news the model didn't.
- **The schedule sometimes names the wrong starter before 2023 too.** In 2018–2022,
  13 of 2,735 listed starters weren't the first quarterback to drop back. In Detroit
  at Green Bay in 2018, the model was given the backup who came in after Aaron
  Rodgers left, which nobody knew before kickoff.
- **The schedule data often names the wrong starting quarterback from 2024 on.**
  Live ratings use the first quarterback to drop back in each finished game from
  2023 on. Earlier seasons keep the schedule's quarterbacks, because the frozen
  weights were learned from those.
- **QB ratings also reflect teammates and coaching.** They are based on expected
  points added (EPA) when the quarterback drops back to pass. That also depends
  on his receivers, blockers and play-calling, so a rating isn't a pure measure
  of his own skill.
- **Past games use the quarterback who actually started.** That is only certain
  near kickoff, so predictions made earlier in the week may be less accurate
  than the historical results suggest.
