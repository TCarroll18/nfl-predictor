"""Tests for the top receiver adjustment. Every player here is made up."""

import pandas as pd
import pytest

from src.top_receiver import find_top_receivers_out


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
