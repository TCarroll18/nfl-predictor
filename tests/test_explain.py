"""Tests for the disagreement explanations, with made-up games."""

import pandas as pd
import pytest

from scripts.explain_disagreements import (
    count_wrong_starters,
    explain,
    first_dropbacks,
    is_final_week,
    playing_time_kept,
)


def test_playing_time_kept_compares_with_the_last_four_games():
    ids = [f"g{i}" for i in range(5)]
    # "star" always plays, then sits out half. "sub" is never a regular.
    snaps = pd.DataFrame(
        [(g, "A", "star", 1.0) for g in ids[:4]]
        + [(g, "A", "sub", 0.2) for g in ids]
        + [("g4", "A", "star", 0.5)],
        columns=["game_id", "team", "player_id", "share"],
    )
    kept = playing_time_kept(snaps, pd.DataFrame({"game_id": ids, "team": "A"}))
    assert list(kept.index) == [("g4", "A")]
    assert kept.iloc[0] == pytest.approx(0.5)


def test_final_week_moved_from_17_to_18_in_2021():
    games = pd.DataFrame(
        {
            "season": [2020, 2021, 2021, 2021],
            "week": [17, 17, 18, 18],
            "game_type": ["REG", "REG", "REG", "WC"],
        }
    )
    assert list(is_final_week(games)) == [True, False, True, False]


def test_wrong_starters_are_found_from_the_first_dropback():
    plays = pd.DataFrame(
        {
            "game_id": ["g"] * 3,
            "posteam": ["A", "A", "B"],
            "pass": [1, 1, 1],
            "two_point_attempt": [0, 0, 0],
            "passer_id": ["starter", "backup", "b"],
        }
    )
    first = first_dropbacks(plays, {"starter", "backup", "b"})
    games = pd.DataFrame(
        {"game_id": ["g"], "home_team": ["A"], "away_team": ["B"],
         "home_qb_id": ["backup"], "away_qb_id": ["b"]}
    )  # fmt: skip
    assert count_wrong_starters(games, first) == (2, 1)


def test_explain_only_gives_reasons_the_data_supports():
    row = {"doubted": "KC", "kept": 0.95, "unusual_below": 0.82, "wrong_starter": "", "new_qb": ""}
    assert explain(row) == "No clear reason in the data"
    assert "weak evidence" in explain({**row, "kept": 0.80})
    assert "consistent with resting" in explain({**row, "kept": 0.10})
