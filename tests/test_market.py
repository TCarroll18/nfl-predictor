"""Tests for stage 6. They use made-up games, not the real results."""

import json

import numpy as np
import pandas as pd
import pytest

from scripts import compare_market
from scripts.compare_stage5 import LOGISTIC
from scripts.save_stage6_predictions import check_matches_stage5
from src.evaluate import score
from src.market import (
    MARKET,
    MODEL,
    biggest_disagreements,
    blend,
    compare_by_gap,
    compare_overall,
    fit_blend,
    previous_starters,
)


def make_games(model, market, home_won):
    count = len(model)
    return pd.DataFrame(
        {
            "game_id": [f"g{i}" for i in range(count)],
            "season": 2020,
            "home_score": np.where(home_won, 20, 10),
            "away_score": 15,
            "neutral_site": False,
            MODEL: np.array(model, dtype=float),
            MARKET: np.array(market, dtype=float),
        }
    )


def test_gap_groups_hold_every_game_once():
    games = make_games([0.52, 0.57, 0.65, 0.30], [0.50] * 4, [True] * 4)
    table = compare_by_gap(games)
    assert [(row["group"], row["games"]) for row in table] == [
        ("0-5", 1), ("5-10", 1), ("10+", 2),
    ]  # fmt: skip


def test_the_closer_one_gave_the_winner_a_better_chance():
    # The model was lower on both. The home team won one and lost one.
    row = compare_by_gap(make_games([0.4, 0.4], [0.6, 0.6], [True, False]))[0]
    assert row["model_closer"] == 0.5
    assert row["gain"] == pytest.approx(0)
    row = compare_by_gap(make_games([0.4], [0.6], [False]))[0]
    assert row["model_closer"] == 1
    assert row["gain"] == pytest.approx(np.log(0.6 / 0.4))


def test_the_same_predictions_give_no_gain():
    report = compare_overall(make_games([0.7, 0.4], [0.7, 0.4], [True, True]))
    assert report["model"] == report["market"]
    assert report["model_gain"] == {"gain": 0, "low": 0, "high": 0}


def test_blend_is_a_weighted_average():
    games = make_games([0.8], [0.6], [True])
    assert blend(games, 0)[0] == pytest.approx(0.6)
    assert blend(games, 0.25)[0] == pytest.approx(0.65)
    assert blend(games, 1)[0] == pytest.approx(0.8)


def test_fit_blend_finds_the_better_source():
    home_won = [True, True, True, False]
    good, bad = [0.75] * 4, [0.25] * 4
    assert fit_blend(make_games(good, bad, home_won)) == 1
    assert fit_blend(make_games(bad, good, home_won)) == 0
    # Chances of 0.9 and 0.5 straddle the true rate of 0.75, so mix them.
    mixed = fit_blend(make_games([0.9] * 4, [0.5] * 4, home_won))
    assert mixed == pytest.approx(0.62, abs=0.011)


def test_biggest_disagreements_come_first():
    games = make_games([0.6, 0.9, 0.2], [0.5, 0.5, 0.5], [True] * 3)
    assert list(biggest_disagreements(games, 2)["game_id"]) == ["g1", "g2"]


def test_previous_starter_is_from_the_teams_last_game():
    games = pd.DataFrame(
        {
            "game_id": ["1", "2"],
            "kickoff": pd.to_datetime(["2020-09-10", "2020-09-20"]),
            "home_team": ["A", "B"],
            "away_team": ["B", "C"],
            "home_qb_name": ["Ann", "New"],
            "away_qb_name": ["Old", "Cy"],
        }
    )
    second = previous_starters(games).iloc[1]
    assert second["home_previous_qb"] == "Old"
    assert pd.isna(second["away_previous_qb"])


def test_rebuilt_predictions_must_match_stage5():
    games = make_games([0.7, 0.4], [0.6, 0.5], [True, True])
    values = score(games[MODEL], games)
    saved = {
        "games_scored": 2,
        "models": {LOGISTIC: {k: {"all": v, "2020": v} for k, v in values.items()}},
    }
    check_matches_stage5(games, saved)
    saved["models"][LOGISTIC]["log_loss"]["2020"] += 0.001
    with pytest.raises(ValueError, match="2020 log_loss"):
        check_matches_stage5(games, saved)


def test_fit_never_opens_the_later_seasons(tmp_path, monkeypatch):
    monkeypatch.setattr(compare_market, "LATER", tmp_path / "missing.csv")
    monkeypatch.setattr(compare_market, "BLEND", tmp_path / "blend.json")
    compare_market.fit()
    assert json.loads((tmp_path / "blend.json").read_text())["fitted_on"] == "2018-2022"


def test_the_final_report_only_runs_once(tmp_path, monkeypatch):
    results = tmp_path / "results.json"
    results.write_text("{}")
    monkeypatch.setattr(compare_market, "RESULTS", results)
    with pytest.raises(SystemExit, match="already been run"):
        compare_market.final()
    assert results.read_text() == "{}"
