"""Report how the frozen Elo settings do on the 2023-2026 test seasons.

These results are reported, never used to choose settings.
Run from the project folder: python -m scripts.run_final_test
"""

import json
from pathlib import Path

import pandas as pd

from src.data import load_games
from src.elo import EloSettings, run_elo
from src.evaluate import betting_baseline, games_to_score, home_team_baseline, score

FIRST_TEST_SEASON = 2023

OUTPUTS = Path("outputs")


def predict_test_seasons(games, settings):
    """Return the test games with a prediction from each method."""
    # Start from the first season so the ratings are settled by 2023. They
    # keep updating after each test game, but the settings never change.
    predictions = run_elo(games, settings)
    test = predictions[predictions["season"] >= FIRST_TEST_SEASON]
    past_games = games[games["season"] < FIRST_TEST_SEASON]
    return test.assign(
        home_baseline_prob=home_team_baseline(test, past_games),
        betting_prob=betting_baseline(test),
    )


def compare(scored):
    """Score all three methods on the same games."""
    if scored["betting_prob"].isna().any():
        raise ValueError("Some games have no moneyline, so the comparison is unfair.")
    return {
        "Home team": score(scored["home_baseline_prob"], scored),
        "Elo": score(scored["home_win_prob"], scored),
        "Betting favorite": score(scored["betting_prob"], scored),
    }


def build_results(test, settings):
    """Collect the final results, including which games they cover."""
    scored = games_to_score(test)
    return {
        "last_game_date": str(test["kickoff"].max().date()),
        "games_predicted": len(test),
        "games_scored": len(scored),
        "settings": vars(settings),
        "overall": compare(scored),
        "by_season": {
            str(season): {"games_scored": len(group), **compare(group)}
            for season, group in scored.groupby("season")
        },
    }


def main():
    saved_settings = json.loads((OUTPUTS / "elo_settings.json").read_text())
    settings = EloSettings(**saved_settings)

    test = predict_test_seasons(load_games(), settings)
    results = build_results(test, settings)

    print(f"Settings: {settings}")
    print(f"Last game: {results['last_game_date']}")
    print(f"Games predicted: {results['games_predicted']}")
    print(f"Games scored: {results['games_scored']} (no ties or neutral sites)")

    print("\nOverall, 2023-2026:")
    print(pd.DataFrame(results["overall"]).T.round(4).to_string())

    for season, season_results in results["by_season"].items():
        count = season_results["games_scored"]
        methods = {name: season_results[name] for name in results["overall"]}
        print(f"\n{season} ({count} games):")
        print(pd.DataFrame(methods).T.round(4).to_string())

    test.to_csv(OUTPUTS / "final_predictions.csv", index=False)
    (OUTPUTS / "final_results.json").write_text(json.dumps(results, indent=2) + "\n")
    print("\nSaved outputs/final_predictions.csv and outputs/final_results.json")


if __name__ == "__main__":
    main()
