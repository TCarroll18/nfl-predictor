"""Tests for the player-based game total. They use made-up numbers."""

import json
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

from src.prop_totals import YARDS, add_teams, fit_points, predict_points


def make_yards(games=300, seed=0):
    random = np.random.default_rng(seed)
    keys = pd.MultiIndex.from_product([[f"g{n}" for n in range(games)], ["A", "B"]], names=["game_id", "team"])
    return pd.DataFrame(random.normal([240, 90, 200], [30, 20, 25], (games * 2, 3)), keys, YARDS)


def test_more_yards_mean_more_points():
    yards = make_yards()
    model = fit_points(yards, (yards["passing_yards"] - 240) / 10)
    low, high = predict_points(yards.iloc[:2].assign(passing_yards=[200, 280]), model)
    assert high - low > 5


def test_two_teams_are_added_to_recent_scoring():
    keys = pd.MultiIndex.from_tuples(
        [("g", "A"), ("g", "B"), ("half", "A")], names=["game_id", "team"]
    )
    points = pd.Series([3.0, -1.0, 9.0], keys)
    # A game with only one team's projection gets no total.
    assert add_teams(points, {"g": 45.0, "half": 45.0}) == {"g": 47.0}


def test_a_qb_who_has_never_played_counts_as_usual():
    yards = make_yards()
    model = fit_points(yards, yards["passing_yards"] / 10)
    blank = yards.iloc[:1].assign(passing_yards=np.nan)
    usual = yards.iloc[:1].assign(passing_yards=yards["passing_yards"].mean())
    assert predict_points(blank, model).iloc[0] == pytest.approx(predict_points(usual, model).iloc[0])


def test_the_frozen_version_never_uses_our_spread_or_total():
    models = json.loads(Path("outputs/stage10_models.json").read_text())
    for model in models["without_lines"].values():
        assert model["use_lines"] is False
        assert "our_margin" not in str(model) and "our_total" not in str(model)
