"""Tests for data cleaning. They use made-up games, so no download is needed."""

import pandas as pd

from src.data import clean_games


def make_schedule():
    """Three games, deliberately out of order. The last has not been played."""
    return pd.DataFrame(
        {
            "game_id": ["later", "earlier", "unplayed"],
            "season": [2016, 2016, 2016],
            "game_type": ["REG", "REG", "REG"],
            "week": [2, 1, 3],
            "gameday": ["2016-09-18", "2016-09-11", "2016-09-25"],
            "gametime": ["13:00", "16:25", "13:00"],
            "away_team": ["KC", "SD", "KC"],
            "away_score": [20, 17, None],
            "home_team": ["OAK", "DEN", "DEN"],
            "home_score": [24, 21, None],
            "location": ["Neutral", "Home", "Home"],
            "away_qb_id": ["qb1", "qb2", "qb1"],
            "home_qb_id": ["qb3", "qb4", "qb4"],
            "away_qb_name": ["One", "Two", "One"],
            "home_qb_name": ["Three", "Four", "Four"],
            "away_rest": [7, 7, 7],
            "home_rest": [7, 7, 7],
            "away_moneyline": [120, 150, 110],
            "home_moneyline": [-140, -170, -130],
        }
    )


def test_unplayed_games_are_dropped_and_the_rest_are_in_order():
    games = clean_games(make_schedule())
    assert list(games["game_id"]) == ["earlier", "later"]


def test_moved_teams_use_one_code():
    games = clean_games(make_schedule())
    assert list(games["away_team"]) == ["LAC", "KC"]
    assert list(games["home_team"]) == ["DEN", "LV"]


def test_neutral_sites_are_marked():
    games = clean_games(make_schedule())
    assert list(games["neutral_site"]) == [False, True]


def test_unplayed_games_can_be_kept():
    games = clean_games(make_schedule(), keep_unplayed=True)
    assert list(games["game_id"]) == ["earlier", "later", "unplayed"]
