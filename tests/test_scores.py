"""Tests for stage 8. They use made-up games, not real results."""

import numpy as np
import pandas as pd
import pytest

from scripts.compare_stage8 import judge_total, summarize
from src.scores import (
    TOTAL_INPUTS,
    add_total_inputs,
    fit_margin,
    fit_total,
    make_score,
    predict_margin,
    predict_total,
    previous_games_average,
    summarize_scoring,
)


def test_margin_always_favors_the_pick():
    chances = np.array([0.01, 0.499, 0.5, 0.501, 0.99])
    margins = predict_margin(chances, 6.0)
    assert list(np.sign(margins)) == [-1, -1, 0, 1, 1]
    assert (np.diff(margins) > 0).all()


def test_fit_margin_finds_the_right_scale():
    chances = np.array([0.2, 0.4, 0.7, 0.9])
    assert fit_margin(chances, predict_margin(chances, 7.5)) == pytest.approx(7.5)


def test_scores_never_tie_or_contradict_the_pick():
    for home_is_pick in [True, False]:
        for margin in np.arange(0, 30, 0.1):
            for total in np.arange(20, 70, 0.7):
                signed = margin if home_is_pick else -margin
                away, home = make_score(home_is_pick, signed, total)
                assert (home > away) == home_is_pick and home != away
                assert min(home, away) >= 0
                if margin >= 0.5:
                    assert abs(abs(home - away) - margin) <= 0.5 + 1e-9
                if total > 32:
                    assert abs(home + away - total) <= 1 + 1e-9


def make_games(count=60, seed=0):
    random = np.random.default_rng(seed)
    teams = ["A", "B", "C", "D"]
    rows = []
    for i in range(count):
        home, away = random.choice(teams, 2, replace=False)
        rows.append(
            {
                "game_id": f"g{i}", "season": 2015 + i // 20,
                "kickoff": pd.Timestamp("2015-09-01") + pd.Timedelta(days=7 * i),
                "home_team": home, "away_team": away,
                "home_score": int(random.integers(3, 40)),
                "away_score": int(random.integers(3, 40)),
                "stadium_id": random.choice(["DET00", "DAL00", "GNB00"]),
                "plays": int(random.integers(100, 140)),
            }
            | {f"{p}_{s}_epa_rating": random.normal(0, 0.1)
               for p in ["home", "away"] for s in ["off", "def"]}
        )  # fmt: skip
    return pd.DataFrame(rows)


def build(games):
    """Work out the inputs, as compare_stage8 does."""
    games = games.assign(total=games["home_score"] + games["away_score"])
    games = games.assign(
        recent_total=previous_games_average(games, "total").fillna(40),
        recent_plays=previous_games_average(games, "plays").fillna(120),
    )
    summary = pd.concat(
        games[["game_id", f"{side}_team"]]
        .set_axis(["game_id", "team"], axis=1)
        .assign(off_plays=games["plays"] / 2)
        for side in ["home", "away"]
    )
    return add_total_inputs(games, summarize_scoring(games, summary), 0.1)


def test_inputs_never_use_the_game_itself_or_later_games():
    games = make_games()
    changed = games.copy()
    changed.loc[40:, ["home_score", "away_score", "plays"]] = 200
    before, after = build(games), build(changed)
    names = TOTAL_INPUTS + ["recent_total"]
    pd.testing.assert_frame_equal(before.loc[:40, names], after.loc[:40, names])
    assert (before.loc[45:, "scoring"] != after.loc[45:, "scoring"]).any()


def test_recent_average_skips_games_on_the_same_day():
    games = pd.DataFrame(
        {
            "kickoff": pd.to_datetime(["2020-09-10 20:00", "2020-09-13 13:00",
                                       "2020-09-13 20:00", "2020-09-14 20:00"]),
            "total": [10, 20, 60, 0],
        }
    )  # fmt: skip
    averages = previous_games_average(games, "total", count=2)
    assert np.isnan(averages[0])
    assert list(averages[1:]) == [10, 10, 40]


def test_stadium_types():
    games = make_games().assign(stadium_id=["DET00", "DAL00", "GNB00"] * 20)
    table = build(games)
    assert list(table["fixed_dome"][:3]) == [1, 0, 0]
    assert list(table["retractable_roof"][:3]) == [0, 1, 0]


def test_more_penalty_means_smaller_weights():
    table = build(make_games())
    sizes = [
        sum(abs(v["weight"]) for v in fit_total(table, penalty)["inputs"].values())
        for penalty in [0, 100, 1e9]
    ]
    assert sizes[0] > sizes[1] > sizes[2]
    # With nearly no weights left, only league scoring and a constant remain.
    model = fit_total(table, 1e9)
    expected = table["recent_total"] + model["constant"]
    assert np.allclose(predict_total(table, model), expected, atol=1e-3)


def test_no_betting_line_is_an_input():
    for name in TOTAL_INPUTS:
        for word in ["line", "spread", "market", "odds", "vegas"]:
            assert word not in name


def make_predictions(model_miss):
    count = 500
    actual = np.random.default_rng(1).normal(45, 10, count)
    return pd.DataFrame(
        {
            "season": np.repeat(range(2018, 2023), count // 5), "total": actual,
            "total_model": actual + model_miss, "total_all_earlier": actual + 5,
            "total_recent_267": actual + 5, "total_market": actual + 1,
        }
    )  # fmt: skip


def test_the_rule():
    assert judge_total(summarize(make_predictions(4), "total"))["passed"]
    assert not judge_total(summarize(make_predictions(6), "total"))["passed"]


def test_the_rule_needs_both_averages():
    predicted = make_predictions(4)
    predicted["total_recent_267"] = predicted["total"] + 3
    verdict = judge_total(summarize(predicted, "total"))
    assert verdict["beats_all_earlier_average"] and not verdict["passed"]


def test_the_rule_needs_four_seasons():
    predicted = make_predictions(1)
    bad = predicted["season"].isin([2018, 2019])
    predicted.loc[bad, "total_model"] = predicted.loc[bad, "total"] + 5.5
    verdict = judge_total(summarize(predicted, "total"))
    assert verdict["range_excludes_zero"] and not verdict["passed"]
