"""Tests for the wind forecasts. They use made-up forecasts and no internet."""

import sys

import pandas as pd
import pytest
import requests

from scripts import save_forecasts
from scripts.predict_live import git
from src import forecasts
from src.data import COLUMNS
from src.forecasts import download_forecast, find_airport, issue_time, wind_during_game
from tests.test_live import repo  # noqa: F401 (a fixture)


def utc(text):
    return pd.Timestamp(text, tz="UTC")


def rows(*values):
    return [{"ftime": f"2026-12-27 {hour:02}:00", "wsp": knots} for hour, knots in values]


@pytest.mark.parametrize(
    "kickoff, issued",
    [
        ("2026-12-27 18:00", "2026-12-27 00:00"),  # Sunday 1 PM: the evening before
        ("2026-12-28 01:20", "2026-12-27 12:00"),  # Sunday night: that morning
        ("2026-12-27 20:00", "2026-12-27 12:00"),  # exactly 8 hours
        ("2026-12-27 19:59", "2026-12-27 00:00"),
    ],
)
def test_only_forecasts_from_at_least_8_hours_before(kickoff, issued):
    assert issue_time(utc(kickoff)) == utc(issued)


def test_wind_is_for_the_middle_of_the_game():
    kickoff = utc("2026-12-27 18:00")
    # 18:00 and 21:00 are equally near 19:30, so the earlier one is used.
    assert wind_during_game(rows((15, 5), (18, 12), (21, 20)), kickoff)[1] == 12
    assert wind_during_game(rows((18, 12), (21, 20)), utc("2026-12-27 18:05"))[1] == 20


def test_missing_or_distant_values_are_not_used():
    kickoff = utc("2026-12-27 18:00")
    assert wind_during_game(rows((18, None), (21, 99)), kickoff) is None
    assert wind_during_game(rows((12, 15)), kickoff) is None
    assert wind_during_game([], kickoff) is None


@pytest.mark.parametrize(
    "roof, stadium, code, airport",
    [
        ("outdoors", "Highmark Stadium", "BUF00", "KBUF"),
        ("open", "AT&T Stadium", "DAL00", None),  # a roof that can open
        (None, "AT&T Stadium", "DAL00", None),
        ("outdoors", "Wembley Stadium", "LON00", None),
        ("outdoors", "Tottenham Hotspur Stadium", "JAX00", None),
    ],
)
def test_airports(roof, stadium, code, airport):
    assert find_airport({"roof": roof, "stadium": stadium, "stadium_id": code}) == airport


# --- Saving them ---

NOW = utc("2026-12-27 16:30")


def make_schedule():
    games = pd.DataFrame(
        {
            "game_id": ["started", "early", "late", "dome", "far"],
            "season": 2026, "week": 16, "location": "Home", "home_team": "X", "away_team": "Y",
            "gameday": ["2026-12-27", "2026-12-27", "2026-12-27", "2026-12-27", "2026-12-31"],
            "gametime": ["09:30", "13:00", "20:20", "13:00", "20:15"],
            "roof": ["outdoors", "outdoors", "outdoors", "dome", "outdoors"],
            "stadium": "Some Field", "stadium_id": ["BUF00", "BUF00", "CHI98", "DET00", "BUF00"],
        }
    )  # fmt: skip
    return games.reindex(columns=[*games, *(c for c in COLUMNS if c not in games)])


def forecast(airport, issued, waits=None):
    """The noon forecast isn't out yet."""
    if issued == utc("2026-12-27 12:00"):
        return []
    return [
        {"ftime": str(t.tz_localize(None)), "wsp": 14}
        for t in pd.date_range(issued, periods=21, freq="3h")
    ]


def test_new_forecasts_are_collected_once(monkeypatch):
    monkeypatch.setattr(save_forecasts, "download_forecast", forecast)
    games = save_forecasts.find_games(make_schedule().drop(columns="kickoff"), NOW)
    assert set(games["game_id"]) == {"early", "late", "dome"}
    found, missed = save_forecasts.collect(games, set(), NOW)
    assert list(found["game_id"]) == ["early", "late"] and missed == {}
    # The late game's own forecast isn't out, so the one before it is saved for now.
    assert set(found["issued_utc"]) == {"2026-12-27T00:00:00Z"}
    again, _ = save_forecasts.collect(games, {("early", "2026-12-27T00:00:00Z")}, NOW)
    assert list(again["game_id"]) == ["late"]


def test_one_bad_game_does_not_stop_the_others(monkeypatch):
    def fail_in_buffalo(airport, issued, waits):
        if airport == "KBUF":
            raise requests.HTTPError("bad answer")
        return forecast(airport, issued)

    monkeypatch.setattr(save_forecasts, "download_forecast", fail_in_buffalo)
    games = save_forecasts.find_games(make_schedule().drop(columns="kickoff"), NOW)
    found, missed = save_forecasts.collect(games, set(), NOW)
    assert list(found["game_id"]) == ["late"] and missed == {"early": "bad answer"}


# --- When the weather site is down ---


@pytest.fixture
def outage(repo, monkeypatch):  # noqa: F811
    """The site refuses every connection. Returns the waits and the tries."""
    import polars as pl

    seen = {"waits": [], "tries": 0}

    def refuse(*args, **kwargs):
        seen["tries"] += 1
        raise requests.ConnectionError("refused")

    monkeypatch.chdir(repo)
    monkeypatch.setenv("GITHUB_ACTIONS", "true")
    monkeypatch.setattr(sys, "argv", ["save_forecasts"])
    monkeypatch.setattr(requests, "get", refuse)
    monkeypatch.setattr(forecasts.time, "sleep", seen["waits"].append)
    games = make_schedule().drop(columns="kickoff")
    schedule = pl.from_pandas(games[games["game_id"] != "started"])
    monkeypatch.setattr(save_forecasts.nfl, "load_schedules", lambda seasons: schedule)
    return seen


def test_an_outage_is_a_warning_and_leaves_the_forecast_out(outage, monkeypatch, capsys):
    # 23 hours after the first game's forecast was due
    monkeypatch.setattr(save_forecasts, "utc_now", lambda: utc("2026-12-27 05:00"))
    save_forecasts.main()  # doesn't exit, so the step passes
    shown = capsys.readouterr().out
    assert "::warning::No wind forecast yet for early" in shown and "yet for late" in shown
    assert "::error::" not in shown and not save_forecasts.FORECAST_LOG.exists()
    # Three waits in all, not for each game, so a full Sunday can't run out of time.
    assert outage == {"waits": [5, 15, 30], "tries": 4}


def test_the_run_fails_after_24_hours_without_a_forecast(outage, monkeypatch, capsys):
    monkeypatch.setattr(save_forecasts, "utc_now", lambda: utc("2026-12-27 06:00"))
    with pytest.raises(SystemExit) as stopped:
        save_forecasts.main()
    shown = capsys.readouterr().out
    assert stopped.value.code == 1
    assert "::error::No wind forecast for early after 24 hours" in shown
    assert "::warning::No wind forecast yet for late" in shown  # due later, so not yet


def test_an_older_forecast_means_none_is_missing():
    games = save_forecasts.find_games(make_schedule().drop(columns="kickoff"), NOW)
    saved = {("early", "2026-12-26T12:00:00Z")}
    warnings, problems = save_forecasts.sort_missed({"early": "down"}, games, saved, NOW)
    assert problems == [] and "the last one stays" in warnings[0]


def test_other_problems_still_fail_at_once(outage, monkeypatch):
    def broken(seasons):
        raise ConnectionError("no schedule")

    monkeypatch.setattr(save_forecasts.nfl, "load_schedules", broken)
    with pytest.raises(SystemExit):
        save_forecasts.main()


def test_saving_only_adds_rows_and_a_dry_run_adds_none(repo, monkeypatch):  # noqa: F811
    import polars as pl

    monkeypatch.chdir(repo)
    schedule = pl.from_pandas(make_schedule().drop(columns="kickoff"))
    monkeypatch.setattr(save_forecasts.nfl, "load_schedules", lambda seasons: schedule)
    monkeypatch.setattr(save_forecasts, "download_forecast", forecast)
    monkeypatch.setattr(save_forecasts, "utc_now", lambda: NOW)
    save_forecasts.run(dry_run=True)
    assert not save_forecasts.FORECAST_LOG.exists()
    save_forecasts.run(dry_run=False)
    first = save_forecasts.FORECAST_LOG.read_text()
    save_forecasts.run(dry_run=False)  # nothing new
    assert save_forecasts.FORECAST_LOG.read_text() == first and first.count("\n") == 3
    assert git("show", "origin/live:predictions/forecast_log.csv") == first


def test_not_found_means_no_forecast_but_other_errors_stop(monkeypatch):
    answer = requests.Response()
    monkeypatch.setattr(requests, "get", lambda *args, **kwargs: answer)
    answer.status_code = 404
    assert download_forecast("KBUF", NOW) == []
    answer.status_code = 503
    with pytest.raises(requests.HTTPError):
        download_forecast("KBUF", NOW, waits=[0, 0])


def test_a_brief_outage_is_retried(monkeypatch):
    answers = [requests.ConnectionError("down"), requests.ConnectionError("down"), ["row"]]

    def try_download(airport, issued):
        answer = answers.pop(0)
        if isinstance(answer, Exception):
            raise answer
        return answer

    monkeypatch.setattr(forecasts, "try_download", try_download)
    assert download_forecast("KBUF", NOW, waits=[0, 0, 0]) == ["row"]
