"""Tests for the missing cornerbacks boost. Every player here is made up."""

import json

import pandas as pd
import pytest

from scripts import predict_props
from src.adjustments import Adjustments, find_versions
from src.corners import (
    BOOST,
    UNBOOSTED_LOG,
    VERSION,
    faces_missing_corners,
    find_boost,
    find_corner_snaps,
    find_missing_corners,
)
from src.live_props import ACTIVE, REMOVED
from src.prop_cards import draw_reasons
from src.prop_reasons import add_adjustments
from src.prop_record import compare_adjustments
from src.prop_record_cards import draw_adjustment
from tests.test_live_props import KICKOFF, NOW, UPCOMING, player
from tests.test_quick_picks import find, make_line, make_player, make_prop, with_props

LOCKED = json.loads(BOOST.read_text())
WEEKS = 8


def make_games():
    """Team A plays every Sunday. Week 8 is the one to project."""
    first = pd.Timestamp("2026-09-13 13:00")
    return pd.DataFrame(
        [{"game_id": f"g{week}", "season": 2026, "week": week, "home_team": "A", "away_team": "B",
          "kickoff": first + pd.Timedelta(weeks=week - 1)} for week in range(1, WEEKS + 1)]
    )  # fmt: skip


def snaps_for(name, shares, is_corner=True):
    """`shares` maps a week to his share of the defense's snaps."""
    return [{"game_id": f"g{week}", "team": "A", "player_id": name, "share": share, "is_corner": is_corner}
            for week, share in shares.items()]  # fmt: skip


def missing(rows, status):
    found = find_missing_corners(make_games(), pd.DataFrame(rows), {(2026, 8, "A"): status}, {"g8"})
    return found["g8", "A"]


def test_the_locked_boosts_follow_the_rules():
    assert LOCKED["boosts"] == {"receiving_yards": 0.024, "receptions": 0.025}
    assert LOCKED["version"] == VERSION and LOCKED["passed_our_test"] is False
    for name, found in LOCKED["details"].items():
        full = found["boosted"]["ratio"] / found["others"]["ratio"] - 1
        assert LOCKED["boosts"][name] == round(min(max(full / 2, 0), 0.10), 3)


@pytest.mark.parametrize(
    "shares, status, counts",
    [
        ({5: 0.6, 6: 0.6, 7: 0.6}, 1.0, True),
        ({5: 0.6, 6: 0.6, 7: 0.5}, 1.0, False),  # under 60% on average
        ({6: 1.0, 7: 1.0}, 1.0, False),  # only 2 games
        ({1: 1.0, 2: 1.0, 4: 1.0}, 1.0, True),  # week 4 is the first of the last 4
        ({1: 1.0, 2: 1.0, 3: 1.0}, 1.0, False),  # hasn't played in the last 4
        ({5: 1.0, 6: 1.0, 7: 1.0}, 0.3, False),  # Questionable
        ({5: 1.0, 6: 1.0, 7: 1.0}, 0.0, False),
        ({5: 1.0, 6: 1.0, 8: 1.0}, 1.0, False),  # the game itself never counts
    ],
)
def test_who_is_a_missing_starter(shares, status, counts):
    assert missing(snaps_for("x", shares), {"x": status}) == (["x"] if counts else [])


def test_only_cornerbacks_still_on_the_team_count():
    shares = {5: 1.0, 6: 1.0, 7: 1.0}
    assert missing(snaps_for("safety", shares, is_corner=False), {"safety": 1.0}) == []
    assert missing(snaps_for("gone", shares), {}) == []


def test_a_listed_db_needs_that_weeks_roster():
    snaps = pd.DataFrame(
        [{"game_id": "g1", "season": 2026, "week": 1, "team": "A", "pfr_player_id": name, "position": position,
          "defense_snaps": 50, "defense_pct": 0.9} for name, position in [("a", "CB"), ("b", "DB"), ("c", "DB"), ("d", "FS")]]
    )  # fmt: skip
    players = pd.DataFrame({"pfr_id": list("abcd"), "gsis_id": list("ABCD")})
    rosters = pd.DataFrame({"season": 2026, "week": [1, 2, 1], "gsis_id": list("BCD"),
                            "depth_chart_position": ["CB", "CB", "FS"]})  # fmt: skip
    found = find_corner_snaps(snaps, rosters, players).set_index("player_id")["is_corner"]
    assert found.to_dict() == {"A": True, "B": True, "C": False, "D": False}


def test_two_missing_corners_boost_only_the_chosen_stats():
    rows = pd.DataFrame({"game_id": ["g", "g"], "opponent": ["A", "B"]})
    out = {("g", "A"): ["x", "y"], ("g", "B"): ["z"]}
    assert faces_missing_corners(rows, out).tolist() == [True, False]
    assert find_boost(rows, "receiving_yards", LOCKED, out).tolist() == [0.024, 0.0]
    for market in ["passing_yards", "rushing_yards"]:
        assert find_boost(rows, market, LOCKED, out).tolist() == [0.0, 0.0]
    assert find_boost(rows, "receptions", LOCKED | {"in_use": False}, out).tolist() == [0.0, 0.0]
    assert find_boost(rows, "receptions", None, None).tolist() == [0.0, 0.0]


def test_both_numbers_are_logged_with_their_own_versions():
    plain = pd.DataFrame([player("p1", 68.0, market="receiving_yards"), player("p2", 250.0, market="passing_yards")])
    out = {("g", "HOU"): ["x", "y"]}
    shares = Adjustments(LOCKED, out).find_all(plain, "main")
    shown = plain.assign(projection=[69.6, 250.0], own_version=find_versions(shares))
    versions = {"receiving_yards": "props-v4", "passing_yards": "props-v1"}
    rows = predict_props.make_player_rows(shown, {}, None, UPCOMING, versions, "abc", NOW)
    assert rows[["projection", "version"]].values.tolist() == [[69.6, VERSION], [250.0, "props-v1"]]
    again = predict_props.make_player_rows(shown, {}, rows, UPCOMING, versions, "abc", NOW + pd.Timedelta(minutes=5))
    assert again.empty and list(again.columns) == list(rows.columns)
    saved = {}
    old, predict_props.save = predict_props.save, lambda path, rows, *_: saved.update({path: rows})
    try:
        wanted = shares["corners"] != 0
        predict_props.save_background(UNBOOSTED_LOG, plain, wanted, {}, UPCOMING, versions, "abc", NOW, True)
    finally:
        predict_props.save = old
    assert saved[UNBOOSTED_LOG][["projection", "version"]].values.tolist() == [[68.0, "props-v4"]]


def test_a_problem_only_leaves_out_the_boost(monkeypatch):
    warnings = []
    monkeypatch.setattr(predict_props, "show_warning", warnings.append)
    monkeypatch.setattr(predict_props.nfl, "load_rosters_weekly", lambda seasons: 1 / 0)
    assert predict_props.find_missing(pd.DataFrame({"season": []}), None, None, UPCOMING, {}) == {}
    assert "wasn't used" in warnings[0]


def test_the_breakdown_shows_the_real_numbers():
    reasons = {"role": 70.1, "injuries": -3.3, "script": 1.0, "opponent": 0.2, "wind": 0.0, "total": 68.0}
    assert add_adjustments(reasons, 0.0, 0.0, "receiving_yards") == reasons
    boosted = add_adjustments(reasons, 0.024, 0.0, "receiving_yards")
    assert (boosted["corners"], boosted["total"]) == (1.6, 69.6)
    page = draw_reasons(make_player(boosted, 69.6))
    assert "Opponent missing 2+ starting corners: +1.6 yards (+2.4%)" in page
    assert "Based on a small number of past games." in page
    assert "corners" not in draw_reasons(make_player(reasons, 68.0))


@pytest.mark.parametrize(
    "ours, plain, is_kept",
    [
        (56.0, 55.5, True),  # both are 5 or more over the 50.5 line
        (56.0, 55.0, False),  # only the boost makes the gap big enough
        (45.0, 43.0, True), (45.5, 44.0, True),
        (60.0, None, False),  # the unboosted number is missing
        (60.0, 40.0, False),  # they are on different sides
    ],
)  # fmt: skip
def test_the_boost_cannot_create_a_quick_pick(ours, plain, is_kept):
    kind = {"market": "receiving_yards"}
    saved = with_props([make_prop("a", ours, version=VERSION, **kind)], [make_line("a", 50.5, **kind)])
    if plain is not None:
        saved["unboosted"] = pd.DataFrame([make_prop("a", plain, **kind)])
    assert any(row.is_prop for row in find(saved)[1]) == is_kept


def test_players_without_the_boost_need_no_second_number():
    saved = with_props([make_prop("a", 60.0, version="props-v4")], [make_line("a", 50.5)])
    assert any(row.is_prop for row in find(saved)[1])


def test_both_numbers_are_graded_on_the_same_players():
    kind = {"market": "receiving_yards", "logged_at_utc": NOW, "kickoff_utc": KICKOFF, "version": VERSION}
    log = pd.DataFrame([player("p1", 70.0, **kind), player("p1", 6.0, **kind | {"market": "receptions"}),
                        player("out", 50.0, **kind), player("other", 50.0, **kind | {"version": "props-v4"})])  # fmt: skip
    plain = log.assign(projection=log["projection"] - 2, version="props-v4")
    results = {"g": {"p1": {"receiving_yards": 80, "receptions": 4}, "out": None,
                     "other": {"receiving_yards": 1, "receptions": 1}}}  # fmt: skip
    games, stats = compare_adjustments(log, plain, None, results)["corners"]
    assert games == 1 and stats == {
        "receiving_yards": {"props": 1, "with": 10.0, "without": 12.0},
        "receptions": {"props": 1, "with": 2.0, "without": 0.0},
    }
    assert "1 of 50 player games" in draw_adjustment("corners", games, stats)
    assert "for WR/TE receptions, so we recommend switching back" in draw_adjustment("corners", 50, stats)
    assert compare_adjustments(log, plain.assign(status=REMOVED), None, results)["corners"] == (0, {})
    assert compare_adjustments(log, None, None, results)["corners"] == (0, {})
    assert "No finished games" in draw_adjustment("corners", 0, {})
    assert ACTIVE == log["status"].iloc[0]
