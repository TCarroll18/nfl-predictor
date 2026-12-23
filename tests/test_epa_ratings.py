"""Tests for the running EPA ratings. They use made-up games."""

import numpy as np
import pandas as pd
import pytest

from src.epa import EpaSettings, reset_to_average, run_epa_ratings, updated_rating

# Example values for testing only, not the tuned settings.
SETTINGS = EpaSettings(update_weight=0.1, season_reset=0.25, adjust_for_opponent=True)


def make_games():
    """Games 0 and 1 kick off together. Game 4 starts a new season."""
    return pd.DataFrame(
        {
            "game_id": ["g0", "g1", "g2", "g3", "g4"],
            "season": [2016, 2016, 2016, 2016, 2017],
            "kickoff": pd.to_datetime(
                ["2016-09-11", "2016-09-11", "2016-09-18", "2016-09-25", "2017-09-10"]
            ),
            "home_team": ["A", "C", "A", "B", "A"],
            "away_team": ["B", "D", "C", "D", "D"],
        }
    )


def make_summary():
    """Offense numbers for both teams in every game."""
    rows = []
    for number, game in enumerate(make_games().itertuples()):
        for team, epa in [(game.home_team, 0.2), (game.away_team, -0.1)]:
            epa = epa + 0.01 * number
            rows.append((game.game_id, team, epa, epa + 0.05, epa - 0.05))
    columns = ["game_id", "team", "off_epa", "off_pass_epa", "off_rush_epa"]
    return pd.DataFrame(rows, columns=columns)


def get_ratings(summary, settings=SETTINGS):
    return run_epa_ratings(make_games(), summary, settings).filter(like="_rating")


@pytest.mark.parametrize("adjust", [True, False])
def test_no_data_leakage(adjust):
    """Changing a game must not affect its own ratings or any earlier ones."""
    settings = EpaSettings(0.1, 0.25, adjust)
    changed = make_summary()
    changed.loc[changed["game_id"] == "g2", "off_epa"] += 5

    before = get_ratings(make_summary(), settings)
    after = get_ratings(changed, settings)

    # Games 0 to 2: the changed game and everything before it.
    pd.testing.assert_frame_equal(before[:3], after[:3])
    # Game 4 is A's next game, so A's ratings should change.
    assert before["home_off_epa_rating"][4] != after["home_off_epa_rating"][4]


def test_games_at_the_same_time_do_not_affect_each_other():
    changed = make_summary()
    changed.loc[changed["game_id"] == "g0", "off_epa"] += 5
    before = get_ratings(make_summary())
    after = get_ratings(changed)
    pd.testing.assert_series_equal(before.loc[1], after.loc[1])


def test_rating_moves_part_way_to_the_latest_game():
    settings = EpaSettings(0.1, 0.25, adjust_for_opponent=False)
    # A tenth of the way from 0.10 to 0.30.
    assert updated_rating(0.10, 0.30, -0.05, 0.0, settings) == pytest.approx(0.12)


def test_good_games_against_good_defenses_count_more():
    # The defense allows 0.05 less than average, so 0.30 counts as 0.35.
    assert updated_rating(0.10, 0.30, -0.05, 0.0, SETTINGS) == pytest.approx(0.125)


def test_season_reset_moves_teams_toward_the_average():
    ratings = {"A": np.array([0.3, 0.3, 0.3]), "B": np.array([0.1, 0.1, 0.1])}
    moved, average = reset_to_average(ratings, 0.5)
    assert average == pytest.approx([0.2, 0.2, 0.2])
    assert moved["A"] == pytest.approx([0.25, 0.25, 0.25])
    assert moved["B"] == pytest.approx([0.15, 0.15, 0.15])


def test_missing_epa_is_rejected():
    summary = make_summary()
    summary.loc[0, "off_epa"] = None
    with pytest.raises(ValueError):
        get_ratings(summary)
