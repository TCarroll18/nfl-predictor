"""Choose the EPA settings using 2018-2022, and decide if EPA earns its place.

Run from the project folder: python -m scripts.tune_epa
"""

import json
from itertools import product
from pathlib import Path

import pandas as pd

from scripts.tune_elo import FIRST_TUNING_SEASON, LAST_TUNING_SEASON
from src.data import load_games
from src.elo import EloSettings, run_elo
from src.epa import EpaSettings, load_plays, run_epa_ratings, summarize_epa
from src.evaluate import games_to_score, score
from src.model import EPA_FEATURES, add_features, predict_season_by_season

TUNING_SEASONS = list(range(FIRST_TUNING_SEASON, LAST_TUNING_SEASON + 1))

OPTIONS = {
    "drop_lopsided": [False, True],
    "update_weight": [0.05, 0.10, 0.15, 0.20],
    "season_reset": [0, 0.20, 0.33, 0.50],
    "adjust_for_opponent": [False, True],
}

# EPA stays only if it lowers the average log loss AND wins this many seasons.
SEASONS_NEEDED = 4

OUTPUTS = Path("outputs")


def score_features(games, features):
    """Score a set of inputs on the tuning seasons, overall and by season."""
    probabilities = predict_season_by_season(games, features, TUNING_SEASONS)
    scored = games_to_score(games[games["season"].isin(TUNING_SEASONS)])
    overall = score(probabilities[scored.index], scored)
    by_season = {
        season: score(probabilities[group.index], group)["log_loss"]
        for season, group in scored.groupby("season")
    }
    return overall, by_season


def tune(games, plays):
    """Try every combination and return them, best Elo + EPA log loss first.

    `games` must already have the Elo ratings.
    """
    latest = max(games["season"].max(), plays["season"].max())
    if latest > LAST_TUNING_SEASON:
        raise ValueError(f"Tuning may not use seasons after {LAST_TUNING_SEASON}.")

    summaries = {drop: summarize_epa(plays, drop) for drop in OPTIONS["drop_lopsided"]}

    rows = []
    for drop, weight, reset, adjust in product(*OPTIONS.values()):
        settings = EpaSettings(weight, reset, adjust)
        featured = add_features(run_epa_ratings(games, summaries[drop], settings))
        for measure, epa_features in EPA_FEATURES.items():
            epa_only, _ = score_features(featured, ["at_home"] + epa_features)
            both, by_season = score_features(
                featured, ["at_home", "elo_gap"] + epa_features
            )
            rows.append(
                {
                    "measure": measure,
                    "drop_lopsided": drop,
                    "update_weight": weight,
                    "season_reset": reset,
                    "adjust_for_opponent": adjust,
                    "log_loss": both["log_loss"],
                    "accuracy": both["accuracy"],
                    "epa_only_log_loss": epa_only["log_loss"],
                    "epa_only_accuracy": epa_only["accuracy"],
                    **{str(season): loss for season, loss in by_season.items()},
                }
            )
    return pd.DataFrame(rows).sort_values("log_loss").reset_index(drop=True)


def epa_earns_its_place(elo_loss, both_loss, elo_by_season, both_by_season):
    """Apply the rule we set before seeing any results."""
    seasons_won = sum(both_by_season[s] < elo_by_season[s] for s in elo_by_season)
    return both_loss < elo_loss and seasons_won >= SEASONS_NEEDED


def main():
    seasons = list(range(2015, LAST_TUNING_SEASON + 1))
    elo_settings = json.loads((OUTPUTS / "elo_settings.json").read_text())
    games = run_elo(load_games(seasons), EloSettings(**elo_settings))
    results = tune(games, load_plays(seasons))

    setting_names = ["measure"] + list(OPTIONS)
    print(f"Best 10 of {len(results)} combinations, 2018-2022 (Elo + EPA):")
    print(results.head(10)[setting_names + ["log_loss", "accuracy"]].round(4).to_string(index=False))

    print("\nBest log loss for each value of each setting:")
    for name in setting_names:
        print(f"  {name}: {results.groupby(name)['log_loss'].min().round(4).to_dict()}")

    best = results.iloc[0]
    for name in ["update_weight", "season_reset"]:
        if best[name] in (OPTIONS[name][0], OPTIONS[name][-1]):
            print(f"NOTE: the best {name} is at the edge of its range.")

    # Elo alone, through the same kind of model and on the same games.
    elo_games = games.assign(
        at_home=(~games["neutral_site"]).astype(int),
        elo_gap=games["home_rating"] - games["away_rating"],
    )
    elo, elo_by_season = score_features(elo_games, ["at_home", "elo_gap"])
    both_by_season = {season: best[str(season)] for season in TUNING_SEASONS}

    print("\nSame games, with the best settings above:")
    comparison = pd.DataFrame(
        {
            "Elo only": elo,
            "EPA only": {
                "log_loss": best["epa_only_log_loss"],
                "accuracy": best["epa_only_accuracy"],
            },
            "Elo + EPA": {"log_loss": best["log_loss"], "accuracy": best["accuracy"]},
        }
    ).T
    print(comparison.round(4).to_string())

    print("\nLog loss by season:")
    print(pd.DataFrame({"Elo only": elo_by_season, "Elo + EPA": both_by_season}).round(4).to_string())

    keep = epa_earns_its_place(
        elo["log_loss"], best["log_loss"], elo_by_season, both_by_season
    )
    print(f"\nDoes EPA earn its place? {'YES' if keep else 'NO'}")

    # .tolist() turns NumPy values into plain Python ones that JSON can save.
    chosen = {name: results[name].tolist()[0] for name in setting_names}
    chosen["earned_its_place"] = bool(keep)
    results.to_csv(OUTPUTS / "epa_tuning.csv", index=False)
    (OUTPUTS / "epa_settings.json").write_text(json.dumps(chosen, indent=2) + "\n")
    print("Saved outputs/epa_tuning.csv and outputs/epa_settings.json")


if __name__ == "__main__":
    main()
