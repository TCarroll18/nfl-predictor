"""Tests for the QB ratings. All but the last use made-up games."""

import pandas as pd
import pytest

from src.data import load_games
from src.qb import (
    FIRST_HISTORY_SEASON,
    QbSettings,
    find_starting_value,
    list_starts,
    load_qb_plays,
    run_qb_ratings,
    summarize_qb_games,
)

# Example values for testing only, not the tuned settings.
SETTINGS = QbSettings(prior_dropbacks=100, half_life_games=16, team_update_weight=0.1)
STARTING_VALUE = -0.1
QB_COLUMNS = ["home_qb_rating", "away_qb_rating", "home_qb_change", "away_qb_change"]


def make_games():
    """Team A changes QB in the offseason. Team B always starts the same one."""
    games = pd.DataFrame(
        {
            "game_id": ["g0", "g1", "g2", "g3"],
            "season": [2016, 2016, 2017, 2017],
            "kickoff": pd.to_datetime(
                ["2016-09-11", "2016-09-18", "2017-09-10", "2017-09-17"]
            ),
            "home_team": "A",
            "away_team": "B",
            "home_qb_id": ["star", "star", "rookie", "rookie"],
            "away_qb_id": "steady",
        }
    )
    return games.assign(home_qb_name=games["home_qb_id"], away_qb_name="steady")


def make_qb_games():
    """The star plays well. Everyone else is exactly at the starting value."""
    rows = []
    for game in make_games().itertuples():
        home_epa = 12.0 if game.home_qb_id == "star" else -4.0
        rows.append((game.game_id, game.season, game.home_qb_id, 40, home_epa))
        rows.append((game.game_id, game.season, "steady", 40, -4.0))
    columns = ["game_id", "season", "qb_id", "dropbacks", "epa"]
    return pd.DataFrame(rows, columns=columns)


def rate(qb_games):
    rated, _ = run_qb_ratings(make_games(), qb_games, STARTING_VALUE, SETTINGS)
    return rated


def test_no_data_leakage():
    """How a QB plays must not affect that game's ratings or any earlier ones."""
    changed = make_qb_games()
    changed.loc[changed["game_id"] == "g2", "epa"] += 50
    before, after = rate(make_qb_games())[QB_COLUMNS], rate(changed)[QB_COLUMNS]
    pd.testing.assert_frame_equal(before[:3], after[:3])
    assert before["home_qb_rating"][3] != after["home_qb_rating"][3]


def test_new_qb_gets_the_starting_value():
    rated = rate(make_qb_games())
    assert rated["home_qb_rating"][0] == pytest.approx(STARTING_VALUE)
    assert rated["home_qb_rating"][2] == pytest.approx(STARTING_VALUE)


def test_rating_mixes_real_and_imaginary_dropbacks():
    # 40 real dropbacks worth 12 EPA, and 100 imaginary ones worth -10.
    assert rate(make_qb_games())["home_qb_rating"][1] == pytest.approx(2 / 140)


def test_same_steady_qb_means_no_change():
    assert list(rate(make_qb_games())["away_qb_change"]) == pytest.approx([0] * 4)


def test_offseason_qb_change_counts_in_week_1():
    # Team A's average still reflects the star when the rookie takes over.
    assert rate(make_qb_games())["home_qb_change"][2] < 0


def test_epa_is_compared_with_the_previous_season():
    plays = pd.DataFrame(
        {
            "game_id": ["old", "new", "new"],
            "season": [2016, 2017, 2017],
            "pass": 1,
            "two_point_attempt": 0,
            "passer_id": "qb",
            "qb_epa": [0.05, 0.15, 0.35],
        }
    )
    summary = summarize_qb_games(plays).set_index("game_id")
    assert summary.loc["new", "dropbacks"] == 2
    assert summary.loc["new", "epa"] == pytest.approx(0.10 + 0.30)


def test_starting_value_uses_only_new_qbs():
    """A QB with 8 earlier starts, even before 2015, isn't new."""
    games = pd.DataFrame(
        {
            "game_id": [f"g{number}" for number in range(9)],
            "season": [2014] * 8 + [2015],
            "kickoff": pd.date_range("2014-09-01", periods=9, freq="7D"),
            "home_qb_id": "veteran",
            "away_qb_id": [f"other{number}" for number in range(8)] + ["rookie"],
        }
    )
    games = games.assign(home_qb_name="", away_qb_name="")
    qb_games = pd.DataFrame(
        {
            "game_id": ["g8", "g8"],
            "qb_id": ["veteran", "rookie"],
            "dropbacks": [40, 40],
            "epa": [20.0, -4.0],
        }
    )
    assert find_starting_value(games, qb_games) == pytest.approx(-0.1)


def test_tom_brady_enters_2015_with_an_established_rating():
    """Uses real data, so it needs the internet and takes a few seconds."""
    games = load_games(list(range(FIRST_HISTORY_SEASON, 2016)))
    qb_games = summarize_qb_games(load_qb_plays(range(FIRST_HISTORY_SEASON, 2015)))
    rated, _ = run_qb_ratings(games, qb_games, STARTING_VALUE, SETTINGS)

    starts = list_starts(games)
    brady = starts[starts["qb_name"] == "Tom Brady"]
    first_2015_start = brady[brady["season"] == 2015].iloc[0]
    assert first_2015_start["earlier_starts"] > 100

    game = rated[rated["game_id"] == first_2015_start["game_id"]].iloc[0]
    side = "home" if game["home_qb_name"] == "Tom Brady" else "away"
    # Well above both a new QB and the average QB, which is about zero.
    assert game[f"{side}_qb_rating"] > 0.05
