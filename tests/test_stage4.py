"""Tests for the stage 4 comparison. They use made-up games."""

import numpy as np
import pandas as pd
import pytest

from scripts.tune_stage4 import (
    QB_INPUT,
    REGULARS_ONLY,
    UPDATE_WEIGHTS,
    WINDOWS,
    build_inputs,
    expected_sign,
    judge,
    predict_seasons,
    prepare_seasons,
    shuffle_within_seasons,
)
from src.matchups import MATCHUPS
from src.model import fit_ridge_adjustment
from src.players import DETAILS


def make_games():
    random = np.random.default_rng(0)
    seasons = np.repeat(range(2016, 2023), 100)
    return pd.DataFrame(
        {
            "season": seasons,
            "home_win_prob": random.uniform(0.3, 0.7, len(seasons)),
            QB_INPUT: random.normal(0, 0.05, len(seasons)),
            "home_score": random.choice([10, 24], len(seasons)),
            "away_score": 17,
            "neutral_site": False,
        }
    )


def make_inputs(games):
    random = np.random.default_rng(1)
    return pd.DataFrame({"x": random.normal(size=len(games))}, index=games.index)


def test_there_are_20_candidates():
    part_a = len(WINDOWS) * len(REGULARS_ONLY) * len(DETAILS)
    part_b = len(UPDATE_WEIGHTS) * (len(MATCHUPS) + 1)
    assert (part_a, part_b) == (12, 8)


def test_test_seasons_are_rejected():
    with pytest.raises(ValueError):
        build_inputs(pd.DataFrame({"season": [2022, 2023]}))


def test_later_seasons_do_not_affect_a_prediction():
    """Covers the weights, the scaling and the base model."""
    games, changed = make_games(), make_games()
    inputs, changed_inputs = make_inputs(games), make_inputs(games)
    later = games["season"] >= 2019
    changed.loc[later, "home_score"] = 34 - changed.loc[later, "home_score"]
    changed_inputs[later] *= 10

    before = predict_seasons(prepare_seasons(games), inputs)
    after = predict_seasons(prepare_seasons(changed), changed_inputs)
    assert list(before[0]) == list(after[0])  # 2018
    assert not np.allclose(before[2], after[2])  # 2020


def test_a_zero_input_leaves_the_base_unchanged():
    games = make_games()
    prepared = prepare_seasons(games)
    predictions = predict_seasons(prepared, make_inputs(games) * 0)
    for data, prob in zip(prepared, predictions):
        assert list(prob) == pytest.approx(list(data["scored_base"]))


def test_ridge_finds_real_weights_and_the_penalty_shrinks_them():
    random = np.random.default_rng(0)
    inputs = random.normal(size=(20_000, 1))
    won = random.random(20_000) < 1 / (1 + np.exp(-0.5 * inputs[:, 0]))
    base = np.zeros(20_000)
    free = fit_ridge_adjustment(base, inputs, won, penalty=0)[0]
    shrunk = fit_ridge_adjustment(base, inputs, won, penalty=20_000)[0]
    assert free == pytest.approx(0.5, abs=0.05)
    assert 0 < shrunk < free / 2


def test_rule():
    base = [np.array([0.60])] * 5
    three_wins = [np.array([loss]) for loss in [0.58, 0.58, 0.58, 0.61, 0.61]]
    two_wins = [np.array([loss]) for loss in [0.50, 0.50, 0.61, 0.61, 0.61]]
    worse_average = [np.array([loss]) for loss in [0.59, 0.59, 0.59, 0.70, 0.70]]
    assert judge(three_wins, base)[1:] == (3, True)
    assert judge(two_wins, base)[1:] == (2, False)
    assert judge(worse_average, base)[1:] == (3, False)


def test_shuffling_stays_within_seasons():
    seasons = np.array([2016, 2016, 2016, 2017, 2017, 2017])
    inputs = pd.DataFrame({"x": [1, 2, 3, 10, 20, 30], "y": [1, 2, 3, 10, 20, 30]})
    shuffled = shuffle_within_seasons(inputs, seasons, np.random.default_rng(1))
    assert sorted(shuffled["x"][:3]) == [1, 2, 3]
    assert sorted(shuffled["x"][3:]) == [10, 20, 30]
    # A game's inputs move together.
    assert list(shuffled["x"]) == list(shuffled["y"])


def test_expected_directions():
    assert expected_sign("missing_total_total (everyone, last 8)") == -1
    assert expected_sign("matchup_pressure (weight 0.06)") == -1
    assert expected_sign("matchup_run_success (weight 0.06)") == 1
