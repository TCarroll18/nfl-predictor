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

## Limitations

- **QB ratings also reflect teammates and coaching.** They are based on expected
  points added (EPA) when the quarterback drops back to pass. That also depends
  on his receivers, blockers and play-calling, so a rating isn't a pure measure
  of his own skill.
- **Past games use the quarterback who actually started.** That is only certain
  near kickoff, so predictions made earlier in the week may be less accurate
  than the historical results suggest.
