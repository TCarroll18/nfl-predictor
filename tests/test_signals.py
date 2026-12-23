"""Tests for the stage 9 signals. They use made-up games, never real results."""

import numpy as np
import pandas as pd
import pytest

from scripts import run_stage9
from src import signals
from src.signals import (
    BREAK_EVEN,
    NEW_QB,
    RUN,
    SIGNALS,
    SPECIAL,
    UNDER,
    WIND,
    add_measures,
    adjust_for_several,
    find_cutoffs,
    find_new_starters,
    find_signals,
    grade,
    label,
    run_special,
    summarize,
    summarize_special,
)


def make_games(count=6, season=2015):
    return pd.DataFrame(
        {
            "game_id": [f"g{i}" for i in range(count)],
            "season": season,
            "kickoff": pd.date_range(f"{season}-09-10", periods=count, freq="7D"),
            "home_team": ["A", "B"] * (count // 2),
            "away_team": ["B", "A"] * (count // 2),
            "home_qb_id": "x", "away_qb_id": "y",
            "home_score": 20.0, "away_score": 17.0, "spread_line": 3.0, "total_line": 40.0,
        }
    )  # fmt: skip


def make_plays(games, seed=0):
    random = np.random.default_rng(seed)
    rows = []
    for game in games.itertuples():
        for team, other in [(game.home_team, game.away_team), (game.away_team, game.home_team)]:
            for special in [0, 0, 0, 1, 1]:
                rows.append(
                    {"game_id": game.game_id, "season": game.season, "posteam": team,
                     "defteam": other, "pass": 0, "rush": 1 - special, "two_point_attempt": 0,
                     "sack": 0, "qb_hit": 0, "qb_scramble": 0, "special": special,
                     "success": float(random.random() < 0.5), "epa": random.normal()}
                )  # fmt: skip
        # One pass each, so every measure has a value.
        rows += [dict(rows[-1], posteam=t, **{"pass": 1}, rush=0, special=0) for t in "AB"]
    return pd.DataFrame(rows)


# --- Measures ---


def test_special_teams_epa_is_net_and_ignores_other_plays():
    plays = pd.DataFrame(
        {"game_id": "g", "posteam": ["A", "B", "A", "A"], "defteam": ["B", "A", "B", "B"],
         "special": [1, 1, 0, 1], "epa": [2.0, 0.5, 9.0, None]}
    )  # fmt: skip
    assert summarize_special(plays) == {("g", "A"): 1.5, ("g", "B"): -1.5}


def test_special_teams_rating_by_hand():
    games = pd.concat([make_games(2, 2015), make_games(2, 2016)], ignore_index=True)
    games["game_id"] = ["a", "b", "c", "d"]
    net = {("a", "A"): 10.0, ("a", "B"): -10.0, ("b", "A"): 0.0, ("b", "B"): 0.0}
    gaps = run_special(games, net)
    assert gaps[0] == 0
    assert gaps[1] == pytest.approx(-1 - 1)  # B at home: -10% of 10, minus 10% of 10
    assert gaps[2] == pytest.approx(2 * 0.9 * 2 / 3)  # one more game, then a new season
    assert gaps[3] == pytest.approx(-2 * 0.9 * 2 / 3)  # game c isn't played, so no change


def test_new_starters():
    games = make_games(6)
    games["home_qb_id"] = ["x", "y", "z", "y", "x", None]  # A, B, A, B, A, B
    games["away_qb_id"] = ["y", "x", "y", "x", "y", "x"]
    # Only z is new. x returning later isn't, and neither is a missing name.
    assert list(find_new_starters(games)) == [False, False, True, False, False, False]
    games["season"] = [2015, 2015, 2016, 2016, 2016, 2016]
    assert not find_new_starters(games)[2]  # a season's first game never counts


def test_a_games_own_result_and_later_games_do_not_change_its_measures():
    games = make_games(6)
    plays = make_plays(games)
    before = add_measures(games, plays, {})
    is_late = plays["game_id"].isin(["g3", "g4", "g5"])
    changed = plays.assign(
        epa=plays["epa"].where(~is_late, 5.0), success=plays["success"].where(~is_late, 1.0)
    )
    # The run numbers are centered on 2015, which shifts both teams equally.
    after = add_measures(games, changed, {})
    for name in ["special_gap", "run_gap"]:
        assert np.allclose(before[name][:4], after[name][:4])
        assert not np.allclose(before[name][4:], after[name][4:])


# --- Finding signals ---


def make_measured(**columns):
    values = {"wind_knots": np.nan, "special_gap": 0.0, "new_qb": False, "run_gap": 0.0}
    return make_games(2).assign(**(values | columns))


CUTOFFS = {SPECIAL: 1.0, RUN: 0.1}


def test_each_signal_and_its_side():
    measured = make_measured(
        wind_knots=[13, 12], special_gap=[1.0, -2.0], new_qb=[False, True], run_gap=[-0.1, 0.09]
    )
    found = {(s.game_id, s.signal): s.side for s in find_signals(measured, CUTOFFS).itertuples()}
    assert found == {
        ("g0", WIND): UNDER, ("g0", SPECIAL): "A", ("g0", RUN): "B",
        ("g1", SPECIAL): "A", ("g1", NEW_QB): UNDER,
    }  # fmt: skip
    assert find_signals(make_measured(), CUTOFFS).empty  # including no forecast


def test_cutoffs_keep_the_top_fifth():
    measured = pd.DataFrame({"special_gap": np.arange(-50, 50), "run_gap": np.arange(100.0)})
    cutoffs = find_cutoffs(measured)
    assert (measured["run_gap"].abs() >= cutoffs[RUN]).sum() == 20
    assert 19 <= (measured["special_gap"].abs() >= cutoffs[SPECIAL]).sum() <= 21


# --- Results ---


@pytest.mark.parametrize(
    "home, away, side, expected",
    [
        (20, 17, UNDER, True), (24, 17, UNDER, False), (23, 17, UNDER, None),  # total 40
        (24, 17, "A", True), (24, 17, "B", False),  # A is at home, and favored by 3
        (20, 17, "A", None), (19, 17, "B", True), (10, 17, "B", True),
    ],
)  # fmt: skip
def test_grading(home, away, side, expected):
    game = make_games(2).iloc[0].to_dict() | {"home_score": home, "away_score": away}
    assert grade(game, side) is expected


def test_a_missing_line_is_not_graded():
    with pytest.raises(ValueError):
        grade(make_games(2).iloc[0].to_dict() | {"total_line": np.nan}, UNDER)


def test_summary_leaves_out_pushes():
    result = summarize([True] * 60 + [False] * 40 + [None] * 5)
    assert (result["wins"], result["losses"], result["pushes"]) == (60, 40, 5)
    assert result["rate"] == 0.6 and result["low"] < 0.6 < result["high"]
    assert 0.05 < result["p_value"] < 0.10  # 60-40 alone isn't clearly above 52.4%


def test_holm_by_hand():
    adjusted = adjust_for_several({"a": 0.01, "b": 0.04, "c": 0.03, "d": 0.5})
    assert adjusted == pytest.approx({"a": 0.04, "c": 0.09, "b": 0.09, "d": 0.5})


def test_labels_need_both_periods():
    names = list(SIGNALS)
    test = {n: {"p_value": p} for n, p in zip(names, [0.001, 0.002, 0.04, 0.6])}
    history = {n: {"rate": r} for n, r in zip(names, [0.55, BREAK_EVEN - 0.01, 0.55, 0.55])}
    assert list(label(test, history).values()) == ["passed"] + ["not proven"] * 3


def test_history_never_loads_later_seasons(monkeypatch, tmp_path):
    loaded = []

    def stop(seasons):
        loaded.extend(seasons)
        raise KeyboardInterrupt

    monkeypatch.setattr(run_stage9.nfl, "load_schedules", stop)
    with pytest.raises(KeyboardInterrupt):
        run_stage9.run_history()
    assert loaded == list(range(2006, 2023))


def test_the_final_test_only_runs_once(monkeypatch, tmp_path):
    done = tmp_path / "results.json"
    done.write_text("{}")
    monkeypatch.setattr(run_stage9, "RESULTS", done)
    monkeypatch.setattr(run_stage9, "measure", None)
    with pytest.raises(SystemExit, match="only runs once"):
        run_stage9.run_final()


def test_every_signal_has_a_name():
    assert set(SIGNALS) == {WIND, SPECIAL, NEW_QB, RUN} and signals.VERSION
