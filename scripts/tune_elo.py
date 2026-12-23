"""Choose the Elo settings using 2018-2022 only.

Run from the project folder: python -m scripts.tune_elo
"""

import json
from dataclasses import asdict
from itertools import product
from pathlib import Path

import pandas as pd

from src.data import load_games
from src.elo import EloSettings, run_elo
from src.evaluate import (
    betting_baseline,
    games_to_score,
    home_team_baseline,
    score,
)

FIRST_TUNING_SEASON = 2018  # 2015-2017 only let the ratings settle
LAST_TUNING_SEASON = 2022  # 2023 onwards is the final test

OPTIONS = {
    "k": [10, 15, 20, 25, 30, 40],
    "home_advantage": [0, 15, 30, 45, 60],
    "use_margin": [False, True],
    "season_reset": [0, 0.20, 0.33, 0.50],
}

OUTPUTS = Path("outputs")


def tune(games, options=OPTIONS):
    """Try every combination of settings and return them, best first."""
    if games["season"].max() > LAST_TUNING_SEASON:
        raise ValueError(f"Tuning may not use seasons after {LAST_TUNING_SEASON}.")

    rows = []
    for values in product(*options.values()):
        settings = EloSettings(**dict(zip(options, values)))
        # Run from the first season so the ratings can settle, but only
        # score the tuning seasons.
        predictions = run_elo(games, settings)
        predictions = predictions[predictions["season"] >= FIRST_TUNING_SEASON]
        scored = games_to_score(predictions)
        rows.append({**asdict(settings), **score(scored["home_win_prob"], scored)})

    return pd.DataFrame(rows).sort_values("log_loss").reset_index(drop=True)


def main():
    games = load_games(list(range(2015, LAST_TUNING_SEASON + 1)))
    results = tune(games)

    print(f"Best 10 of {len(results)} combinations, 2018-2022:")
    print(results.head(10).round(4).to_string(index=False))

    print("\nBest log loss for each value of each setting:")
    for name in OPTIONS:
        best_scores = results.groupby(name)["log_loss"].min().round(4)
        print(f"  {name}: {best_scores.to_dict()}")

    # .tolist() turns NumPy values into plain Python ones that JSON can save.
    best = {name: results[name].tolist()[0] for name in OPTIONS}
    for name, values in OPTIONS.items():
        if len(values) > 2 and best[name] in (values[0], values[-1]):
            print(f"NOTE: the best {name} is at the edge of its range.")

    # Compare with the baselines on the same games.
    scored = games_to_score(games[games["season"] >= FIRST_TUNING_SEASON])
    past_games = games[games["season"] < FIRST_TUNING_SEASON]
    comparison = pd.DataFrame(
        {
            "Home team": score(home_team_baseline(scored, past_games), scored),
            "Elo (tuned)": results.loc[0, ["log_loss", "accuracy"]].to_dict(),
            "Betting favorite": score(betting_baseline(scored), scored),
        }
    ).T
    print(f"\nComparison on the same {len(scored)} tuning games:")
    print(comparison.round(4).to_string())

    results.to_csv(OUTPUTS / "elo_tuning.csv", index=False)
    (OUTPUTS / "elo_settings.json").write_text(json.dumps(best, indent=2) + "\n")
    print("\nSaved outputs/elo_tuning.csv and outputs/elo_settings.json")


if __name__ == "__main__":
    main()
