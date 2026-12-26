import pandas as pd
import pytest

from src.injury_total import MISSING_DEFENSE, MISSING_OFFENSE, count_missing, run_missing

WR, CB = "receivers", "secondary"


def test_a_new_absence_counts_his_full_usual_share():
    recent = [{"a": (WR, 0.8)}, {"a": (WR, 0.6), "b": (CB, 0.3)}]
    found = count_missing(recent, {"a": 1.0, "b": 0.3})
    assert found[MISSING_OFFENSE] == pytest.approx(0.7)  # the average of the games he played
    assert found[MISSING_DEFENSE] == pytest.approx(0.09)  # below half the snaps still counts


def test_an_absence_fades_with_each_game_missed():
    recent = [{"a": (WR, 1.0)}, {"b": (CB, 1.0)}, {"b": (CB, 1.0)}]
    assert count_missing(recent, {"a": 1.0})[MISSING_OFFENSE] == pytest.approx(0.85**2)


def test_a_player_who_can_play_or_has_left_counts_as_nothing():
    recent = [{"a": (WR, 1.0), "gone": (CB, 1.0)}]
    assert count_missing(recent, {"a": 0.0}) == {MISSING_OFFENSE: 0, MISSING_DEFENSE: 0}
    assert count_missing([], {"a": 1.0}) == {MISSING_OFFENSE: 0, MISSING_DEFENSE: 0}


def make_games():
    return pd.DataFrame(
        {
            "game_id": ["g1", "g2"], "season": [2020, 2020], "week": [1, 2],
            "home_team": ["A", "B"], "away_team": ["B", "A"],
            "kickoff": pd.to_datetime(["2020-09-13 13:00", "2020-09-20 13:00"]),
        }
    )  # fmt: skip


def test_both_teams_are_added_up_and_a_game_never_uses_its_own_snaps():
    snaps = pd.DataFrame(
        [["g1", "A", "a", WR, 1.0], ["g1", "B", "b", WR, 0.5], ["g2", "A", "new", WR, 1.0]],
        columns=["game_id", "team", "player_id", "group", "share"],
    )
    statuses = {
        (2020, 1, "A"): {"a": 1.0},
        (2020, 2, "A"): {"a": 1.0, "new": 1.0},
        (2020, 2, "B"): {"b": 1.0},
    }
    found = run_missing(make_games(), snaps, statuses)[MISSING_OFFENSE]
    assert found["g1"] == 0  # no earlier game to know anyone from
    assert found["g2"] == pytest.approx(1.5)


def test_games_must_be_in_order():
    with pytest.raises(ValueError):
        run_missing(make_games().iloc[::-1], pd.DataFrame(), {})
