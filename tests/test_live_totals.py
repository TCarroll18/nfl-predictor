"""Tests for the total we show. Every game is made up."""

import json
import re
from pathlib import Path

import numpy as np
import pandas as pd
import pytest
import yaml

from src.cards import draw_card
from src.lines import list_live_games
from src.live_totals import (
    INDOORS,
    NOT_OUT,
    SNOW,
    add_weather,
    compare_with_previous,
    describe_moves,
    make_injury_rows,
    make_total_rows,
    shown_totals,
    started_on,
    totals_that_count,
    use_totals,
)
from src.picks import picks_for_week
from src.record_cards import draw_total_comparison
from tests.test_picks import NOW, TEAMS, make_row
from views import common

FROZEN = json.loads(Path("outputs/stage12_total.json").read_text())
INJURIES = json.loads(Path("outputs/stage18_total.json").read_text())
KICKOFF = "2026-12-27T18:00:00Z"
FIRST, SECOND = "2026-12-23T19:00:00Z", "2026-12-24T19:00:00Z"


def score(game="g1", **changes):
    return {
        "logged_at_utc": FIRST, "win_logged_at_utc": FIRST, "kickoff_utc": KICKOFF, "game_id": game,
        "season": 2026, "week": 16, "chosen_home_prob": 0.7, "home_margin": 5.0, "total": 44.0,
        "total_used": "model", "away_points": 20, "home_points": 25, "margin_range": 16.0,
        "total_range": 17.6, "market_spread_line": 3.0, "market_total_line": 40.0,
    } | changes  # fmt: skip


def games(**changes):
    row = {"game_id": "g1", "airport": "KPHL", "qb_change": 0.0, "new_qb": False}
    return pd.DataFrame([row | changes])


def total_rows(winds, rain, log=None, scores=None, **changes):
    table = add_weather(games(**changes), winds, rain)
    return make_total_rows(table, scores or {"g1": score()}, FROZEN, log, "abc", NOW)


# --- Working it out ---


def test_bad_weather_lowers_the_total_and_the_parts_add_up():
    row = total_rows({"g1": 20}, {"g1": (90, "rain")}).iloc[0]
    assert row["wind_points"] < -4 and row["rain_points"] < -2 and row["stage8_total"] == 44
    parts = row[["stage8_total", "wind_points", "rain_points", "qb_points"]].sum()
    assert row["total"] == pytest.approx(parts, abs=1e-3)


@pytest.mark.parametrize("airport", [None, np.nan])
def test_domes_never_get_weather(airport):
    row = total_rows({"g1": 30}, {"g1": (100, "rain")}, airport=airport).iloc[0]
    assert (row["weather"], row["wind_points"], row["rain_points"]) == (INDOORS, 0, 0)


def test_no_forecast_counts_as_average_weather():
    row = total_rows({}, {}).iloc[0]
    assert (row["weather"], row["wind_points"], row["rain_points"]) == (NOT_OUT, 0, 0)


def test_snow_isnt_counted_as_rain():
    row = total_rows({"g1": 5}, {"g1": (90, "snow")}).iloc[0]
    assert row["weather"] == SNOW and row["rain_points"] > 0  # the same as a dry day


def test_only_changes_are_logged_and_never_after_kickoff():
    log = total_rows({}, {})
    assert total_rows({}, {}, log).empty
    assert len(total_rows({"g1": 20}, {}, log)) == 1  # a forecast came out
    assert len(total_rows({}, {}, log, {"g1": score(win_logged_at_utc=SECOND)})) == 1  # a new pick
    assert total_rows({}, {}, None, {"g1": score(kickoff_utc="2026-12-27T11:00:00Z")}).empty


# --- Showing it ---


def details(**changes):
    return {"wind_points": 0.0, "rain_points": 0.0, "qb_points": 0.0, "new_qb": False} | changes


@pytest.mark.parametrize(
    "changes, text",
    [
        ({"wind_points": -1.9, "rain_points": -2.5}, "Rain and wind: −4 points"),
        ({"wind_points": -4.4, "rain_points": 0.4}, "Wind: −4 points"),
        ({"rain_points": -2.5, "wind_points": 0.7}, "Rain: −2 points"),
        ({"wind_points": 0.7, "rain_points": 0.4}, ""),  # calm and dry isn't news
        ({"qb_points": -3.0}, ""),  # not a new starter
        ({"qb_points": -1.2, "new_qb": True}, "New QB: −1 point"),
        ({"qb_points": 0.6, "new_qb": True}, ""),
        ({"wind_points": -3.0, "qb_points": -2.0, "new_qb": True}, "Wind: −3 points, new QB: −2 points"),
    ],
)
def test_the_short_line(changes, text):
    assert describe_moves(details(**changes)) == text


def show_card(log, **changes):
    saved = use_totals({"g1": score(**changes)}, log)
    row = make_row(logged_at_utc=FIRST)
    return draw_card(
        picks_for_week(pd.DataFrame([row]), 2026, 16, TEAMS, {}, {}, NOW, saved)[0]
    )


def test_a_card_shows_one_total_and_the_score_uses_it():
    old = show_card(None)
    assert "Total: <strong>44</strong>" in old and "moves" not in old.split("</style>")[-1]
    log = total_rows({"g1": 20}, {"g1": (90, "rain")})
    new = show_card(log)
    assert "Rain and wind: −7 points" in new and "<strong>44</strong>" not in new
    assert "Bees 21, Ants 16" in re.sub("<[^>]+>", "", new)  # 36.8 points, and still by 5
    assert "Bees −5" in new and "70%" in new  # the spread and winner didn't change


def test_a_later_pick_keeps_the_last_total():
    log = total_rows({"g1": 20}, {})
    saved = use_totals({"g1": score(home_margin=6.0), "g2": score("g2")}, log)
    assert saved["g1"]["total"] == log["total"][0]
    assert saved["g1"]["home_points"] - saved["g1"]["away_points"] == 6
    assert saved["g2"] == score("g2")  # it has no new total


# --- The track record ---


def test_each_game_counts_one_total_with_its_own_line():
    log = total_rows({"g1": 20}, {})
    late = log.assign(logged_at_utc="2026-12-27T19:00:00Z", total=99.0)
    log = pd.concat([log.assign(market_total_line=38.0), late])
    wins = pd.DataFrame([{"logged_at_utc": FIRST, "kickoff_utc": KICKOFF, "game_id": g} for g in ["g1", "g2"]])
    saved = pd.DataFrame([score(), score("g2")])
    found = list_live_games(wins, saved, {"g1": (20, 24), "g2": (20, 24)}, {}, log)
    totals = found[found["what"] == "total"].set_index("game_id")
    assert len(totals) == 2 and len(found) == 4
    assert totals["line"].to_dict() == {"g1": 38.0, "g2": 40.0}
    assert totals["ours"]["g1"] == totals_that_count(log)["g1"]["total"] != 99
    assert totals["ours"]["g2"] == 44.0
    old = list_live_games(wins, saved, {"g1": (20, 24), "g2": (20, 24)}, {})
    spreads = [t[t["what"] == "spread"].reset_index(drop=True) for t in (found, old)]
    pd.testing.assert_frame_equal(*spreads)


def test_the_changeover_date_is_the_first_row_in_eastern_time():
    assert started_on(None) is None
    log = pd.DataFrame({"logged_at_utc": ["2026-12-26T03:00:00Z", "2026-12-27T03:00:00Z"]})
    assert started_on(log).day == 25


def test_a_damaged_log_falls_back_to_the_older_total(monkeypatch):
    def fail(name):
        raise ValueError("damaged")

    monkeypatch.setattr(common, "read_csv", fail)
    assert common.load_total_log() is None


def test_totals_are_logged_after_the_picks_and_forecasts():
    steps = yaml.safe_load(Path(".github/workflows/run.yml").read_text())["jobs"]["update"]["steps"]
    names = [step.get("name") for step in steps]
    order = ["Log predictions", "Push ratings and scores", "Save wind forecasts",
             "Save rain forecasts", "Log totals"]  # fmt: skip
    assert [name for name in names if name in order] == order
    assert "!cancelled()" in steps[names.index("Log totals")]["if"]


# --- Stage 18: missing players ---


def injury_rows(totals, log=None, offense=2.665, defense=5.7, now=NOW):
    table = pd.DataFrame([{"game_id": "g1", "missing_offense": offense, "missing_defense": defense}])
    return make_injury_rows(table, totals_that_count(totals), INJURIES, log, "abc", now)


def test_missing_defenders_raise_the_total_and_missing_offense_lowers_it():
    before = total_rows({}, {})
    row = injury_rows(before).iloc[0]
    assert row["defense_points"] == pytest.approx(3.0, abs=0.01)
    assert row["offense_points"] == pytest.approx(0, abs=0.01)
    assert row["previous_total"] == before["total"].iloc[0] and row["stage8_total"] == 44
    assert row["total"] == pytest.approx(row["previous_total"] + 3.0, abs=0.01)
    assert (row["version"], row["previous_version"]) == ("total-v3", "total-v2")
    assert injury_rows(before, offense=6, defense=2.705).iloc[0]["offense_points"] < -2


def test_injury_rows_only_log_changes_and_never_after_kickoff():
    before = total_rows({}, {})
    log = injury_rows(before)
    assert injury_rows(before, log).empty
    assert len(injury_rows(before, log, defense=3.0)) == 1
    assert injury_rows(before, now=pd.Timestamp(KICKOFF)).empty


def test_the_injury_total_is_the_one_shown_and_only_the_total_changes():
    before = total_rows({}, {})
    old, new = show_card(before), show_card(shown_totals(before, injury_rows(before)))
    assert "Missing defenders: +3 points" in new and "Missing defenders" not in old
    assert "Total: <strong>44</strong>" not in new and "Total: <strong>47</strong>" in new
    for same in ["Bees −5", "70%"]:
        assert same in old and same in new
    assert shown_totals(before, None) is before


def test_games_from_before_it_took_over_keep_the_total_they_showed():
    before = pd.concat([total_rows({}, {}), total_rows({}, {}).assign(game_id="old")])
    shown = totals_that_count(shown_totals(before, injury_rows(before)))
    assert (shown["g1"]["version"], shown["old"]["version"]) == ("total-v3", "total-v2")
    assert describe_moves(shown["old"]) == ""  # its injury columns are blank


@pytest.mark.parametrize(
    "offense, defense, text",
    [
        (0.2, 2.9, "Missing defenders: +3 points"),
        (-2.1, 0.0, "Missing offensive players: −2 points"),
        (1.6, 1.4, "Healthier offenses than usual and missing defenders: +3 points"),
        (0.6, 0.3, ""),
        (-1.5, 1.4, ""),  # they cancel out
    ],
)
def test_the_injury_line(offense, defense, text):
    assert describe_moves(details(offense_points=offense, defense_points=defense)) == text


def many_games(count, ours, previous):
    games = [f"g{number:03}" for number in range(count)]
    log = pd.DataFrame(
        {"game_id": games, "logged_at_utc": FIRST, "kickoff_utc": KICKOFF, "total": ours,
         "previous_total": previous}
    )  # fmt: skip
    return log, {game: (20, 20) for game in games}


def test_it_switches_back_only_after_100_games_with_a_higher_miss():
    assert compare_with_previous(None, {})["games"] == 0
    assert not compare_with_previous(*many_games(99, 50, 44))["switch_back"]
    worse = compare_with_previous(*many_games(100, 50, 44))
    assert worse["switch_back"] and (worse["injury"], worse["previous"]) == (10, 4)
    assert not compare_with_previous(*many_games(100, 42, 44))["switch_back"]
    assert compare_with_previous(*many_games(130, 50, 44))["games"] == 100
    assert "switching back" in draw_total_comparison(worse)
    few = draw_total_comparison(compare_with_previous(*many_games(3, 50, 44)))
    assert "Too early to judge: 3 of 100 games" in few and "failed our own test" in few
