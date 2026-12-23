"""Tests for the matchup inputs. They use made-up plays."""

import numpy as np
import pandas as pd
import pytest

from src.matchups import MATCHUPS, PLAY_COLUMNS, run_matchups, summarize_matchups


def make_plays():
    """One team's plays in a baseline season and in one later game."""
    columns = ["season", "pass", "rush", "sack", "qb_hit", "qb_scramble", "success"]
    rows = [
        # The 2015 averages: 50% pressure, 50% run success, 100% throw success.
        (2015, 1, 0, 1, 0, 0, 0),
        (2015, 1, 0, 0, 0, 0, 1),
        (2015, 0, 1, 0, 0, 0, 1),
        (2015, 0, 1, 0, 0, 0, 0),
        # 2016: four dropbacks, of which one is a sack and one a scramble.
        (2016, 1, 0, 1, 1, 0, 0),
        (2016, 1, 0, 0, 0, 1, 1),
        (2016, 1, 0, 0, 1, 0, 1),
        (2016, 1, 0, 0, 0, 0, 0),
        (2016, 0, 1, 0, 0, 0, 1),
    ]
    plays = pd.DataFrame(rows, columns=columns)
    return plays.assign(
        game_id=plays["season"].astype(str), posteam="A", defteam="B", two_point_attempt=0
    )


def make_games():
    return pd.DataFrame(
        {
            "game_id": ["g0", "g1", "g2"],
            "season": 2016,
            "kickoff": pd.date_range("2016-09-11", periods=3, freq="7D"),
            "home_team": "A",
            "away_team": "B",
        }
    )


def make_summary():
    """Team A is pressured more and succeeds less than team B."""
    rows = []
    for game_id in ["g0", "g1", "g2"]:
        rows.append((game_id, "A", 0.1, -0.1, -0.1))
        rows.append((game_id, "B", -0.1, 0.1, 0.1))
    columns = ["game_id", "team"] + [f"off_{kind}" for kind in MATCHUPS]
    return pd.DataFrame(rows, columns=columns)


def test_no_betting_columns_are_loaded():
    for column in PLAY_COLUMNS:
        for word in ["vegas", "spread", "moneyline", "odds", "total_line"]:
            assert word not in column


def test_summary_counts_the_right_plays():
    row = summarize_matchups(make_plays()).set_index("game_id").loc["2016"]
    assert row["off_pressure"] == pytest.approx(2 / 4 - 0.5)
    assert row["off_run_success"] == pytest.approx(1.0 - 0.5)
    # Only the last two dropbacks were throws, and one of them worked.
    assert row["off_throw_success"] == pytest.approx(0.5 - 1.0)


def test_no_data_leakage():
    """A game must not affect its own inputs or earlier ones."""
    changed = make_summary()
    changed.loc[changed["game_id"] == "g1", "off_pressure"] += 1.5 * np.array([1, 0])
    before = run_matchups(make_games(), make_summary(), 0.15)
    after = run_matchups(make_games(), changed, 0.15)
    pd.testing.assert_frame_equal(before[:2], after[:2])
    assert before["matchup_pressure"][2] != after["matchup_pressure"][2]


def test_directions():
    inputs = run_matchups(make_games(), make_summary(), 0.15)
    assert (inputs.loc[0] == 0).all()  # nothing is known before the first game
    assert inputs["matchup_pressure"][2] > 0  # the home QB expects more pressure
    assert inputs["matchup_run_success"][2] < 0
    assert inputs["matchup_throw_success"][2] < 0
