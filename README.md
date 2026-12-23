# NFL Game Predictor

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

## Limitations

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
