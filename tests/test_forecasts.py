"""Tests for the wind forecasts. They use made-up forecasts and no internet."""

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


def forecast(airport, issued):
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
    found, problems = save_forecasts.collect(games, set(), NOW)
    assert list(found["game_id"]) == ["early", "late"] and problems == []
    # The late game's own forecast isn't out, so the one before it is saved for now.
    assert set(found["issued_utc"]) == {"2026-12-27T00:00:00Z"}
    again, _ = save_forecasts.collect(games, {("early", "2026-12-27T00:00:00Z")}, NOW)
    assert list(again["game_id"]) == ["late"]


def test_one_bad_game_does_not_stop_the_others(monkeypatch):
    def fail_in_buffalo(airport, issued):
        if airport == "KBUF":
            raise requests.ConnectionError("down")
        return forecast(airport, issued)

    monkeypatch.setattr(save_forecasts, "download_forecast", fail_in_buffalo)
    games = save_forecasts.find_games(make_schedule().drop(columns="kickoff"), NOW)
    found, problems = save_forecasts.collect(games, set(), NOW)
    assert list(found["game_id"]) == ["late"]
    assert len(problems) == 1 and "early" in problems[0]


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
        download_forecast("KBUF", NOW, waits=(0, 0))


def test_a_brief_outage_is_retried(monkeypatch):
    answers = [requests.ConnectionError("down"), requests.ConnectionError("down"), ["row"]]

    def try_download(airport, issued):
        answer = answers.pop(0)
        if isinstance(answer, Exception):
            raise answer
        return answer

    monkeypatch.setattr(forecasts, "try_download", try_download)
    assert download_forecast("KBUF", NOW, waits=(0, 0, 0)) == ["row"]
