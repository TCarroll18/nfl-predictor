import numpy as np
import pandas as pd
import pytest

from src.prop_back_role import add_carry_share, describe_back, describe_backs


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
