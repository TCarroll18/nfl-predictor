"""Tests for logging tracked signals. They use made-up games."""

import pandas as pd
import pytest

from src.live import LiveDataError, append_to_log
from src.live_signals import (
    find_live_signals,
    keep_measured_games,
    latest_winds,
    make_final_lines,
    make_signal_rows,
    pick_games,
)
from src.signals import NEW_QB, RUN, SIGNALS, SPECIAL, WIND, add_measures, find_signals
from tests.test_signals import make_games, make_plays

NOW = pd.Timestamp("2015-10-14 12:00", tz="UTC")
SETTINGS = {"version": "v", "labels": dict.fromkeys(SIGNALS, "not tested yet")}


def make_week():
    """Five finished games and one to come."""
    games = make_games(6).assign(week=range(1, 7))
    games["kickoff_utc"] = games["kickoff"].dt.tz_localize("UTC")
    return games.head(5), games.tail(1).assign(home_score=None, away_score=None)


def signals(*names):
    sides = {WIND: "under", NEW_QB: "under", SPECIAL: "A", RUN: "B"}
    rows = [("g5", name, sides[name], 1.0) for name in names]
    return pd.DataFrame(rows, columns=["game_id", "signal", "side", "value"])


def log_rows(found, log=None, total=40.0, spread=3.0):
    _, upcoming = make_week()
    upcoming = upcoming.assign(total_line=total, spread_line=spread)
    return make_signal_rows(found, upcoming, log, SETTINGS, "abc", NOW)


def test_live_signals_match_the_historical_ones():
    """The live path must give the same numbers as the test on past games."""
    finished, upcoming = make_week()
    games = make_games(6)
    plays = make_plays(games)
    cutoffs = {SPECIAL: 0.0, RUN: 0.0}
    past = find_signals(add_measures(games, plays, {"g5": 14}), cutoffs)
    past = past[past["game_id"] == "g5"].reset_index(drop=True)
    before_kickoff = plays[plays["game_id"] != "g5"]
    live = find_live_signals(finished, upcoming, before_kickoff, {"g5": 14}, cutoffs)
    pd.testing.assert_frame_equal(live.reset_index(drop=True), past, check_dtype=False)
    assert set(live["signal"]) == {WIND, SPECIAL, RUN}


def test_each_signal_is_logged_with_its_own_line():
    rows = log_rows(signals(WIND, SPECIAL)).set_index("signal")
    assert (rows.loc[WIND, "line_type"], rows.loc[WIND, "line"]) == ("total", 40.0)
    assert (rows.loc[SPECIAL, "line_type"], rows.loc[SPECIAL, "line"]) == ("home_spread", 3.0)
    assert set(rows["label"]) == {"not tested yet"} and rows["is_on"].all()


def test_only_changes_are_logged(tmp_path):
    path = tmp_path / "predictions" / "log.csv"
    append_to_log(path, log_rows(signals(WIND, SPECIAL)))
    first = path.read_text()
    log = pd.read_csv(path)
    assert log_rows(signals(WIND, SPECIAL), log).empty

    moved = log_rows(signals(WIND, SPECIAL), log, total=38.5)  # only the total moved
    assert list(moved["signal"]) == [WIND] and moved["line"].iloc[0] == 38.5
    append_to_log(path, moved)
    off = log_rows(signals(WIND), pd.read_csv(path), total=38.5)
    assert list(off["signal"]) == [SPECIAL] and not off["is_on"].iloc[0]
    append_to_log(path, off)
    log = pd.read_csv(path)
    assert log_rows(signals(WIND), log, total=38.5).empty  # still off, so nothing new
    assert list(log_rows(signals(WIND, SPECIAL), log, total=38.5)["signal"]) == [SPECIAL]
    assert path.read_text().startswith(first)


def test_a_missing_line_is_logged_once_and_again_when_it_appears(tmp_path):
    path = tmp_path / "predictions" / "log.csv"
    append_to_log(path, log_rows(signals(WIND), total=None))
    log = pd.read_csv(path)
    assert log_rows(signals(WIND), log, total=None).empty
    assert log_rows(signals(WIND), log, total=41.0)["line"].iloc[0] == 41.0


def test_picks_supply_the_qbs_and_the_games():
    _, upcoming = make_week()
    kickoff = str(upcoming["kickoff_utc"].iloc[0])
    log = pd.DataFrame(
        {"game_id": "g5", "kickoff_utc": kickoff, "home_qb_id": ["old", "new"], "away_qb_id": "y"}
    )
    assert pick_games(log, upcoming, NOW)["home_qb_id"].iloc[0] == "new"
    assert pick_games(log, upcoming, pd.Timestamp(kickoff)).empty  # kicked off


def test_missing_plays_stop():
    finished, upcoming = make_week()
    plays = make_plays(finished)
    assert len(keep_measured_games(finished, upcoming, plays)) == 5
    with pytest.raises(LiveDataError, match="g4"):
        keep_measured_games(finished, upcoming, plays[plays["game_id"] != "g4"])


def test_the_last_saved_forecast_is_used():
    forecasts = pd.DataFrame({"game_id": ["g", "g", "h"], "wind_knots": [10, 15, 5]})
    assert latest_winds(forecasts) == {"g": 15, "h": 5}


def test_final_lines_are_saved_once_after_the_game():
    finished, upcoming = make_week()
    games = pd.concat([finished, upcoming])
    log = pd.DataFrame({"game_id": ["g4", "g4", "g5"]})
    lines = make_final_lines(log, None, games, NOW)
    assert list(lines["game_id"]) == ["g4"]  # g5 isn't over
    assert (lines["final_home_spread"].iloc[0], lines["final_total"].iloc[0]) == (3.0, 40.0)
    assert make_final_lines(log, lines, games, NOW).empty
