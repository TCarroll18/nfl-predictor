"""Tests for the logistic regression and the EPA tuning rules."""

import numpy as np
import pandas as pd
import pytest

from scripts.tune_epa import epa_earns_its_place, tune
from src.model import add_features, fit_model, predict_home_win, predict_season_by_season

FEATURES = ["at_home", "elo_gap"]


def make_games():
    """Forty made-up games a season, where the better team usually wins."""
    random = np.random.default_rng(0)
    seasons = np.repeat([2015, 2016, 2017, 2018, 2019], 40)
    gap = random.normal(0, 100, len(seasons))
    margin = gap / 10 + random.normal(3, 12, len(seasons))
    return pd.DataFrame(
        {
            "season": seasons,
            "at_home": 1,
            "elo_gap": gap,
            "home_score": np.where(margin > 0, 24, 10),
            "away_score": 17,
        }
    )


def flip_results(games, season):
    """Swap the winner of every game in one season."""
    flipped = games.copy()
    rows = flipped["season"] == season
    flipped.loc[rows, "home_score"] = 34 - flipped.loc[rows, "home_score"]
    return flipped


def test_a_season_is_never_used_to_predict_itself():
    games = make_games()
    before = predict_season_by_season(games, FEATURES, [2018, 2019])
    after = predict_season_by_season(flip_results(games, 2018), FEATURES, [2018, 2019])

    is_2018 = games.loc[before.index, "season"] == 2018
    pd.testing.assert_series_equal(before[is_2018], after[is_2018])
    # 2018 is allowed to teach the model that predicts 2019.
    assert not np.allclose(before[~is_2018], after[~is_2018])


def test_equal_teams_at_a_neutral_site_get_50_percent():
    model = fit_model(make_games(), FEATURES)
    game = pd.DataFrame({"at_home": [0], "elo_gap": [0.0]})
    assert predict_home_win(model, game, FEATURES)[0] == pytest.approx(0.5)


def test_gaps_are_home_minus_away():
    game = {"neutral_site": [True], "home_rating": [1550], "away_rating": [1500]}
    for kind in ["epa", "pass_epa", "rush_epa"]:
        game[f"home_off_{kind}_rating"] = [0.10]
        game[f"away_off_{kind}_rating"] = [0.04]
        game[f"home_def_{kind}_rating"] = [-0.05]
        game[f"away_def_{kind}_rating"] = [0.02]
    result = add_features(pd.DataFrame(game)).iloc[0]
    assert result["at_home"] == 0
    assert result["elo_gap"] == 50
    assert result["off_epa_gap"] == pytest.approx(0.06)
    assert result["def_epa_gap"] == pytest.approx(-0.07)
    # The home team is better on both sides, so the gaps add up.
    assert result["net_epa_gap"] == pytest.approx(0.13)


def test_tuning_rejects_test_seasons():
    old, new = pd.DataFrame({"season": [2022]}), pd.DataFrame({"season": [2023]})
    with pytest.raises(ValueError):
        tune(new, old)
    with pytest.raises(ValueError):
        tune(old, new)


def test_epa_needs_a_better_average_and_four_seasons():
    elo = {season: 0.64 for season in range(2018, 2023)}
    four_wins = {**elo, 2018: 0.63, 2019: 0.63, 2020: 0.63, 2021: 0.63}
    three_wins = {**four_wins, 2021: 0.65}
    assert epa_earns_its_place(0.64, 0.63, elo, four_wins)
    assert not epa_earns_its_place(0.64, 0.63, elo, three_wins)
    assert not epa_earns_its_place(0.64, 0.65, elo, four_wins)
