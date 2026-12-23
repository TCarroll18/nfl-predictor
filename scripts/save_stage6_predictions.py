"""Save the chosen model's predictions for every 2018-2022 game.

Stage 5 only saved its scores for these seasons, not each prediction. This runs
the same stage 5 code again and stops unless every score matches. No model is
changed: each season is predicted from earlier seasons, exactly as before.

Run once from the project folder: python -m scripts.save_stage6_predictions
"""

import json

import pandas as pd

from scripts.compare_stage5 import LAST_SEASON, LOGISTIC, OUTPUTS, TEST_YEARS
from src.candidates import fit_logistic
from src.evaluate import betting_baseline, games_to_score, score
from src.inputs import ALL_INPUTS, build_inputs

CHOSEN = "Chosen: logistic, all inputs"  # the column names used in the final test
BETTING = "Betting favorite"
SAVED = OUTPUTS / "stage6_2018_2022_predictions.csv"

COLUMNS = [
    "game_id", "season", "game_type", "week", "kickoff",
    "away_team", "away_score", "home_team", "home_score", "neutral_site",
    "away_qb_id", "home_qb_id", "away_qb_name", "home_qb_name",
    "away_moneyline", "home_moneyline",
    *ALL_INPUTS, CHOSEN, BETTING,
]  # fmt: skip


def predict_seasons(games):
    """Predict each season with the chosen model, from earlier seasons only."""
    seasons = []
    for season in TEST_YEARS:
        model = fit_logistic(games[games["season"] < season])
        test = games[games["season"] == season]
        seasons.append(test.assign(**{CHOSEN: model(test)}))
    predicted = pd.concat(seasons)
    return predicted.assign(**{BETTING: betting_baseline(predicted)})


def check_matches_stage5(predicted, saved):
    """Stop unless every season's scores equal the ones stage 5 saved."""
    predicted = games_to_score(predicted)
    if len(predicted) != saved["games_scored"]:
        raise ValueError(f"Expected {saved['games_scored']} games, not {len(predicted)}.")
    expected = saved["models"][LOGISTIC]
    groups = {"all": predicted} | {
        str(season): group for season, group in predicted.groupby("season")
    }
    for label, group in groups.items():
        for metric, value in score(group[CHOSEN], group).items():
            if not abs(value - expected[metric][label]) < 1e-6:
                raise ValueError(
                    f"{label} {metric} is {value:.6f}, not {expected[metric][label]:.6f}."
                )


def main():
    predicted = predict_seasons(build_inputs(LAST_SEASON))
    check_matches_stage5(
        predicted, json.loads((OUTPUTS / "stage5_results.json").read_text())
    )
    if predicted[COLUMNS].isna().any().any():
        raise ValueError("Some games have a missing value.")
    predicted[COLUMNS].to_csv(SAVED, index=False)
    print(f"All stage 5 scores matched. Saved {len(predicted)} games to {SAVED}")


if __name__ == "__main__":
    main()
