"""Tests for the rest inputs. They use made-up games."""

import pandas as pd

from src.rest import add_rest_features


def test_rest_and_byes():
    games = pd.DataFrame(
        {
            "week": [1, 6, 7, 8, 9],
            "home_rest": [14, 14, 7, 13, 10],
            "away_rest": [7, 7, 14, 14, 7],
        }
    )
    result = add_rest_features(games)
    assert list(result["rest_gap"]) == [7, 7, -7, -1, 3]
    # Week 1 isn't a bye, two byes cancel out, and 10 days isn't a bye.
    assert list(result["bye_gap"]) == [0, 1, -1, 0, 0]
