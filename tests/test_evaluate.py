"""Tests for scoring, the baselines and the limit on tuning seasons."""

import numpy as np
import pandas as pd
import pytest

from scripts.tune_elo import tune
from src.evaluate import (
    accuracy,
    betting_baseline,
    games_to_score,
    home_team_baseline,
    log_loss,
    moneyline_to_probability,
)


def make_games():
    """A home win, an away win, a tie and a neutral-site game."""
    return pd.DataFrame(
        {
            "home_score": [24, 10, 20, 30],
            "away_score": [17, 13, 20, 14],
            "neutral_site": [False, False, False, True],
            "home_moneyline": [-150, 130, -110, 200],
            "away_moneyline": [130, -150, -110, -240],
        }
    )


def test_ties_and_neutral_sites_are_not_scored():
    assert list(games_to_score(make_games()).index) == [0, 1]


def test_accuracy_and_log_loss():
    probabilities = np.array([0.8, 0.6])
    home_won = np.array([True, False])
    assert accuracy(probabilities, home_won) == 0.5
    expected = -(np.log(0.8) + np.log(0.4)) / 2
    assert log_loss(probabilities, home_won) == pytest.approx(expected)


def test_moneyline_to_probability():
    odds = pd.Series([-150, 150])
    assert list(moneyline_to_probability(odds)) == pytest.approx([0.6, 0.4])


def test_betting_probabilities_total_100_percent():
    games = make_games()
    swapped = games.rename(
        columns={
            "home_moneyline": "away_moneyline",
            "away_moneyline": "home_moneyline",
        }
    )
    total = betting_baseline(games) + betting_baseline(swapped)
    assert list(total) == pytest.approx([1, 1, 1, 1])
    assert betting_baseline(games)[2] == 0.5  # equal odds


def test_home_baseline_uses_past_games_only():
    # The past games that count are one home win and one away win.
    new_games = make_games().head(1)
    assert list(home_team_baseline(new_games, make_games())) == [0.5]


def test_tuning_rejects_test_seasons():
    with pytest.raises(ValueError):
        tune(pd.DataFrame({"season": [2022, 2023]}))
