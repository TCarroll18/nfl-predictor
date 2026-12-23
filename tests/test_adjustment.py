"""Tests for adjusting original Elo. They use made-up games."""

import numpy as np
import pandas as pd
import pytest

from src.model import (
    add_adjustment,
    fit_elo_adjustment,
    predict_adjusted_elo_by_season,
)


def make_games(true_weight, games_per_season=2000):
    """Games where `signal` really shifts the log odds by `true_weight`."""
    random = np.random.default_rng(0)
    seasons = np.repeat([2016, 2017, 2018, 2019], games_per_season)
    elo_prob = random.uniform(0.2, 0.8, len(seasons))
    signal = random.normal(0, 0.1, len(seasons))
    true_prob = add_adjustment(elo_prob, signal[:, None], np.array([true_weight]))
    home_won = random.random(len(seasons)) < true_prob
    return pd.DataFrame(
        {
            "season": seasons,
            "home_win_prob": elo_prob,
            "signal": signal,
            "nothing": 0.0,
            "home_score": np.where(home_won, 24, 10),
            "away_score": 17,
        }
    )


def test_no_adjustment_leaves_elo_exactly_as_it_was():
    games = make_games(true_weight=0)
    predictions = predict_adjusted_elo_by_season(games, ["nothing"], [2018])
    elo = games.loc[predictions.index, "home_win_prob"]
    assert list(predictions) == pytest.approx(list(elo))


def test_there_is_no_intercept():
    """With a zero input, even a strong weight must not move Elo."""
    assert add_adjustment(0.62, np.array([0.0]), np.array([5.0])) == pytest.approx(0.62)


def test_a_useless_input_gets_a_small_weight_and_a_real_one_is_found():
    useless = fit_elo_adjustment(make_games(true_weight=0), ["signal"])[0]
    useful = fit_elo_adjustment(make_games(true_weight=4), ["signal"])[0]
    assert abs(useless) < 0.7
    assert useful == pytest.approx(4, abs=0.7)


def test_a_season_is_never_used_to_predict_itself():
    games = make_games(true_weight=4)
    flipped = games.copy()
    is_2018 = flipped["season"] == 2018
    flipped.loc[is_2018, "home_score"] = 34 - flipped.loc[is_2018, "home_score"]

    before = predict_adjusted_elo_by_season(games, ["signal"], [2018, 2019])
    after = predict_adjusted_elo_by_season(flipped, ["signal"], [2018, 2019])
    in_2018 = games.loc[before.index, "season"] == 2018
    pd.testing.assert_series_equal(before[in_2018], after[in_2018])
    assert not np.allclose(before[~in_2018], after[~in_2018])
