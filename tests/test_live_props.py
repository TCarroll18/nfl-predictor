"""Tests for the live projections and their page. No internet."""

import json

import pandas as pd
import pytest

from scripts import predict_props
from src.live_props import (
    ACTIVE,
    EXPANDED,
    MAIN,
    REMOVED,
    build_live_tables,
    last_rows,
    make_player_rows,
    make_total_rows,
    project_players,
    replaced_on,
)
from src.prop_cards import draw_prop, list_props, make_note, most_common_lines
from src.prop_models import MARKETS, Settings, fit_market
from src.props import add_results
from tests.test_props import make_league, rows_for
from views import common

KICKOFF = pd.Timestamp("2026-12-27T18:00:00Z")
NOW = KICKOFF - pd.Timedelta(hours=2)
UPCOMING = pd.DataFrame(
    {"game_id": ["g"], "season": [2026], "week": [16], "kickoff_utc": [KICKOFF],
     "away_team": ["HOU"], "home_team": ["PHI"]}
)  # fmt: skip


VERSIONS = {market.name: "v1" for market in MARKETS}


def player(player_id="p1", projection=60.0, **changes):
    row = {
        "game_id": "g", "team": "PHI", "opponent": "HOU", "player_id": player_id, "position": "RB",
        "market": "rushing_yards", "group": MAIN, "status": ACTIVE, "projection": projection,
        "volume": 14.0, "efficiency": 4.2, "last8_average": 55.0, "last8_median": 50.0,
        "opponent_gap": 0.06, "teammates_out": False, "questionable": False, "wind_knots": 0.0,
    }  # fmt: skip
    return row | changes


def log_rows(players, log=None, now=NOW, **versions):
    table = pd.DataFrame(players, columns=list(player()))
    return make_player_rows(table, {"p1": "Al Run"}, log, UPCOMING, VERSIONS | versions, "abc", now)


# --- The same as the backtest ---


def test_live_rows_match_the_backtest():
    league = make_league()
    games = league["games"]
    past = rows_for(league)
    upcoming = games.tail(1).assign(home_score=None, away_score=None)
    live = build_live_tables(
        games.iloc[:-1], upcoming, league["player_games"], league["statuses"], league["charts"],
        league["qbs"], league["lines"], {}, [0.2],
    )[0.2]  # fmt: skip
    expected = past[past["week"] == 12].reset_index(drop=True)
    order = ["team", "player_id"]
    pd.testing.assert_frame_equal(
        live.sort_values(order).reset_index(drop=True),
        expected.sort_values(order).reset_index(drop=True),
    )


def test_failed_markets_are_never_projected():
    league = make_league(weeks=30)
    rows = add_results(rows_for(league), league["player_games"])
    models = {m.name: fit_market(rows, m, Settings(0.2, m.pulls[0])) for m in MARKETS[:1]}
    usual = {market.rate: 5.0 for market in MARKETS}
    found = project_players({0.2: rows}, models, usual)
    assert set(found["market"]) == {"rushing_yards"}


# --- The log ---


def test_only_changes_are_logged():
    first = log_rows([player(), player("p2", 30.0)])
    assert len(first) == 2 and first.iloc[0]["player"] == "Al Run"
    again = log_rows([player(), player("p2", 30.0)], first, NOW + pd.Timedelta(hours=1))
    assert again.empty
    moved = log_rows([player(projection=61.0), player("p2", 30.0)], first)
    assert moved["player_id"].tolist() == ["p1"]
    promoted = log_rows([player(), player("p2", 30.0, group=EXPANDED)], first)
    assert promoted["player_id"].tolist() == ["p2"]


def test_a_player_who_drops_out_is_marked_and_can_return():
    first = log_rows([player(), player("p2", 30.0)])
    out = log_rows([player()], first)
    assert out[["player_id", "status"]].values.tolist() == [["p2", REMOVED]]
    assert list(out.columns) == list(first.columns)  # so it fits in the same file
    log = pd.concat([first, out], ignore_index=True)
    assert log_rows([player()], log).empty  # said once is enough
    back = log_rows([player(), player("p2", 30.0)], log)
    assert back[["player_id", "status"]].values.tolist() == [["p2", ACTIVE]]


def test_a_new_version_logs_only_the_stats_it_replaces():
    """Even an unchanged number gets a row, so the log shows when the version changed."""
    players = [player(), player(market="receptions", projection=3.0)]
    first = log_rows(players)
    later = NOW + pd.Timedelta(minutes=5)
    changed = log_rows(players, first, later, receptions="v2")
    assert changed[["market", "version"]].values.tolist() == [["receptions", "v2"]]
    log = pd.concat([first, changed], ignore_index=True)
    assert log_rows(players, log, later, receptions="v2").empty
    assert replaced_on(log, "v2") == later and replaced_on(first, "v2") is replaced_on(None, "v2") is None


def test_only_the_stats_that_passed_get_the_new_version():
    models = {"version": "props-v1", "with_lines": {m.name: m.name for m in MARKETS}}
    newer = [json.loads(path.read_text()) for path in predict_props.NEWER]
    shown, versions, replaced, old_versions = predict_props.pick_versions(models, newer)
    assert versions == {"rushing_yards": "props-v5", "receiving_yards": "props-v4",
                        "receptions": "props-v4", "passing_yards": "props-v1"}  # fmt: skip
    # The version each one used before keeps being logged in the background.
    stage14, stage16, stage17, stage23 = [file["models"] for file in newer]
    assert old_versions == {"receiving_yards": "props-v3", "receptions": "props-v2",
                            "rushing_yards": "props-v1"}  # fmt: skip
    assert replaced == {"receiving_yards": stage16["receiving_yards"], "receptions": stage14["receptions"],
                        "rushing_yards": "rushing_yards"}  # fmt: skip
    assert {name: shown[name] for name in stage17} == stage17
    assert shown["rushing_yards"] == stage23["rushing_yards"] and shown["passing_yards"] == "passing_yards"


def test_a_problem_with_the_old_version_only_warns(monkeypatch):
    warnings = []
    monkeypatch.setattr(predict_props, "show_warning", warnings.append)
    predict_props.save_old_version(None, {"receptions": {}}, {}, {}, UPCOMING, {"receptions": "v1"}, "abc", NOW, True)
    assert "weren't logged" in warnings[0]


def test_rows_logged_after_kickoff_never_count():
    log = pd.concat([log_rows([player()]), log_rows([player(projection=99.0)], now=KICKOFF)])
    assert last_rows(log, ["player_id"])["projection"].tolist() == [60.0]


def test_totals_are_logged_when_they_change():
    scores = {"g": {"total": 45.04}}
    first = make_total_rows({"g": 47.02}, scores, None, UPCOMING, "t1", "abc", NOW)
    assert first[["players_total", "stage8_total"]].values.tolist() == [[47.0, 45.0]]
    assert make_total_rows({"g": 47.04}, scores, first, UPCOMING, "t1", "abc", NOW).empty
    assert len(make_total_rows({"g": 48.0}, scores, first, UPCOMING, "t1", "abc", NOW)) == 1


def test_a_failure_is_reported_and_nothing_else_happens(monkeypatch, capsys):
    def fail(dry_run):
        raise ConnectionError("offline")

    monkeypatch.setattr(predict_props, "run", fail)
    monkeypatch.setattr(predict_props.sys, "argv", ["predict_props"])
    with pytest.raises(SystemExit):
        predict_props.main()
    assert "weren't logged: offline" in capsys.readouterr().out


# --- Lines ---


def line(book, number, **changes):
    row = {
        "saved_at_utc": "2026-12-27T16:30:00Z", "kickoff_utc": "2026-12-27T18:00:00Z",
        "game_id": "g", "player_id": "p1", "market": "rushing_yards", "book": book,
        "line": number, "matched": True,
    }  # fmt: skip
    return row | changes


def test_the_most_common_line_from_the_last_save_is_used():
    old = [line(b, 50.5, saved_at_utc="2026-12-26T23:07:00Z") for b in "abcd"]
    late = [line(b, 99.5, saved_at_utc="2026-12-27T18:01:00Z") for b in "abcdef"]
    new = [line("a", 61.5), line("b", 61.5), line("c", 64.5)]
    key = ("g", "p1", "rushing_yards")
    assert most_common_lines(pd.DataFrame(old + late + new)) == {key: (61.5, 2, "Sun 11:30 AM ET")}
    tied = [line("a", 60.5), line("b", 61.5), line("c", 70.5)]
    assert most_common_lines(pd.DataFrame(tied))[key][:2] == (61.5, 1)


def test_unmatched_names_are_never_shown():
    assert most_common_lines(pd.DataFrame([line("a", 60.5, matched=False)])) == {}


# --- The page ---

TEAMS = {"HOU": {"nick": "Texans"}, "PHI": {"nick": "Eagles"}}


@pytest.mark.parametrize(
    "changes, words",
    [
        ({}, "The Texans usually allow more yards per run than average."),
        ({"opponent_gap": -0.05}, "allow fewer yards per run"),
        ({"opponent_gap": 0.01}, "about average for yards per run"),
        ({"teammates_out": True}, "extra work"),
        ({"questionable": True}, "He is Questionable."),
        ({"wind_knots": 15.0, "market": "passing_yards"}, "about 17 mph"),
    ],
)
def test_notes_are_plain(changes, words):
    assert words in make_note(player(**changes), "Texans")


def test_wind_is_not_mentioned_for_runs():
    assert "Wind" not in make_note(player(wind_knots=20.0), "Texans")


def test_props_show_the_line_and_the_group():
    log = log_rows([player(), player("p2", 30.0, group=EXPANDED)])
    found = {("g", "p1", "rushing_yards"): (61.5, 3, "Sat 6:11 PM ET")}
    first, second = list_props(log, 2026, 16, "rushing_yards", TEAMS, found)["g"]
    assert "61.5" in draw_prop(first) and "3 books" in draw_prop(first)
    assert "Expanded role" not in draw_prop(first) and "Expanded role" in draw_prop(second)
    assert "Saved Sat 6:11 PM ET" in draw_prop(first)
    assert '61.5<small class="saved">Sat 6:11 PM</small>' in draw_prop(first)  # without tapping
    assert "None" in draw_prop(second) and "Saved" not in draw_prop(second)
    assert list_props(log, 2026, 16, "receptions", TEAMS, found) == {}


def test_removed_players_are_not_shown():
    first = log_rows([player(), player("p2", 30.0)])
    log = pd.concat([first, log_rows([player()], first, NOW + pd.Timedelta(minutes=1))])
    assert len(list_props(log, 2026, 16, "rushing_yards", TEAMS, {})["g"]) == 1


def test_lines_are_optional(monkeypatch):
    def fail():
        raise KeyError("PROPS_READ_TOKEN")

    monkeypatch.setattr(common, "download_prop_lines", fail)
    assert common.load_prop_lines() is None


def test_the_frozen_models_match_the_results():
    models = json.loads((common.FOLDER / "outputs/stage10_models.json").read_text())
    results = json.loads((common.FOLDER / "outputs/stage10_results.json").read_text())
    assert set(models["with_lines"]) == {name for name, r in results.items() if r["passed"]}
    assert models["failed"] == [name for name, r in results.items() if not r["passed"]]


def test_a_new_week_starts_when_the_log_only_has_earlier_games():
    """The log exists, but nobody in the upcoming games is in it yet."""
    log = log_rows([player(), player("p2", 30.0)]).assign(game_id="last week")
    rows = log_rows([player(), player("p2", 30.0)], log)
    assert rows["player_id"].tolist() == ["p1", "p2"]
    assert list(rows.columns) == list(log.columns)
    assert log_rows([], log).empty
