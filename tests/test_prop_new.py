"""Tests for the stage 19 props. Every player is made up. No internet."""

import numpy as np
import pandas as pd
import pytest

from src.prop_models import Settings
from src.prop_new import (
    PARTS,
    QB_RUSHING,
    STATS,
    add_qb_history,
    add_snaps,
    add_up_parts,
    describe_starts,
    fit_qb,
    list_starts,
    own_record,
    project_qb,
    rate_opponents,
    split_runs,
)

DAYS = pd.to_datetime(["2020-09-13", "2020-09-20", "2020-09-27", "2021-09-12"])
GAMES = pd.DataFrame(
    {"game_id": ["g1", "g2", "g3", "g4"], "season": [2020, 2020, 2020, 2021], "kickoff": DAYS,
     "home_team": ["A", "B", "A", "A"], "away_team": ["B", "A", "B", "B"]}
)  # fmt: skip
QBS = {(game, team): {"A": "qa", "B": "qb"}[team] for game in GAMES["game_id"] for team in "AB"}


def play(game, player, yards, kneel=0, scramble=0, two=0):
    return {"game_id": game, "posteam": "A", "rusher_player_id": player, "yards_gained": yards,
            "qb_kneel": kneel, "qb_scramble": scramble, "two_point_attempt": two}  # fmt: skip


RUNS = split_runs(
    pd.DataFrame(
        [play("g1", "qa", 5), play("g1", "qa", 3), play("g1", "qa", 12, scramble=1),
         play("g1", "qa", -1, kneel=1), play("g1", "qa", 2, two=1), play("g2", "qa", 20, scramble=1),
         play("g1", None, 9)]
    )
)  # fmt: skip


def test_runs_are_split_and_two_point_tries_dont_count():
    row = RUNS.loc[("g1", "qa")]
    assert [row[f"runs_{p}"] for p in PARTS] == [2, 1, 1]
    assert [row[f"yards_{p}"] for p in PARTS] == [8, 12, -1]  # kneel-downs lose yards, and count


def test_a_start_without_a_run_counts_as_zeros():
    starts = list_starts(GAMES, QBS, RUNS)
    assert len(starts) == 8
    assert starts[starts["player_id"] == "qb"]["runs_designed"].eq(0).all()


def test_his_record_fades_and_only_uses_earlier_games():
    starts = list_starts(GAMES, QBS, RUNS)
    rows = pd.DataFrame(
        {"game_id": ["g1", "g2", "g3"], "player_id": "qa", "opponent": "B", "kickoff": DAYS[:3]}
    )
    found = add_qb_history(rows, GAMES, starts, 0.5)
    assert list(found["faded_starts"]) == [0, 1, 1.5]
    assert list(found["faded_runs_scramble"]) == [0, 1, 1.5]
    assert list(found["faded_yards_scramble"]) == [0, 12, 26]
    assert np.isnan(found["last8_starts"][0]) and list(found["last8_starts"][1:]) == [19, 19.5]


def test_a_new_qb_starts_as_the_average_one():
    rows = pd.DataFrame({"faded_starts": [0.0, 4.0], "faded_runs_designed": [0.0, 20.0],
                         "faded_yards_designed": [0.0, 160.0]})  # fmt: skip
    model = {"pull": 4, "averages": {"designed": {"runs": 1.0, "yards": 4.0}}}
    number, each = own_record(rows, "designed", model)
    assert list(number) == [1, 3]  # halfway between 5 and 1
    assert each[0] == 4 and each[1] == pytest.approx((160 + 40 * 4) / 60)


def test_opponents_are_rated_before_the_game_and_reset_each_season():
    starts = list_starts(GAMES, QBS, RUNS)
    allows = rate_opponents(GAMES, starts)
    assert allows["g1", "B"] is None  # nothing is known yet
    assert allows["g2", "B"] == 20 and allows["g3", "B"] == 20
    league = np.mean([20, 0, 20, 0, 0, 0])
    after = 20 + 0.1 * (0 - 20)
    assert allows["g4", "B"] == pytest.approx(after + (league - after) / 3)


def test_snaps_come_from_games_he_played_before():
    shares = pd.DataFrame(
        {"snap_share": [0.2, 0.4, 0.9]},
        index=pd.MultiIndex.from_tuples([("g1", "r"), ("g2", "r"), ("g3", "r")], names=["game_id", "player_id"]),
    )
    rows = pd.DataFrame({"player_id": ["r", "r", "new"], "kickoff": [DAYS[2], DAYS[3], DAYS[3]]})
    found = add_snaps(rows, shares, dict(zip(GAMES["game_id"], GAMES["kickoff"])))
    assert found["snap_last8"].tolist() == pytest.approx([0.3, 0.5, 0.0])


def make_rows(count=400):
    random = np.random.default_rng(1)
    fast = random.random(count)
    runs = {"designed": random.poisson(4 * fast), "scramble": random.poisson(3 * fast), "kneel": random.poisson(0.7, count)}
    yards = {"designed": 4 * runs["designed"], "scramble": 7 * runs["scramble"], "kneel": -runs["kneel"]}
    table = {"position": "QB", "games": 20, "last8_attempts": 30, "our_margin": random.normal(0, 5, count),
             "our_total": 45.0, "wind": 0.0, "opponent_runs": 15.0, "faded_starts": 10.0}  # fmt: skip
    for part, usual in [("designed", 4 * fast), ("scramble", 3 * fast), ("kneel", 0.7 + 0 * fast)]:
        each = {"designed": 4, "scramble": 7, "kneel": -1}[part]
        table |= {f"faded_runs_{part}": 10 * usual, f"faded_yards_{part}": 10 * usual * each,
                  f"actual_runs_{part}": runs[part], f"actual_yards_{part}": yards[part]}  # fmt: skip
    return pd.DataFrame(table).assign(actual_rushing_yards=sum(yards.values()))


def test_the_three_parts_add_up_and_runners_are_projected_higher():
    rows = make_rows()
    model = fit_qb(rows, QB_RUSHING, Settings(0.2, 4))
    parts, projected = add_up_parts(rows, model), project_qb(rows, model)["projection"]
    assert np.allclose(parts["mean"], sum(parts[f"{p}_yards"] for p in PARTS))
    assert (parts["kneel_yards"] < 0).all()  # they take yards away, as sportsbooks count them
    fast = rows["faded_runs_designed"]
    assert projected[fast > 30].mean() > projected[fast < 10].mean() + 15
    assert (rows["actual_rushing_yards"] > projected).mean() == pytest.approx(0.5, abs=0.06)


def test_running_backs_need_two_targets_and_receivers_never_count():
    from src.prop_models import main_group

    rows = pd.DataFrame({"position": ["RB", "RB", "WR", "RB"], "games": [9, 9, 9, 3], "last8_targets": [2, 1.9, 8, 5]})
    for stat in STATS[:2]:
        assert main_group(rows, stat.market).tolist() == [True, False, False, False]
    assert describe_starts(pd.DataFrame(columns=["player_id", "kickoff", *RUNS.columns]), 0.2).empty


def test_the_qb_method_is_still_used_after_a_stat_is_sent_to_another_process():
    import pickle

    from src.prop_new import fit_stat, project_stat

    stat, rows = pickle.loads(pickle.dumps(STATS[2])), make_rows()
    model = fit_stat(rows, stat, Settings(0.2, 4))
    assert set(model["parts"]) == set(PARTS)
    assert "kneel_yards" in project_stat(rows, stat, model)
