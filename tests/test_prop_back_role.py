import json

import numpy as np
import pandas as pd
import pytest

from scripts import predict_props
from src.prop_back_role import (
    INPUTS,
    add_back_scores,
    add_carry_share,
    back_score,
    describe_back,
    describe_backs,
)
from views import common


def game(carries, pct=0.5, snaps=30, part=0.4, injured=False):
    return {"carries": carries, "rushing_yards": carries * 4, "offense_snaps": snaps,
            "offense_pct": pct, "part_carries": part, "injured": injured}  # fmt: skip


def test_recent_games_are_averaged():
    row = describe_back([game(2, part=0.1), game(4, part=0.2), game(6, part=0.3), game(12, part=0.6)])
    assert row["share_1"] == 0.6
    assert row["share_3"] == pytest.approx(1.1 / 3)
    assert row["share_8"] == pytest.approx(0.3)
    assert row["carries_per_snap"] == pytest.approx(24 / 120)
    assert row["recent_yards"] == 24
    assert row["enough_games"] and row["usual_carries"] == 6


def test_a_last_game_he_left_injured_is_left_out():
    row = describe_back([game(10, part=0.5), game(1, pct=0.1, part=0.05, injured=True)])
    assert row["left_injured"] and row["share_1"] == 0.5


def test_a_game_without_snap_counts_is_skipped_for_snaps():
    row = describe_back([game(10), game(5, pct=np.nan, snaps=np.nan)])
    assert np.isnan(row["snaps_1"]) and row["snaps_8"] == 0.5
    assert row["carries_per_snap"] == pytest.approx(10 / 30)


def test_only_earlier_games_count():
    games = pd.DataFrame({"game_id": ["g1", "g2"], "home_team": "ATL", "away_team": "TB"})
    roles = pd.DataFrame([{"game_id": g, "team": "ATL", "player_id": "a"} | game(c) for g, c in [("g1", 5), ("g2", 25)]])
    wanted = {("g1", "ATL"): ["a"], ("g2", "ATL"): ["a"]}
    found = describe_backs(games, add_carry_share(roles), wanted)
    assert np.isnan(found.loc[("g1", "a"), "usual_carries"])
    assert found.loc[("g2", "a"), "usual_carries"] == 5
    assert found.loc[("g2", "a"), "share_1"] == 1  # his team's only carries


def test_the_live_score_is_the_same_as_the_backtests():
    """The receivers' score already uses some of the same column names."""
    games = pd.DataFrame({"game_id": ["g1", "g2"], "home_team": "ATL", "away_team": "TB"})
    past = [{"game_id": "g1", "team": "ATL", "player_id": "a"} | game(15), {"game_id": "g1", "team": "ATL", "player_id": "b"} | game(5)]
    model = json.loads(predict_props.STAGE23.read_text())["back_score"]
    table = pd.DataFrame({"game_id": "g2", "team": "ATL", "player_id": ["a", "b", "w"], "position": ["RB", "RB", "WR"],
                          "young": 0.0, "team_carries": 25.0, "share_1": 0.1, "left_injured": False})  # fmt: skip
    live = add_back_scores({0.3: table}, games, pd.DataFrame(past), model)[0.3]
    assert live["share_1"].tolist() == [0.1] * 3  # the receivers' columns are left alone
    assert live["back_role"].iloc[0] > live["back_role"].iloc[1]
    assert np.isnan(live["back_role"].iloc[2]) and live["left_injured"].dtype == bool
    rows = describe_backs(games, add_carry_share(pd.DataFrame(past)), {("g2", "ATL"): ["a"]})
    expected = back_score(rows.assign(young=0.0, team_usual=25.0), model).iloc[0]
    assert live["back_role"].iloc[0] == pytest.approx(expected)


def test_the_frozen_version_is_the_one_that_passed():
    frozen = json.loads(predict_props.STAGE23.read_text())
    results = json.loads((common.FOLDER / "outputs/stage23_results.json").read_text())
    assert results["passed"] and all(results["rule"].values())
    assert frozen["version"] == "props-v5" and set(frozen["models"]) == {"rushing_yards"}
    assert frozen["models"]["rushing_yards"]["extra"] == [["share", "back_role"]]
    assert set(frozen["back_score"]["inputs"]) == set(INPUTS)
