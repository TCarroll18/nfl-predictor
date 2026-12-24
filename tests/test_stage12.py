"""Tests for stage 12: rain forecasts, and the weather and QB adjustment. All made up."""

import numpy as np
import pandas as pd
import pytest
import requests

from scripts import compare_stage12, save_rain
from src.forecasts import rain_during_game
from src.weather_total import INPUTS, adjust, fit_adjustment, rain_input, wind_input

KICKOFF = pd.Timestamp("2026-12-25T01:15:00Z")  # the middle of the game is 02:45


def forecast(hour, day=25, **changes):
    row = {"ftime": f"2026-12-{day} {hour:02d}:00", "wsp": 14, "tmp": 40, "typ": "R ",
           "p06": None, "q06": None}  # fmt: skip
    return row | changes


ROWS = [forecast(0, p06=10, q06=0), forecast(3), forecast(6, p06=80, q06=3), forecast(12, p06=5, q06=0)]


def test_rain_uses_the_period_with_the_middle_of_the_game():
    rain = rain_during_game(ROWS, KICKOFF)
    assert rain["period_ends_utc"] == pd.Timestamp("2026-12-25T06:00:00Z")
    assert (rain["chance"], rain["least_inches"], rain["kind"]) == (80, 0.25, "rain")


@pytest.mark.parametrize(
    "changes, kind",
    [({"typ": "S "}, "snow"), ({"typ": "Z "}, "rain"), ({"typ": None}, "rain"),
     ({"typ": None, "tmp": 30}, "snow"), ({"tmp": 30}, "rain")],
)  # fmt: skip
def test_snow_is_kept_apart_from_rain(changes, kind):
    rows = [ROWS[0], forecast(3, **changes), *ROWS[2:]]
    assert rain_during_game(rows, KICKOFF)["kind"] == kind


def test_missing_rain_is_not_a_dry_forecast():
    assert rain_during_game([], KICKOFF) is None
    assert rain_during_game(ROWS[:2], KICKOFF) is None  # the period with the game is missing
    assert rain_during_game([forecast(6, p06=999)], KICKOFF) is None


def test_the_inputs():
    assert list(wind_input(pd.Series([0, 8, 20.0]))) == pytest.approx([0, 0, 13.02])
    assert wind_input(pd.Series([np.nan])).isna().all()
    rain = rain_input(pd.Series([80, 80, np.nan]), pd.Series(["rain", "snow", None]))
    assert list(rain[:2]) == [80, 0] and np.isnan(rain[2])


def make_games(count=4000):
    random = np.random.default_rng(1)
    games = pd.DataFrame({
        "wind": np.where(random.random(count) < 0.3, np.nan, random.exponential(3, count)),
        "rain": random.integers(0, 100, count).astype(float),
        "qb_change": random.normal(0, 0.05, count),
    })  # fmt: skip
    effect = -0.4 * games["wind"].fillna(3) - 0.03 * games["rain"] + 20 * games["qb_change"]
    return games.assign(miss=5 + effect + random.normal(0, 5, count))


def test_planted_effects_are_found_and_blanks_do_nothing():
    games = make_games()
    model = fit_adjustment(games, INPUTS)
    assert model["wind"]["points"] == pytest.approx(-0.4, abs=0.08)
    assert model["rain"]["points"] == pytest.approx(-0.03, abs=0.006)
    assert model["qb_change"]["points"] == pytest.approx(20, abs=4)
    points = adjust(games, model)
    assert (points["wind"][games["wind"].isna()] == 0).all()
    assert abs(points["rain"].mean()) < 1e-9  # the average game doesn't move


def test_each_season_learns_only_from_earlier_ones():
    games = make_games().assign(season=lambda t: 2015 + t.index % 8)
    before = compare_stage12.predict_version(games, INPUTS)
    later = games["season"] >= 2020
    after = compare_stage12.predict_version(
        games.assign(miss=games["miss"].where(~later, 999.0)), INPUTS
    )
    early = games["season"].isin([2018, 2019, 2020])
    pd.testing.assert_frame_equal(before[early.reindex(before.index)], after[early.reindex(after.index)])
    assert not before.equals(after)


@pytest.mark.parametrize(
    "changes, passed",
    [({}, True), ({"gain": -0.1, "low": -0.2}, False), ({"seasons_won": 3}, False), ({"low": -0.01}, False)],
)
def test_the_rule(changes, passed):
    result = {"gain": 0.1, "seasons_won": 4, "low": 0.01} | changes
    assert compare_stage12.judge(result)["passed"] == passed


# --- Saving upcoming forecasts ---

GAMES = pd.DataFrame({
    "game_id": ["a", "indoors"], "kickoff_utc": [KICKOFF] * 2, "season": 2026, "week": 16,
    "airport": ["KPHL", None],
})  # fmt: skip
NOW = pd.Timestamp("2026-12-24T18:00:00Z")


def test_rain_is_saved_once_for_each_forecast(monkeypatch):
    monkeypatch.setattr(save_rain, "download_forecast", lambda *_: ROWS)
    rows = save_rain.collect(GAMES, set(), NOW)
    assert list(rows["game_id"]) == ["a"] and rows["chance"][0] == 80
    assert rows["issued_utc"][0] == "2026-12-24T12:00:00Z"
    assert save_rain.collect(GAMES, {("a", "2026-12-24T12:00:00Z")}, NOW).empty


def test_an_outage_only_warns(monkeypatch, capsys):
    def fail(*_):
        raise requests.ConnectionError("down")

    monkeypatch.setattr(save_rain, "download_forecast", fail)
    assert save_rain.collect(GAMES, set(), NOW).empty
    assert "WARNING" in capsys.readouterr().out
