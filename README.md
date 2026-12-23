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

`python -m scripts.save_ratings` updates the Ratings page. Run it once a week, after
Monday's game.

## Live predictions

```
python -m scripts.predict_live --dry-run    # show everything, save nothing
python -m scripts.predict_live              # confirm the QBs, then save and push
```

This downloads fresh data and predicts every game this week that hasn't kicked
off. It lists each assumed starting quarterback, with doubtful cases first, and
saves nothing until they are confirmed. It stops if the data is stale or missing.

Run it after the final injury reports are in. The data usually updates around
noon Eastern each day.

Once the predictions are on GitHub, it saves the reasons and missing players
behind them in `predictions/live_details.json`, for the dashboard. If that fails, it
prints a warning and the predictions stand. To try again, run
`python -m scripts.save_live_details`.

Last, it logs a predicted margin, total and score for each game in
`predictions/score_log.csv`. This is a separate, add-only file, and it works the same
way: a failure only prints a warning. To try again before kickoff, run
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

```
python -m scripts.compare_stage8          # 2018-2022: check the rule and freeze
python -m scripts.run_stage8_test final   # 2023-2026, which runs once
python -m scripts.check_live_scores       # check the live totals match the test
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
