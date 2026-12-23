"""Tests for the stage 2 report. They use made-up games, not the real test seasons."""

import numpy as np
import pandas as pd
import pytest

from scripts.run_stage2_test import METHODS, build_results, predict_all
from src.elo import EloSettings
from src.evaluate import bootstrap_range

# Example values for testing only, not the tuned settings.
ELO = EloSettings(k=20, home_advantage=30, use_margin=True, season_reset=0.25)
EPA = {
    "measure": "off_def",
    "drop_lopsided": False,
    "update_weight": 0.1,
    "season_reset": 0.25,
    "adjust_for_opponent": False,
}


def make_games():
    """Thirty made-up games a season between four teams, 2015 to 2023."""
    random = np.random.default_rng(0)
    rows = []
    for season in range(2015, 2024):
        for number in range(30):
            home, away = random.choice(["A", "B", "C", "D"], size=2, replace=False)
            rows.append(
                {
                    "game_id": f"{season}_{number}",
                    "season": season,
                    "kickoff": pd.Timestamp(season, 9, 1) + pd.Timedelta(days=number),
                    "home_team": home,
                    "away_team": away,
                    "home_score": random.integers(0, 20) * 2,
                    "away_score": random.integers(0, 20) * 2 + 1,  # so no ties
                    "neutral_site": False,
                    "home_moneyline": -150,
                    "away_moneyline": 130,
                }
            )
    return pd.DataFrame(rows)


def make_plays(games):
    """One pass and one run for each team in every game."""
    random = np.random.default_rng(1)
    rows = []
    for game in games.itertuples():
        teams = [(game.home_team, game.away_team), (game.away_team, game.home_team)]
        for team, opponent in teams:
            for is_pass in [1, 0]:
                rows.append(
                    {
                        "game_id": game.game_id,
                        "season": game.season,
                        "posteam": team,
                        "defteam": opponent,
                        "pass": is_pass,
                        "rush": 1 - is_pass,
                        "two_point_attempt": 0,
                        "epa": random.normal(),
                        "wp": 0.5,
                    }
                )
    return pd.DataFrame(rows)


def test_the_last_game_affects_no_prediction():
    """This would fail if the models trained on the test season."""
    games = make_games()
    plays = make_plays(games)
    changed_games, changed_plays = games.copy(), plays.copy()
    last = games.index[-1]
    changed_games.loc[last, ["home_score", "away_score"]] = [0, 99]
    changed_plays.loc[plays["game_id"] == games["game_id"][last], "epa"] += 5

    columns = list(METHODS.values())
    before = predict_all(games, plays, ELO, EPA)[columns]
    after = predict_all(changed_games, changed_plays, ELO, EPA)[columns]
    pd.testing.assert_frame_equal(before, after)


def test_every_method_is_scored_on_the_same_games():
    games = make_games()
    results = build_results(predict_all(games, make_plays(games), ELO, EPA), ELO, EPA)
    assert list(results["overall"]) == list(METHODS)
    assert results["games_scored"] == 30
    assert results["last_game_date"] == "2023-09-30"


def test_bootstrap_range():
    # If every game has the same difference, there is no uncertainty.
    assert bootstrap_range([0.2] * 50, repeats=100) == pytest.approx((0.2, 0.2))
    # Otherwise the range surrounds the average.
    low, high = bootstrap_range([-1, 1] * 50, repeats=1000)
    assert low < 0 < high
