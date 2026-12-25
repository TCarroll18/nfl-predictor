"""Tests for stage 14. Every game and player is made up."""

import numpy as np
import pandas as pd
import pytest

from scripts import compare_prop_volume
from src.prop_models import MARKETS, Settings, fit_market, project
from src.prop_volume import (
    CHANCES,
    IDEAS,
    LESS_PULL,
    QUALITY,
    TRENDS,
    add_inputs,
    add_records,
    combine_chances,
    describe_records,
    idea_inputs,
    latest_records,
    passes_final_check,
    steadiness,
    trend,
)
from src.props import STATS, add_results
from tests.test_props import make_league, rows_for

RUSHING, RECEIVING, _, PASSING = MARKETS


def make_chances(league, seed=1):
    """Random snap shares, air yards and close carries for everyone who played."""
    random = np.random.default_rng(seed)
    table = league["player_games"].set_index(["game_id", "player_id"])[[]]
    return table.assign(
        **{name: random.uniform(0, 5, len(table)) for name in CHANCES.values()},
        snap_share=random.uniform(0.2, 1, len(table)),
    )


def make_records(league, chances):
    return describe_records(league["games"], league["player_games"], chances, league["qbs"])


def make_rows(weeks=12):
    league = make_league(weeks)
    chances = make_chances(league)
    rows = add_results(rows_for(league), league["player_games"])
    return add_records(rows, make_records(league, chances), chances)


# --- No information from the game itself, or later ---


@pytest.mark.parametrize("week", [1, 5, 12])
def test_a_game_and_later_ones_never_change_a_record(week):
    league = make_league()
    chances, stats = make_chances(league), league["player_games"].copy()
    later = stats["game_id"] >= f"2018_{week:02}"
    random = np.random.default_rng(9)
    stats.loc[later, STATS] = random.uniform(1, 50, (later.sum(), len(STATS)))
    scrambled = chances.copy()
    late = scrambled.index.get_level_values("game_id") >= f"2018_{week:02}"
    scrambled.loc[late] = random.uniform(0, 1, scrambled.loc[late].shape)
    before = make_records(league, chances)
    after = make_records(league | {"player_games": stats}, scrambled)
    games = before.index.get_level_values("game_id")
    early = games < f"2018_{week + 1:02}"  # through this week
    pd.testing.assert_frame_equal(before[early].sort_index(), after[early].sort_index())
    if week < 12:
        assert not before[~early].sort_index().equals(after[~early].sort_index())


def test_a_live_record_is_the_same_as_the_backtests():
    league = make_league()
    chances, games = make_chances(league), league["games"]
    finished = league["player_games"]["game_id"] < "2018_12"
    live = latest_records(games.iloc[:-1], league["player_games"][finished], chances[["snap_share"]])
    past = make_records(league, chances).xs("2018_12_B_A")
    names = ["length", "snap_trend", "steady_targets", "steady_carries", "trend_targets"]
    players = [name for name in past.index if not name.endswith("qb")]
    pd.testing.assert_frame_equal(live.loc[players, names], past.loc[players, names], check_names=False)


def test_averages_come_from_the_training_rows_only():
    rows = make_rows()
    training = rows["week"] < 9
    changed = rows.copy()
    names = ["share_carries", "actual_close_carries", "actual_carries"]
    changed.loc[~training, names] = changed.loc[~training, names] * 9 + 1
    a, b = [add_inputs(table, RUSHING, 100, training)[training] for table in (rows, changed)]
    pd.testing.assert_frame_equal(a, b)


# --- The numbers ---


def test_steadiness_and_trend():
    assert steadiness([0.3, 0.3, 0.3]) == pytest.approx(1)
    assert steadiness([1, 3]) == pytest.approx(0.5)  # average 2, spread 1
    assert steadiness([0, 0, 0, 0, 0, 0, 0, 1]) == 0  # never below 0
    assert steadiness([]) == steadiness([0, 0]) == trend([]) == 0
    assert trend([1, 1, 1, 1, 1, 3, 3, 3]) == pytest.approx(3 - 14 / 8)


def test_a_record_holds_the_last_games_and_the_length():
    league = make_league()
    chances = make_chances(league)
    records = make_records(league, chances)
    first, last = [records.loc[(f"2018_{week:02}_B_A", "Arb1")] for week in (1, 12)]
    assert first["length"] == 0 and first["snap_trend"] == 0 and np.isnan(first["usual_attempts"])
    assert last["length"] == pytest.approx(11 / 19)
    snaps = [chances.loc[(f"2018_{week:02}_B_A", "Arb1"), "snap_share"] for week in range(4, 12)]
    assert last["snap_trend"] == pytest.approx(np.mean(snaps[-3:]) - np.mean(snaps))


def test_only_starts_count_in_a_qbs_record():
    league = make_league()
    qbs = {key: qb if key[0] != "2018_11_B_A" else "someone" for key, qb in league["qbs"].items()}
    chances = make_chances(league)
    row = make_records(league | {"qbs": qbs}, chances).loc[("2018_12_B_A", "Aqb")]
    stats = league["player_games"].set_index(["player_id", "game_id"]).loc["Aqb", "attempts"]
    assert row["length"] == pytest.approx(10 / 18)
    assert row["usual_attempts"] == pytest.approx(stats.iloc[2:10].mean())


def test_chances_leave_out_two_point_tries_and_far_carries():
    stats = pd.DataFrame({"game_id": ["g"], "player_id": ["a"], "receiving_air_yards": [20.0],
                          "passing_air_yards": [0.0]})  # fmt: skip
    snaps = pd.DataFrame({"game_id": ["g"], "pfr_player_id": ["A1"], "offense_snaps": [30.0],
                          "offense_pct": [0.5]})  # fmt: skip
    players = pd.DataFrame({"pfr_id": ["A1"], "gsis_id": ["a"]})
    plays = pd.DataFrame({"game_id": "g", "rusher_player_id": "a", "rush_attempt": [1, 1, 1, 0],
                          "two_point_attempt": [0, 1, 0, 0], "yardline_100": [10, 2, 11, 5]})  # fmt: skip
    row = combine_chances(stats, snaps, players, plays).loc[("g", "a")]
    assert (row["close_carries"], row["air"], row["snap_share"]) == (1, 20, 0.5)


# --- The ideas ---


def test_every_idea_can_be_fitted_for_every_stat():
    rows = make_rows(20)
    for market in MARKETS:
        part = rows[rows["position"].isin(market.positions) & (rows["games"] >= 4)]
        part = add_inputs(part, market, 100, part["week"] < 15)
        for idea in IDEAS:
            pairs = idea_inputs(idea, market)
            assert {where for where, _ in pairs} <= ({"rate"} if idea == QUALITY else {"team", "share"})
            model = fit_market(part, market, Settings(0.2, 100), extra=pairs, volume_penalty=10)
            assert project(part, market, model)["projection"].notna().all()


def test_a_planted_long_record_effect_is_found():
    """Players with long records really keep their share, and others fall back to average."""
    random = np.random.default_rng(0)
    rows = pd.concat([make_rows(20)] * 12, ignore_index=True)
    rows = rows[(rows["position"] == "RB") & (rows["games"] >= 4)].reset_index(drop=True)
    rows["share_carries"] = random.uniform(0.1, 0.9, len(rows))
    rows["length"] = random.uniform(0, 1, len(rows))
    far = rows["share_carries"] - rows["share_carries"].mean()
    share = 0.5 + far * rows["length"]
    rows["team_actual_carries"] = 26.0  # so only the player part can miss
    rows["actual_carries"] = share * 26.0
    rows["game_id"] = random.permutation(len(rows)) // 8
    training = pd.Series(np.arange(len(rows)) % 2 == 0)
    rows = add_inputs(rows, RUSHING, 100, training)
    miss = []
    for extra in [(), idea_inputs(LESS_PULL, RUSHING)]:
        table = rows.assign(team=np.arange(len(rows)))
        model = fit_market(table[training], RUSHING, Settings(0.2, 100), extra=extra)
        found = project(table[~training], RUSHING, model)["volume"]
        miss.append((found - rows["actual_carries"][~training]).abs().mean())
    assert miss[1] < 0.8 * miss[0]


# --- The rules ---


def fake(volume, final, games=200):
    """Rows whose miss in volume and in the final number is known."""
    season = np.repeat([2018, 2019, 2020, 2021, 2022], games // 5)
    return pd.DataFrame({"game_id": np.arange(games), "season": season, "volume": volume,
                         "projection": final, "actual_carries": 0.0,
                         "actual_rushing_yards": 0.0})  # fmt: skip


def test_volume_ideas_are_judged_on_volume_and_must_not_hurt_the_final_number():
    before = fake(5.0, 30.0)
    judge = compare_prop_volume.compare
    assert judge(before, fake(4.0, 30.0), RUSHING, use_final=False)["kept"]  # no worse is enough
    assert not judge(before, fake(4.0, 30.1), RUSHING, use_final=False)["kept"]
    assert not judge(before, fake(5.0, 20.0), RUSHING, use_final=False)["kept"]
    assert judge(before, fake(5.0, 20.0), RUSHING, use_final=True)["kept"]
    three_seasons = np.repeat([3.0, 3.0, 3.0, 5.1, 5.1], 40)
    assert not judge(before, fake(three_seasons, 30.0), RUSHING, use_final=False)["kept"]


def test_the_final_check():
    before = [0.45, 0.50, 0.51, 0.55]
    assert passes_final_check(before, [0.46, 0.52, 0.47, 0.54])  # 2 points further is allowed
    assert not passes_final_check(before, [0.46, 0.521, 0.51, 0.54])
    assert not passes_final_check(before, [0.45, 0.50, 0.51, 0.54])  # the bottom didn't move
    assert not passes_final_check(before, [0.46, 0.50, 0.51, 0.44])  # past 50% and further away


def test_the_pull_for_a_season_only_uses_earlier_ones(monkeypatch):
    """10 is best in 2018-2021 and terrible in 2022, which 2022's choice can't know."""

    def predict(tables, market, settings, ideas, season, penalty):
        miss = 100.0 if season == 2022 and penalty == 10 else {100: 3.0, 30: 2.0, 10: 1.0}[penalty]
        return pd.DataFrame({"volume": [miss], "actual_carries": 0.0, "projection": 0.0,
                             "actual_rushing_yards": 0.0})  # fmt: skip

    monkeypatch.setattr(compare_prop_volume, "predict_season", predict)
    chosen = {str(s): {"share_weight": 0.1, "pull": 100} for s in range(2018, 2023)}
    picks = compare_prop_volume.choose_penalties(None, RUSHING, chosen)
    assert picks == {2018: 100, 2019: 10, 2020: 10, 2021: 10, 2022: 10}


def test_which_part_each_idea_changes():
    assert idea_inputs(TRENDS, PASSING) == [("team", "own_trend")]
    assert idea_inputs(TRENDS, RECEIVING) == [("share", "snap_trend"), ("share", "own_trend")]
    assert idea_inputs(QUALITY, RUSHING) == [("rate", "chance_quality")]
