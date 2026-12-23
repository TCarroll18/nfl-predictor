"""Report how the frozen stage 2 models do on the 2023-2026 test seasons.

These results are reported, never used to choose settings.
Run from the project folder: python -m scripts.run_stage2_test
"""

import json
from pathlib import Path

import pandas as pd

from scripts.run_final_test import FIRST_TEST_SEASON, predict_test_seasons
from src.data import load_games
from src.elo import EloSettings, run_elo
from src.epa import EpaSettings, load_plays, run_epa_ratings, summarize_epa
from src.evaluate import (
    bootstrap_range,
    games_to_score,
    home_wins,
    log_loss_per_game,
    score,
)
from src.model import (
    EPA_FEATURES,
    FIRST_TRAINING_SEASON,
    add_features,
    fit_model,
    predict_home_win,
)

OUTPUTS = Path("outputs")

# The name to show for each method, and the column holding its predictions.
METHODS = {
    "Home team": "home_baseline_prob",
    "Original Elo": "home_win_prob",
    "Elo, logistic": "elo_logistic_prob",
    "Elo + EPA": "elo_epa_prob",
    "Betting favorite": "betting_prob",
}


def predict_all(games, plays, elo_settings, epa_choices):
    """Return the test games with a prediction from every method."""
    summary = summarize_epa(plays, epa_choices["drop_lopsided"])
    epa_settings = EpaSettings(
        epa_choices["update_weight"],
        epa_choices["season_reset"],
        epa_choices["adjust_for_opponent"],
    )
    rated = run_epa_ratings(run_elo(games, elo_settings), summary, epa_settings)
    featured = add_features(rated)

    # Train once on the seasons before the test, then never retrain.
    is_training = featured["season"].between(
        FIRST_TRAINING_SEASON, FIRST_TEST_SEASON - 1
    )
    training = featured[is_training]
    test_features = featured[featured["season"] >= FIRST_TEST_SEASON]

    elo_inputs = ["at_home", "elo_gap"]
    both_inputs = elo_inputs + EPA_FEATURES[epa_choices["measure"]]

    # Original Elo and both baselines come from the stage 1 code.
    test = predict_test_seasons(games, elo_settings)
    return test.assign(
        elo_logistic_prob=predict_home_win(
            fit_model(training, elo_inputs), test_features, elo_inputs
        ),
        elo_epa_prob=predict_home_win(
            fit_model(training, both_inputs), test_features, both_inputs
        ),
    )


def compare(scored):
    """Score every method on the same games."""
    if scored[list(METHODS.values())].isna().any().any():
        raise ValueError("Some games are missing a prediction.")
    return {name: score(scored[column], scored) for name, column in METHODS.items()}


def compare_with_original_elo(scored):
    """Return the log loss gap, Elo + EPA minus original Elo, and its range.

    Below zero means Elo + EPA did better.
    """
    home_won = home_wins(scored)
    differences = log_loss_per_game(
        scored["elo_epa_prob"], home_won
    ) - log_loss_per_game(scored["home_win_prob"], home_won)
    low, high = bootstrap_range(differences)
    return {"difference": float(differences.mean()), "low": low, "high": high}


def build_results(test, elo_settings, epa_choices):
    """Collect the final results, including which games they cover."""
    scored = games_to_score(test)
    return {
        "last_game_date": str(test["kickoff"].max().date()),
        "games_predicted": len(test),
        "games_scored": len(scored),
        "elo_settings": vars(elo_settings),
        "epa_settings": epa_choices,
        "overall": compare(scored),
        "elo_epa_minus_original_elo_log_loss": compare_with_original_elo(scored),
        "by_season": {
            str(season): {"games_scored": len(group), "methods": compare(group)}
            for season, group in scored.groupby("season")
        },
    }


def main():
    elo_settings = EloSettings(**json.loads((OUTPUTS / "elo_settings.json").read_text()))
    epa_choices = json.loads((OUTPUTS / "epa_settings.json").read_text())

    test = predict_all(load_games(), load_plays(), elo_settings, epa_choices)
    results = build_results(test, elo_settings, epa_choices)

    print(f"Last game: {results['last_game_date']}")
    print(f"Games predicted: {results['games_predicted']}")
    print(f"Games scored: {results['games_scored']} (no ties or neutral sites)")

    print("\nOverall:")
    print(pd.DataFrame(results["overall"]).T.round(4).to_string())

    for season, season_results in results["by_season"].items():
        print(f"\n{season} ({season_results['games_scored']} games):")
        print(pd.DataFrame(season_results["methods"]).T.round(4).to_string())

    gap = results["elo_epa_minus_original_elo_log_loss"]
    print("\nLog loss, Elo + EPA minus original Elo (below zero favors Elo + EPA):")
    print(f"  {gap['difference']:+.4f}, 95% range {gap['low']:+.4f} to {gap['high']:+.4f}")

    test.to_csv(OUTPUTS / "stage2_predictions.csv", index=False)
    (OUTPUTS / "stage2_results.json").write_text(json.dumps(results, indent=2) + "\n")
    print("\nSaved outputs/stage2_predictions.csv and outputs/stage2_results.json")


if __name__ == "__main__":
    main()
