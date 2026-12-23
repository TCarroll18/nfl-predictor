# NFL Game Predictor

A portfolio project that predicts the winner of NFL games. I'm building it to
learn and to show employers, so I need to be able to explain every part of it.

## How to work with me
- Explain your plan before writing code, and keep each change small.
- When there's a real choice (features, models, metrics), give me the options
  and let me decide.
- After each change, explain what it does and why in plain language.
- Prefer simple, readable code over clever code.
- Don't commit or push unless I ask.

## Setup
- macOS, Python virtual environment in `.venv`
- Activate: `source .venv/bin/activate`
- Install: `python -m pip install -r requirements.txt`
- Data comes from `nflreadpy`. It returns Polars tables, so convert them with
  `.to_pandas()`. Don't use `nfl_data_py`, which is deprecated.

## Modeling rules
- No data leakage: features for a game may only use information available
  before kickoff. Rolling stats must exclude the game being predicted.
- Split by time, never randomly: train on older seasons, test on newer ones.
- Always compare against the baseline of picking the home team every time.
- Report accuracy and log loss, including when the results are disappointing.
- Betting lines are only a benchmark, never a model input.
- All choices between features, models and settings, in every stage, use seasons
  before 2023. Results from 2023–2026 are reported, never used to choose.

## Roadmap
1. Elo ratings: home win probability for every game
2. EPA team efficiency
3. QB, rest and weather features
4. Logistic regression vs. XGBoost, tested season by season
5. Comparison with betting lines
6. Streamlit dashboard, with predictions logged before kickoff
