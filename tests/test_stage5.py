"""Tests for the stage 5 comparison. They use made-up games."""

import numpy as np
import pandas as pd
import pytest

from scripts import compare_stage5
from scripts.compare_stage5 import (
    CANDIDATES,
    DEFAULT,
    judge,
    pick_winner,
    predict_all,
    summarize,
)
from src.candidates import (
    BOOST_MODELS,
    SETTINGS,
    choose_setting,
    fit_boost,
    fit_default,
    fit_logistic,
    fit_logistic_weights,
)
from src.evaluate import calibration_table, win_rate_range
from src.inputs import ALL_INPUTS, DIRECTIONS


def make_games(seasons=range(2016, 2023), per_season=100, seed=0):
    random = np.random.default_rng(seed)
    season = np.repeat(list(seasons), per_season)
    games = pd.DataFrame(random.normal(size=(len(season), len(ALL_INPUTS))), columns=ALL_INPUTS)
    prob = 1 / (1 + np.exp(-(games["elo_log_odds"] + 0.5 * games["qb_change"])))
    won = random.random(len(season)) < prob
    return games.assign(
        season=season,
        home_win_prob=1 / (1 + np.exp(-games["elo_log_odds"])),
        home_score=np.where(won, 24, 10),
        away_score=17,
        neutral_site=False,
    )


FEW_SETTINGS = [SETTINGS[0], SETTINGS[-1]]


@pytest.fixture
def quick(monkeypatch):
    """Try only the simplest and most flexible settings, to save time."""
    monkeypatch.setattr("src.candidates.SETTINGS", FEW_SETTINGS)


def test_twelve_settings_from_simple_to_flexible():
    assert len(SETTINGS) == 12
    assert SETTINGS[0] == {"depth": 1, "trees": 100, "lambda": 100}
    assert SETTINGS[-1] == {"depth": 2, "trees": 400, "lambda": 10}
    assert {s["trees"] for s in SETTINGS} == {100, 200, 400}


def test_later_seasons_do_not_affect_a_prediction(quick):
    """Covers the weights, the scaling and the choice of settings."""
    games, changed = make_games(), make_games()
    later = changed["season"] >= 2020
    changed.loc[later, "home_score"] = 34 - changed.loc[later, "home_score"]
    changed.loc[later, ALL_INPUTS] *= 5
    before, chosen_before = predict_all(games)
    after, chosen_after = predict_all(changed)
    early = before["season"] < 2020
    for name in [DEFAULT, *CANDIDATES]:
        assert list(before.loc[early, name]) == list(after.loc[early, name])
        assert not np.allclose(before.loc[~early, name], after.loc[~early, name])
    for name in BOOST_MODELS:
        for season in ["2018", "2019", "2020"]:  # 2020's setting uses 2017-2019
            assert chosen_before[name][season] == chosen_after[name][season]


def test_test_seasons_are_rejected():
    with pytest.raises(ValueError):
        predict_all(make_games(range(2016, 2024), 10))


def test_settings_are_chosen_from_earlier_seasons_and_ties_go_to_the_simpler():
    def losses(best):
        return [np.array([0.5 if i == best else 0.6]) for i in range(len(SETTINGS))]

    checks = {2017: losses(3), 2018: losses(3), 2019: [np.array([0.0 if i == 7 else 9]) for i in range(12)]}
    assert choose_setting(checks, before=2019) == SETTINGS[3]
    assert choose_setting(checks, before=2020) == SETTINGS[7]
    tie = {2017: [np.array([0.6])] * 12}
    assert choose_setting(tie, before=2018) == SETTINGS[0]


@pytest.mark.parametrize("name", BOOST_MODELS)
def test_xgboost_only_pushes_in_the_sensible_direction(name):
    """Even when the training results say the opposite."""
    games = make_games()
    games["home_score"] = 34 - games["home_score"]
    model = BOOST_MODELS[name]
    predict = fit_boost(games, model, SETTINGS[-1])
    for column in model.inputs:
        rows = pd.concat([games.head(20)] * 9, ignore_index=True)
        rows[column] = np.repeat(np.linspace(-3, 3, 9), 20)
        prob = predict(rows).reshape(9, 20)
        if model.from_default:  # judge the correction, not the starting point
            base = fit_default(games)(rows).reshape(9, 20)
            prob = np.log(prob / (1 - prob)) - np.log(base / (1 - base))
        assert (np.diff(prob, axis=0) * DIRECTIONS[column] >= -1e-5).all()


def test_the_correction_starts_from_the_default():
    games = make_games()
    no_trees = SETTINGS[0] | {"trees": 0}
    prob = fit_boost(games, BOOST_MODELS["(d) XGBoost correction"], no_trees)(games)
    assert np.allclose(prob, fit_default(games)(games), atol=1e-6)


def test_xgboost_repeats_exactly():
    games = make_games()
    for model in BOOST_MODELS.values():
        first, second = (fit_boost(games, model, SETTINGS[-1])(games) for _ in range(2))
        assert list(first) == list(second)


def test_logistic_penalizes_only_the_five_unproven_inputs(monkeypatch):
    games = make_games()
    # Make every input equally useful.
    total = games[ALL_INPUTS].sum(axis=1)
    random = np.random.default_rng(1).random(len(games))
    games["home_score"] = np.where(random < 1 / (1 + np.exp(-total)), 24, 10)
    before = fit_logistic_weights(games)[0]
    monkeypatch.setattr("src.candidates.PENALTY", 1_000_000)
    after = fit_logistic_weights(games)[0]
    assert (np.abs(after[2:]) < 0.01).all() and (np.abs(before[2:]) > 0.2).all()
    assert (after[:2] > 0.2).all()


def test_logistic_gives_equal_teams_even_chances():
    games = make_games()
    assert fit_logistic(games)(games.head(1) * 0) == pytest.approx([0.5])


def test_rule():
    seasons = pd.Series(np.repeat(range(2018, 2023), 50))
    default = pd.Series(0.63, index=seasons.index)

    def result(*gains):
        noise = np.tile([0.01, -0.01], 125)
        return judge(default - np.repeat(gains, 50) - noise, default, seasons)

    assert result(0.02, 0.02, 0.02, 0.02, -0.01)["passed"]
    three = result(0.05, 0.05, 0.05, -0.001, -0.001)
    assert three["low"] > 0 and three["seasons_won"] == 3 and not three["passed"]
    unsure = result(0.0005, 0.0005, 0.0005, 0.0005, 0.0005)
    assert unsure["seasons_won"] == 5 and unsure["low"] < 0 and not unsure["passed"]


def test_winner():
    def results(**passed):
        table = {n: {"vs_default": {"passed": False}, "log_loss": {"all": 0.6}} for n in CANDIDATES}
        for index, loss in passed.items():
            name = CANDIDATES[int(index[1:])]
            table[name] = {"vs_default": {"passed": True}, "log_loss": {"all": loss}}
        return table

    assert pick_winner(results()) == DEFAULT
    assert pick_winner(results(c0=0.62, c2=0.61)) == CANDIDATES[2]


def test_the_whole_report_runs(quick, capsys):
    scored, _ = predict_all(make_games())
    results = summarize(scored)
    compare_stage5.show(results)
    assert len(scored) == 500
    assert "Calibration" in capsys.readouterr().out
    assert sum(row["games"] for row in results[DEFAULT]["calibration"]) == 500


def test_calibration_uses_the_favorite():
    # Two 70% favorites, one home and one away. Only the away one wins.
    rows = calibration_table([0.72, 0.28], [False, False])
    assert len(rows) == 1
    assert rows[0]["group"] == "70%-80%" and rows[0]["games"] == 2
    assert rows[0]["predicted"] == pytest.approx(0.72)
    assert rows[0]["actual"] == 0.5


def test_win_rate_range():
    low, high = win_rate_range([True] * 70 + [False] * 30)
    assert (round(low, 3), round(high, 3)) == (0.604, 0.781)


@pytest.mark.parametrize("games", range(1, 60))
def test_a_range_never_shows_minus_zero_or_passes_100(games):
    low, high = win_rate_range([False] * games)
    assert f"{low:.0%}" == "0%" and high < 1
    low, high = win_rate_range([True] * games)
    assert low > 0 and high <= 1
