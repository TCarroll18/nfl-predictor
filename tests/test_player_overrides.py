"""Tests for the player statuses set by hand. Every player is made up."""

from collections import defaultdict

import pandas as pd
import pytest

from src.cards import draw_card
from src.live_props import build_live_tables  # noqa: F401  (the props read the same statuses)
from src.player_overrides import (
    COLUMNS,
    PLAYER_OVERRIDES,
    check_rows,
    load_set_by_hand,
    read_rows,
    set_statuses,
)
from tests.test_injury_report import FINISHED, LOGGED, PEOPLE, SNAPS, draw, list_missing, make_player

ROSTER = pd.DataFrame(
    [("p1", "Al Star", "BEE", "RB"), ("p2", "Bo Back", "BEE", "DL"), ("p3", "Cy Pass", "BEE", "QB"),
     ("p4", "Di Twin", "ANT", "WR"), ("p5", "Di Twin", "ANT", "CB"), ("p6", "Ed Gone", "CAT", "WR")],
    columns=["gsis_id", "full_name", "team", "position"],
)  # fmt: skip
UPCOMING = pd.DataFrame({"home_team": ["BEE"], "away_team": ["ANT"]})


def load(tmp_path, *lines, header=",".join(COLUMNS)):
    path = tmp_path / "statuses.csv"
    path.write_text("\n".join([header, *lines]) + "\n")
    return load_set_by_hand(2026, 16, UPCOMING, {"BEE", "ANT", "CAT", "DOG"}, ROSTER, path)


def test_good_rows_are_matched_by_name(tmp_path):
    good, problems = load(tmp_path, '2026,16,bee,al star,out,"Inactive, ankle"', "2026,16,BEE,Bo Back,Active,Plays")
    assert good == {"BEE": {"p1": ("Out", "Inactive, ankle"), "p2": ("Active", "Plays")}} and not problems


@pytest.mark.parametrize(
    "line, words",
    [
        ("2026,16,BEE,Al Star,Questionable,x", "must be Out or Active"),
        ("2026,16,BEE,Al Star,Out,", "reason is missing"),
        ("2026,16,BEE,Nobody Here,Out,x", "nobody on BEE"),
        ("2026,16,ANT,Di Twin,Out,x", "more than one player"),
        ("2026,16,BEE,Cy Pass,Out,x", "qb_overrides.csv"),
        ("2026,16,XYZ,Al Star,Out,x", "isn't playing"),
        ("2026,99,BEE,Al Star,Out,x", "doesn't exist"),
        ("next,16,BEE,Al Star,Out,x", "must be numbers"),
        ("2026,16,BEE,Al Star,Out,Inactive, ankle", "exactly six values"),
    ],
)
def test_a_bad_row_is_ignored_with_a_warning_and_the_good_one_still_counts(tmp_path, line, words):
    good, problems = load(tmp_path, line, "2026,16,BEE,Bo Back,Out,x")
    assert good == {"BEE": {"p2": ("Out", "x")}}
    assert len(problems) == 1 and words in problems[0] and "was ignored" in problems[0]


def test_two_rows_for_one_player_are_both_ignored(tmp_path):
    good, problems = load(tmp_path, "2026,16,BEE,Al Star,Out,x", "2026,16,BEE,Al Star,Active,x")
    assert good == {} and len(problems) == 2


def test_other_weeks_and_games_that_have_started_are_left_alone(tmp_path):
    assert load(tmp_path, "2026,15,BEE,Al Star,Out,x", "2025,16,BEE,Al Star,Out,x", "2026,16,CAT,Ed Gone,Out,x") == ({}, [])


def test_a_broken_or_missing_file_never_stops_the_update(tmp_path):
    good, problems = load(tmp_path, "x", header="who,what")
    assert good == {} and "must have exactly these columns" in problems[0]
    nothing = load_set_by_hand(2026, 16, UPCOMING, {"BEE"}, ROSTER, tmp_path / "none.csv")
    assert nothing[0] == {} and "couldn't be read" in nothing[1][0]
    broken = load_set_by_hand(2026, 16, UPCOMING, {"BEE"}, None)  # even a problem in our own code
    assert broken[0] == {}


def test_only_the_named_players_and_week_change():
    statuses = defaultdict(dict, {(2026, 16, "BEE"): {"p1": 0.3, "p2": 0.3, "p9": 1.0}, (2026, 15, "BEE"): {"p1": 0.0}})
    set_statuses(statuses, {"BEE": {"p1": ("Out", "x"), "p2": ("Active", "x")}}, 2026, 16)
    assert statuses[2026, 16, "BEE"] == {"p1": 1.0, "p2": 0.0, "p9": 1.0}
    assert statuses[2026, 15, "BEE"] == {"p1": 0.0}


def test_the_injury_report_lists_both_kinds():
    by_hand = {"star": ("Out", "Inactive, ankle"), "doubt": ("Active", "Active list")}
    found = list_missing("BEE", FINISHED, SNAPS, {"star": 1.0, "doubt": 0.0}, {"star": "Questionable"},
                         PEOPLE, 16, logged_at=LOGGED, by_hand=by_hand)  # fmt: skip
    star, doubt = found
    assert (star["status"], star["counted"], star["set_by_hand"]) == ("Out", 1.0, "Inactive, ankle")
    assert (doubt["status"], doubt["counted"], doubt["first_out_at_utc"]) == ("Active", 0.0, None)


def test_the_card_says_set_by_hand():
    card = draw([
        make_player("Al", set_by_hand="Inactive, <ankle>"),
        make_player("Bo", status="Active", counted=0.0, set_by_hand="On the active list"),
        make_player("Cy"),
    ])  # fmt: skip
    assert "out (Set by hand: Inactive, &lt;ankle&gt;)" in card
    assert "active (Set by hand: On the active list)" in card and "Not counted: he is playing" in card
    assert card.count("Set by hand") == 2
    assert draw_card  # the same drawing the site uses


def test_the_real_file_can_be_read():
    rows, problems = read_rows(PLAYER_OVERRIDES)
    assert not problems
    season_rows = [row for _, row in rows]
    assert all(set(row) == set(COLUMNS) for row in season_rows)
    assert check_rows(rows, 1999, 1, set(), set(), ROSTER) == ({}, [])
