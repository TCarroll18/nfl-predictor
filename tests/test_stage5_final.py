"""Tests for the final test script. They use made-up games and score no real ones."""

import numpy as np
import pandas as pd
import pytest

from scripts import run_stage5_test as final_test
from scripts.run_stage5_test import (
    BETTING,
    CHALLENGER,
    CHOSEN,
    DEFAULT,
    ELO,
    HOME,
    METHODS,
    build_report,
    check_test_games,
    frozen_models,
)
from src.inputs import ALL_INPUTS


def make_test_games(count=8):
    random = np.random.default_rng(0)
    games = pd.DataFrame(random.normal(size=(count, len(ALL_INPUTS))), columns=ALL_INPUTS)
    predictions = {name: random.uniform(0.3, 0.7, count) for name in METHODS}
    return games.assign(
        game_id=[f"g{i}" for i in range(count)],
        season=[2023, 2024] * (count // 2),
        home_score=[24, 10] * (count // 2),
        away_score=17,
        neutral_site=False,
        **predictions,
    )


@pytest.fixture
def games(monkeypatch):
    monkeypatch.setattr(final_test, "GAMES_PLAYED", 8)
    monkeypatch.setattr(final_test, "GAMES_SCORED", 8)
    return make_test_games()


def saved_from(games):
    names = {ELO: "home_win_prob", HOME: "home_baseline_prob", BETTING: "betting_prob"}
    return games[["game_id", *names]].rename(columns=names)


def test_the_same_games_pass_in_any_order(games):
    assert len(check_test_games(games, saved_from(games).iloc[::-1])) == 8


def test_different_games_or_earlier_predictions_stop(games):
    with pytest.raises(ValueError, match="same games"):
        check_test_games(games, saved_from(games).replace("g0", "other"))
    changed = saved_from(games)
    changed.loc[0, "betting_prob"] += 0.01
    with pytest.raises(ValueError, match="Betting"):
        check_test_games(games, changed)


def test_a_missing_input_stops(games):
    saved = saved_from(games)
    games.loc[0, "rest_gap"] = np.nan
    with pytest.raises(ValueError, match="rest_gap"):
        check_test_games(games, saved)


def test_frozen_models_give_even_chances_when_every_input_is_zero():
    zeros = pd.DataFrame(0.0, index=[0], columns=ALL_INPUTS)
    for model in frozen_models().values():
        assert model(zeros) == pytest.approx([0.5])


def test_better_predictions_give_a_gain_above_zero(games):
    games[CHOSEN] = np.where(games["home_score"] > 17, 0.9, 0.1)
    games[ELO] = games[DEFAULT] = 0.5
    report = build_report(games)
    gap = report["main_comparison_chosen_vs_original_elo"]
    assert gap["low"] > 0
    assert gap["gain"] == pytest.approx(np.log(0.9 / 0.5))
    assert set(report["overall"]) == set(METHODS)
    assert set(report["secondary_comparisons"]) == {
        f"chosen_vs_{name}" for name in [DEFAULT, CHALLENGER, BETTING]
    }
    assert report["secondary_comparisons"][f"chosen_vs_{DEFAULT}"] == gap


def test_the_final_test_only_runs_once(tmp_path, monkeypatch):
    results = tmp_path / "results.json"
    results.write_text("{}")
    monkeypatch.setattr(final_test, "RESULTS", results)
    with pytest.raises(SystemExit, match="already been run"):
        final_test.final()
    assert results.read_text() == "{}"
