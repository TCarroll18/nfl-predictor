"""Tests for the top receiver adjustment. Every player here is made up."""

import json

import pandas as pd
import pytest

from src.adjustments import Adjustments, find_versions, multiply
from src.corners import BOOST
from src.corners import VERSION as BOOSTED
from src.live_props import EXPANDED, MAIN
from src.prop_cards import draw_reasons
from src.prop_reasons import add_adjustments
from src.prop_record import compare_adjustments
from src.prop_record_cards import draw_adjustment
from src.top_receiver import TOP_RECEIVER, VERSION, find_top_receivers_out
from tests.test_live_props import KICKOFF, NOW, player
from tests.test_quick_picks import find, make_line, make_player, make_prop, with_props

LOCKED = json.loads(TOP_RECEIVER.read_text())
CORNERS = json.loads(BOOST.read_text())


def make_games(count=7):
    first = pd.Timestamp("2026-09-13 13:00")
    return pd.DataFrame(
        [{"game_id": f"g{week}", "season": 2026, "week": week, "home_team": "A", "away_team": "B",
          "kickoff": first + pd.Timedelta(weeks=week - 1)} for week in range(1, count + 1)]
    )  # fmt: skip


def played(name, targets, position="WR"):
    """`targets` maps a week to his targets in it."""
    return [{"game_id": f"g{week}", "team": "A", "player_id": name, "position": position, "targets": number}
            for week, number in targets.items()]  # fmt: skip


def top_out(rows, status):
    games = make_games()
    return find_top_receivers_out(games, pd.DataFrame(rows), {(2026, 7, "A"): status}, {"g7"}).get(("g7", "A"))


OTHER = played("other", dict.fromkeys(range(1, 7), 5))


@pytest.mark.parametrize(
    "targets, status, counts",
    [
        ({5: 7, 6: 7}, 1.0, True),
        ({5: 7, 6: 6}, 1.0, False),  # under 7 a game
        ({4: 9, 5: 9}, 1.0, True),  # missed the last game only
        ({3: 9, 4: 9}, 1.0, False),  # missed the last 2
        ({5: 9, 6: 9}, 0.3, False),  # Questionable
        ({5: 9, 6: 9}, 0.0, False),
        ({5: 7, 6: 6, 7: 30}, 1.0, False),  # the game itself never counts
    ],
)
def test_who_has_just_gone_out(targets, status, counts):
    assert top_out(played("star", targets) + OTHER, {"star": status, "other": 0.0}) == ("star" if counts else None)


def test_only_the_teams_top_receiver_counts():
    rows = played("star", {5: 9, 6: 9}) + played("second", {5: 8, 6: 8}, "TE")
    assert top_out(rows, {"star": 0.0, "second": 1.0}) is None
    assert top_out(rows, {"star": 1.0, "second": 1.0}) == "star"
    assert top_out(rows, {"second": 1.0}) == "second"  # the star has left the team
    assert top_out(played("back", {5: 9, 6: 9}, "RB") + OTHER, {"back": 1.0, "other": 0.0}) is None


def test_someone_out_for_weeks_no_longer_hides_the_next_one():
    rows = played("long gone", {1: 12, 2: 12}) + played("star", {5: 8, 6: 8})
    assert top_out(rows, {"long gone": 1.0, "star": 1.0}) == "star"  # not in the last 4 games
    rows = played("long gone", {1: 12, 3: 12}) + played("star", {5: 8, 6: 8})
    assert top_out(rows, {"long gone": 1.0, "star": 1.0}) is None  # he is still the top one


def test_the_locked_sizes_follow_the_rules():
    assert LOCKED["changes"] == {
        "receiving_yards": {"main": 0.039, "expanded role": 0.102},
        "receptions": {"main": 0.03, "expanded role": 0.079},
        "passing_yards": {"main": -0.021},
    }
    assert LOCKED["version"] == VERSION and LOCKED["passed_our_test"] is False
    for market, groups in LOCKED["details"].items():
        low, high = (-0.10, 0.0) if market == "passing_yards" else (0.0, 0.15)
        for name, found in groups.items():
            full = found["affected"]["ratio"] / found["others"]["ratio"] - 1
            assert LOCKED["changes"][market][name] == round(min(max(full / 2, low), high), 3)


def project_table():
    """A main and an expanded receiver, his QB and a back, all on team PHI, against HOU."""
    return pd.DataFrame([
        player("wr", market="receiving_yards", group=MAIN), player("te", market="receiving_yards", group=EXPANDED),
        player("qb", market="passing_yards"), player("rb", market="rushing_yards"),
        player("them", market="receiving_yards", team="HOU", opponent="PHI"),
    ])  # fmt: skip


def test_only_his_teammates_and_the_chosen_stats_change():
    shares = Adjustments(top=LOCKED, out={("g", "PHI"): "star"}).find_all(project_table(), MAIN)
    assert shares["top_out"].tolist() == [0.039, 0.102, -0.021, 0.0, 0.0]
    assert find_versions(shares).fillna("").tolist() == [VERSION, VERSION, VERSION, "", ""]
    off = Adjustments(top=LOCKED | {"in_use": False}, out={("g", "PHI"): "star"})
    assert not off.find_all(project_table(), MAIN).to_numpy().any()


def test_both_adjustments_are_multiplied():
    both = Adjustments(CORNERS, {("g", "HOU"): ["x", "y"]}, LOCKED, {("g", "PHI"): "star"})
    shares = both.find_all(project_table(), MAIN)
    assert multiply(shares).round(6).tolist() == [round(1.024 * 1.039, 6), round(1.024 * 1.102, 6), 0.979, 1, 1]
    assert find_versions(shares)[0] == VERSION
    alone = both.without_corners().find_all(project_table(), MAIN)
    assert not alone["corners"].any() and (alone["top_out"] == shares["top_out"]).all()
    only_corners = Adjustments(CORNERS, {("g", "HOU"): ["x", "y"]}).find_all(project_table(), MAIN)
    assert find_versions(only_corners)[0] == BOOSTED


def test_the_breakdown_shows_both_and_still_adds_up():
    reasons = {"role": 58.0, "injuries": 0.5, "script": 1.0, "opponent": 0.1, "wind": 0.0, "total": 59.6}
    found = add_adjustments(reasons, 0.024, 0.039, "receiving_yards")
    assert found["total"] == 63.4 and found["corners"] == 1.4
    assert found["corners"] + found["top_out"] + 59.6 == pytest.approx(63.4)
    page = draw_reasons(make_player(found, 63.4))
    assert "Top receiver out: +2.4 yards (+3.9%)" in page and "Opponent missing 2+ starting corners" in page
    # The total is the logged number, 250.54 less 2.1%, and not 250.5 less 2.1%.
    exact = add_adjustments(reasons | {"total": 250.5}, 0.0, -0.021, "passing_yards", 250.54)
    assert exact["total"] == 245.3 and exact["top_out"] == -5.2
    lower = add_adjustments(reasons | {"total": 250.0}, 0.0, -0.021, "passing_yards")
    assert "Top receiver out: −5.2 yards (−2.1%)" in draw_reasons(make_player(lower, 244.8))


@pytest.mark.parametrize(
    "side, unboosted, unadjusted, reasons, is_kept",
    [
        (60.0, None, 56.0, {}, True),
        (60.0, None, 55.0, {}, False),  # only the adjustment makes the gap big enough
        (60.0, 58.0, 56.0, {}, True),
        (60.0, 55.0, 56.0, {}, False),
        (60.0, None, None, {}, False),  # the number without it is missing
        (60.0, None, 56.0, {"corners_share": 0.024}, False),  # so is the one without the boost
        (40.0, None, 60.0, {}, False),  # on different sides
    ],
)  # fmt: skip
def test_it_cannot_create_a_quick_pick(side, unboosted, unadjusted, reasons, is_kept):
    saved = with_props([make_prop("a", side, version=VERSION, market="receiving_yards")],
                       [make_line("a", 50.5, market="receiving_yards")])  # fmt: skip
    for name, number in {"unboosted": unboosted, "unadjusted": unadjusted}.items():
        if number is not None:
            saved[name] = pd.DataFrame([make_prop("a", number, market="receiving_yards")])
    if reasons:
        game, his = saved["props"].iloc[0][["game_id", "player_id"]]
        full = {"role": side, "injuries": 0, "script": 0, "opponent": 0, "wind": 0, "projection": side}
        saved["prop_details"] = {game: {"receiving_yards": {his: full | reasons}}}
    assert any(row.is_prop for row in find(saved)[1]) == is_kept


def test_each_adjustment_is_graded_as_if_it_were_the_only_one():
    kind = {"market": "receiving_yards", "logged_at_utc": NOW, "kickoff_utc": KICKOFF, "version": VERSION}
    log = pd.DataFrame([player("both", 64.0, **kind), player("one", 50.0, **kind),
                        player("qb", 240.0, **kind | {"market": "passing_yards"})])  # fmt: skip
    unboosted = pd.DataFrame([player("both", 62.0, **kind)])
    unadjusted = pd.DataFrame([player("both", 60.0, **kind), player("one", 48.0, **kind),
                               player("qb", 245.0, **kind | {"market": "passing_yards"})])  # fmt: skip
    results = {"g": {"both": {"receiving_yards": 70}, "one": {"receiving_yards": 40}, "qb": {"passing_yards": 230}}}
    found = compare_adjustments(log, unboosted, unadjusted, results)
    assert found["corners"] == (1, {"receiving_yards": {"props": 1, "with": 6.0, "without": 8.0}})
    games, stats = found["top_out"]
    assert games == 3 and stats["passing_yards"] == {"props": 1, "with": 10.0, "without": 15.0}
    assert stats["receiving_yards"] == {"props": 2, "with": (8 + 10) / 2, "without": (10 + 8) / 2}
    page = draw_adjustment("top_out", games, stats)
    assert "3 of 50 player games" in page and "hasn’t passed our usual test" in page
