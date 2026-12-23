"""Tests for the Elo model. They use made-up games, so no download is needed."""

import pandas as pd
import pytest

from src.elo import EloSettings, rating_change, reset_ratings, run_elo, win_probability

# Example values for testing only, not the tuned settings.
SETTINGS = EloSettings(k=20, home_advantage=30, use_margin=True, season_reset=0.25)


def make_games():
    """Six games between four teams, across two seasons."""
    return pd.DataFrame(
        {
            "season": [2016, 2016, 2016, 2016, 2017, 2017],
            "kickoff": pd.to_datetime(
                ["2016-09-11", "2016-09-12", "2016-09-18",
                 "2016-09-19", "2017-09-10", "2017-09-11"]
            ),
            "home_team": ["A", "C", "A", "B", "A", "D"],
            "away_team": ["B", "D", "C", "D", "D", "B"],
            "home_score": [24, 10, 30, 20, 17, 21],
            "away_score": [17, 13, 14, 20, 27, 28],
            "neutral_site": [False, False, False, False, False, True],
        }
    )


def test_no_data_leakage():
    """Changing a score must not affect that prediction or any earlier one."""
    games = make_games()
    changed = games.copy()
    changed.loc[2, ["home_score", "away_score"]] = [0, 50]  # A now loses to C

    before = run_elo(games, SETTINGS)["home_win_prob"]
    after = run_elo(changed, SETTINGS)["home_win_prob"]

    # Games 0 to 2: the changed game and everything before it.
    assert list(before[:3]) == list(after[:3])
    # Game 4 is A's next game, so its prediction should change.
    assert before[4] != after[4]


def test_unsorted_games_are_rejected():
    with pytest.raises(ValueError):
        run_elo(make_games().iloc[::-1], SETTINGS)


def test_win_probability():
    assert win_probability(0) == 0.5
    assert win_probability(100) == pytest.approx(0.64, abs=0.001)


def test_home_advantage_is_only_used_at_home_sites():
    games = make_games().head(1)
    at_home = run_elo(games, SETTINGS)
    neutral = run_elo(games.assign(neutral_site=True), SETTINGS)
    assert at_home["home_win_prob"][0] > 0.5
    assert neutral["home_win_prob"][0] == 0.5


def test_points_gained_equal_points_lost():
    # A beats B in game 0, and both play again later that season.
    results = run_elo(make_games(), SETTINGS)
    a_gain = results["home_rating"][2] - 1500
    b_loss = 1500 - results["home_rating"][3]
    assert a_gain > 0
    assert a_gain == pytest.approx(b_loss)


def test_tie_moves_ratings_like_a_one_point_margin():
    # The home team was favored by 100 points, so a tie should cost it points.
    change = rating_change(20, 20, home_gap=100, settings=SETTINGS)
    # K x log(1 + 1) x (half a win - expected 0.640)
    assert change == pytest.approx(20 * 0.6931 * (0.5 - 0.6401), abs=0.01)
    assert change < 0


def test_bigger_wins_count_more_but_with_diminishing_returns():
    by_7 = rating_change(7, 0, home_gap=0, settings=SETTINGS)
    by_14 = rating_change(14, 0, home_gap=0, settings=SETTINGS)
    assert by_7 < by_14 < 2 * by_7


def test_season_reset_moves_ratings_part_way_to_1500():
    assert reset_ratings({"A": 1600, "B": 1400}, 0.25) == {"A": 1575, "B": 1425}
