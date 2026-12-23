"""Tests for the stage 3 rules. They use made-up games."""

import pandas as pd
import pytest

from scripts.tune_stage3 import QB_OPTIONS, REST_OPTIONS, passes, reject_test_seasons
from src.qb import label_qb_changes

ELO = {2018: 0.64, 2019: 0.63, 2020: 0.62, 2021: 0.65, 2022: 0.64}
ELO_EPA = {2018: 0.63, 2019: 0.64, 2020: 0.63, 2021: 0.66, 2022: 0.62}


def test_there_are_22_candidates():
    qb_versions = 1
    for values in QB_OPTIONS.values():
        qb_versions *= len(values)
    assert 2 * (qb_versions + len(REST_OPTIONS)) == 22


def test_a_model_must_beat_both_earlier_models_in_the_same_season():
    # Better than both in 2018, 2019 and 2020.
    three_wins = {2018: 0.62, 2019: 0.62, 2020: 0.61, 2021: 0.67, 2022: 0.65}
    assert passes(0.633, three_wins, ELO, 0.634, ELO_EPA) == (True, 3)
    # In 2018 this beats Elo but not Elo + EPA, so it doesn't count.
    two_wins = {**three_wins, 2018: 0.635}
    assert passes(0.633, two_wins, ELO, 0.634, ELO_EPA) == (False, 2)
    # Three wins aren't enough without a better average.
    assert passes(0.635, three_wins, ELO, 0.634, ELO_EPA) == (False, 3)


def test_tuning_rejects_test_seasons():
    with pytest.raises(ValueError):
        reject_test_seasons(pd.DataFrame({"season": [2022, 2023]}))


def test_qb_change_labels():
    games = pd.DataFrame(
        {
            "game_id": ["g0", "g1", "g2", "g3", "g4"],
            "season": [2016, 2016, 2017, 2017, 2017],
            "kickoff": pd.date_range("2016-09-01", periods=5, freq="100D"),
            "home_team": "A",
            "away_team": "B",
            "home_qb_id": ["old", "old", "old", "new", "new"],
            "away_qb_id": "steady",
        }
    )
    labels = list(label_qb_changes(games))
    # g2: same QB as last season. g3: a new starter during the season.
    # g4: he keeps the job, but wasn't the main QB last season.
    assert labels[2:] == ["no change", "in-season", "offseason"]
