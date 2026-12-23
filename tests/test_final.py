"""Tests for the final report. They use made-up games, not the real test seasons."""

import pandas as pd
import pytest

from scripts.run_final_test import build_results, compare, predict_test_seasons
from src.elo import EloSettings

# Example values for testing only, not the tuned settings.
SETTINGS = EloSettings(k=20, home_advantage=30, use_margin=True, season_reset=0.25)


def make_games():
    """Two games before 2023, then a home win, a tie and a neutral-site game."""
    return pd.DataFrame(
        {
            "season": [2022, 2022, 2023, 2023, 2023],
            "kickoff": pd.to_datetime(
                ["2022-09-11", "2022-09-18", "2023-09-10",
                 "2023-09-17", "2023-09-24"]
            ),
            "home_team": ["A", "B", "A", "B", "A"],
            "away_team": ["B", "A", "B", "A", "B"],
            "home_score": [24, 10, 30, 20, 17],
            "away_score": [17, 13, 14, 20, 27],
            "neutral_site": [False, False, False, False, True],
            "home_moneyline": [-150, 130, -200, 120, -110],
            "away_moneyline": [130, -150, 170, -140, -110],
        }
    )


def test_results_record_the_last_game_date_and_number_of_games():
    test = predict_test_seasons(make_games(), SETTINGS)
    results = build_results(test, SETTINGS)
    assert results["last_game_date"] == "2023-09-24"
    assert results["games_predicted"] == 3
    assert results["games_scored"] == 1  # not the tie or the neutral-site game


def test_home_baseline_ignores_test_season_results():
    # One home win and one away win before 2023, so the rate is 50%.
    test = predict_test_seasons(make_games(), SETTINGS)
    assert list(test["home_baseline_prob"]) == [0.5, 0.5, 0.5]


def test_missing_moneylines_are_rejected():
    games = make_games()
    games.loc[2, "home_moneyline"] = None
    test = predict_test_seasons(games, SETTINGS)
    with pytest.raises(ValueError):
        compare(test)
