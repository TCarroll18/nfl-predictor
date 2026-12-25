"""Tests for comparing our spread and total with the market's. All games are made up."""

import pandas as pd
import pytest

from src.lines import (
    COLUMNS,
    GAPS,
    add_results,
    compare_shares,
    count_movement,
    count_results,
    find_gap,
    find_movement,
    find_result,
    find_share,
    list_live_games,
    name_side,
    summarize,
)

KICKOFF = "2026-12-27T18:00:00Z"
FIRST, SECOND = "2026-12-23T19:00:00Z", "2026-12-24T19:00:00Z"
AFTER = "2026-12-27T19:00:00Z"


def make_win(logged=FIRST, game="g1"):
    return {"logged_at_utc": logged, "kickoff_utc": KICKOFF, "game_id": game}


def make_saved(win_logged=FIRST, game="g1", **changes):
    return {
        "logged_at_utc": win_logged, "win_logged_at_utc": win_logged,
        "kickoff_utc": KICKOFF, "game_id": game, "home_margin": 5.0, "total": 47.0,
        "total_used": "model", "market_spread_line": 3.0, "market_total_line": 44.0,
    } | changes  # fmt: skip


def list_games(wins, saved, scores=None, final_lines=None):
    """The default final score is the home team winning 24-20."""
    games = list_live_games(
        pd.DataFrame(wins), pd.DataFrame(saved), scores or {"g1": (20, 24)}, final_lines or {}
    )
    return {(row["game_id"], row["what"]): row for row in games.to_dict("records")}


@pytest.mark.parametrize(
    "ours, line, actual, result",
    [
        (5, 3, 4, "win"),  # we liked the home side more, and it did better than the line
        (5, 3, 2, "loss"),
        (1, 3, 2, "win"),
        (1, 3, 4, "loss"),
        (-5, -3, -4, "win"),  # the same with the away team favored
        (-5, -3, 1, "loss"),
        (2, -3, -1, "win"),  # we picked the underdog, who lost by less than the line
        (5, 3, 3, "push"),
        (1, 3, 3, "push"),
        (3, 3, 10, ""),  # our number is on the line, so it has no side
        (5, None, 4, ""),
        (5, float("nan"), 4, ""),
    ],
)
def test_result_against_the_line(ours, line, actual, result):
    assert find_result(ours, line, actual) == result


@pytest.mark.parametrize(
    "ours, line, final, movement",
    [
        (5, 3, 3.5, "toward"),
        (5, 3, 2.5, "away"),
        (1, 3, 2.5, "toward"),
        (5, 3, 7, "toward"),  # past our number is still toward it
        (2, -1, 1, "toward"),  # the favorite changed
        (5, 3, 3, "unchanged"),
        (5, 3, None, ""),
        (5, None, 3, ""),
        (3, 3, 4, ""),
    ],
)
def test_line_movement(ours, line, final, movement):
    assert find_movement(ours, line, final) == movement


@pytest.mark.parametrize(
    "ours, line, gap",
    [(4.99, 3, 0), (5, 3, 1), (1, 3, 1), (7, 3, 1), (7.01, 3, 2), (-2, 3, 2), (2.3, 0.3, 1)],
)
def test_gap_groups(ours, line, gap):
    assert find_gap(ours, line) == GAPS[gap]


def test_a_missing_line_has_no_gap_group():
    assert find_gap(5, None) == ""


def test_a_finished_game_gets_a_spread_and_a_total():
    games = list_games([make_win()], [make_saved()], final_lines={"g1": (4.0, 43.0)})
    spread, total = games["g1", "spread"], games["g1", "total"]
    assert (spread["actual"], spread["result"], spread["movement"]) == (4, "win", "toward")
    assert (total["actual"], total["result"], total["movement"]) == (44, "push", "away")


def test_only_the_last_prediction_before_kickoff_counts():
    wins = [make_win(FIRST), make_win(SECOND), make_win(AFTER)]
    saved = [
        make_saved(FIRST),
        make_saved(SECOND, home_margin=1.0, market_spread_line=6.0),
        make_saved(AFTER, home_margin=9.0, market_spread_line=9.5),
    ]
    spread = list_games(wins, saved)["g1", "spread"]
    assert (spread["ours"], spread["line"]) == (1.0, 6.0)


def test_an_earlier_spread_never_stands_in_for_the_last_prediction():
    assert list_games([make_win(FIRST), make_win(SECOND)], [make_saved(FIRST)]) == {}


def test_unfinished_games_are_left_out():
    assert list_games([make_win()], [make_saved()], scores={"other": (1, 2)}) == {}


def test_a_line_added_later_is_never_used():
    saved = make_saved(market_spread_line=None)
    games = list_games([make_win()], [saved], final_lines={"g1": (3.0, 44.0)})
    spread = games["g1", "spread"]
    assert (spread["result"], spread["movement"], spread["gap"]) == ("", "", "")
    assert games["g1", "total"]["result"] == "push"  # the total had a line


def test_a_tied_game_still_counts_for_the_spread_and_total():
    games = list_games([make_win()], [make_saved()], scores={"g1": (20, 20)})
    assert (games["g1", "spread"]["actual"], games["g1", "spread"]["result"]) == (0, "loss")
    assert (games["g1", "total"]["actual"], games["g1", "total"]["result"]) == (40, "loss")


def test_a_tied_game_with_an_even_line_is_a_push():
    saved = make_saved(market_spread_line=0.0)
    assert list_games([make_win()], [saved], {"g1": (20, 20)})["g1", "spread"]["result"] == "push"


def test_overtime_points_count():
    # 20-20 after four quarters, then the home team scored a touchdown.
    games = list_games([make_win()], [make_saved()], scores={"g1": (20, 26)})
    assert (games["g1", "spread"]["actual"], games["g1", "total"]["actual"]) == (6, 46)
    assert games["g1", "total"]["result"] == "win"


def test_a_total_borrowed_from_the_market_is_not_ours():
    games = list_games([make_win()], [make_saved(total_used="market")])
    assert list(games) == [("g1", "spread")]


def make_games(*rows):
    rows = [("g", "spread", *row) for row in rows]
    return add_results(pd.DataFrame(rows, columns=COLUMNS))


def test_summary():
    games = make_games(
        (5, 3, 4, 4),  # win, toward, gap of 2
        (4, 3, 2, 2),  # loss, away, gap of 1
        (8, 3, 3, 3),  # push, unchanged, gap of 5
        (5, None, 50, 3),  # no line, so it is left out of everything
    )
    summary = summarize(games)
    assert summary["miss"] == {"games": 3, "ours": 8 / 3, "market": 2 / 3}
    record = summary["record"]
    assert (record["wins"], record["losses"], record["pushes"]) == (1, 1, 1)
    assert (record["games"], record["rate"]) == (2, 0.5)
    assert [summary["by_gap"][gap]["games"] for gap in GAPS] == [1, 1, 0]
    assert summary["by_gap"][GAPS[2]]["pushes"] == 1
    movement = summary["movement"]
    assert (movement["toward"], movement["away"], movement["unchanged"]) == (1, 1, 1)
    assert movement["games"] == 2


def test_no_games_gives_no_percentage():
    summary = summarize(make_games())
    assert summary["miss"] == {"games": 0, "ours": None, "market": None}
    assert summary["record"]["rate"] is None and summary["record"]["too_early"]
    only_pushes = make_games((5, 3, 3, 3))
    assert count_results(only_pushes)["rate"] is None
    assert count_movement(only_pushes)["rate"] is None


def test_strong_and_toss_up_are_compared_with_a_range():
    difference = compare_shares(find_share(56, 14), find_share(48, 32))
    # The worked example in Newcombe's 1998 paper: 0.20, from 0.0524 to 0.3339.
    assert difference["gap"] == pytest.approx(0.2)
    assert (difference["low"], difference["high"]) == pytest.approx((0.0524, 0.3339), abs=0.0002)
    assert difference["too_early"]  # both groups need 100 games
    assert not compare_shares(find_share(60, 40), find_share(50, 50))["too_early"]
    assert compare_shares(find_share(0, 0), find_share(5, 5)) is None


def test_too_early_until_100_decided_games():
    assert find_share(50, 49)["too_early"]
    share = find_share(50, 50)
    assert not share["too_early"]
    assert (share["low"], share["high"]) == pytest.approx((0.404, 0.596), abs=0.001)


@pytest.mark.parametrize(
    "ours, line, expected",
    [
        (-5.0, -6.5, "Bees +6.5"),  # the Ants are favored, by less than the market says
        (-8.0, -6.5, "Ants −6.5"),
        (5.0, 3.5, "Bees −3.5"),
        (2.0, 3.5, "Ants +3.5"),
        (-1.0, 3.5, "Ants +3.5"),  # we pick the other team
        (2.0, 0.0, "Bees even"),
        (-2.0, 0.0, "Ants even"),
        (3.5, 3.5, ""),
        (3.5, None, ""),
    ],
)
def test_our_side_of_the_spread(ours, line, expected):
    assert name_side("spread", ours, line, "Bees", "Ants") == expected


def test_our_side_of_the_total():
    assert name_side("total", 46.3, 47.5, "Bees", "Ants") == "Under 47.5"
    assert name_side("total", 46.3, 44.0, "Bees", "Ants") == "Over 44"
    assert name_side("total", 44.0, 44.0, "Bees", "Ants") == ""


@pytest.mark.parametrize("ours", [-9.0, -3.0, 0.0, 2.5, 8.0])
@pytest.mark.parametrize("line", [-6.5, -3.0, 0.0, 3.5])
@pytest.mark.parametrize("actual", [-10, -3, 0, 4, 21])
def test_the_side_named_is_the_side_graded(ours, line, actual):
    side = name_side("spread", ours, line, "Bees", "Ants")
    result = find_result(ours, line, actual)
    if not side:
        assert result == ""
        return
    team, points = side.split()
    handicap = 0 if points == "even" else float(points.replace("−", "-"))
    covered = (actual if team == "Bees" else -actual) + handicap
    assert result == ("push" if covered == 0 else "win" if covered > 0 else "loss")
