"""Tests for the EPA summary. They use made-up plays, so no download is needed."""

import pandas as pd
import pytest

from src.epa import PLAY_COLUMNS, summarize_epa


def make_plays():
    """One game between A and B. The last three plays need special handling."""
    rows = [
        # posteam, defteam, pass, rush, two_point_attempt, epa, wp
        ("A", "B", 1, 0, 0, 0.6, 0.50),
        ("A", "B", 0, 1, 0, 0.2, 0.60),
        ("B", "A", 1, 0, 0, -0.5, 0.40),
        ("B", "A", 0, 1, 0, 0.1, 0.35),
        ("A", "B", 1, 0, 0, 1.0, 0.98),  # lopsided
        ("A", "B", 1, 0, 1, 9.0, 0.70),  # two-point try
        ("B", "A", 0, 0, 0, 9.0, 0.30),  # a kick: neither pass nor run
    ]
    columns = ["posteam", "defteam", "pass", "rush", "two_point_attempt", "epa", "wp"]
    return pd.DataFrame(rows, columns=columns).assign(game_id="game", season=2016)


def test_no_betting_columns_are_loaded():
    betting_words = ["vegas", "spread", "moneyline", "odds", "total_line"]
    for column in PLAY_COLUMNS:
        assert not any(word in column for word in betting_words)


def test_averages_skip_kicks_and_two_point_tries():
    summary = summarize_epa(make_plays(), drop_lopsided=False).set_index("team")
    assert summary.loc["A", "off_plays"] == 3
    assert summary.loc["A", "off_epa"] == pytest.approx((0.6 + 0.2 + 1.0) / 3)
    assert summary.loc["A", "off_pass_epa"] == pytest.approx((0.6 + 1.0) / 2)
    assert summary.loc["A", "off_rush_epa"] == pytest.approx(0.2)
    assert summary.loc["B", "off_epa"] == pytest.approx((-0.5 + 0.1) / 2)


def test_lopsided_plays_can_be_dropped():
    summary = summarize_epa(make_plays(), drop_lopsided=True).set_index("team")
    assert summary.loc["A", "off_plays"] == 2
    assert summary.loc["A", "off_epa"] == pytest.approx((0.6 + 0.2) / 2)


def test_defense_allows_what_the_opponent_gained():
    summary = summarize_epa(make_plays(), drop_lopsided=False).set_index("team")
    for kind in ["plays", "epa", "pass_epa", "rush_epa"]:
        assert summary.loc["A", f"def_{kind}"] == summary.loc["B", f"off_{kind}"]
        assert summary.loc["B", f"def_{kind}"] == summary.loc["A", f"off_{kind}"]
