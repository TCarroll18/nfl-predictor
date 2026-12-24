"""Tests for the matchup ideas. They plant effects in made-up games and look for them."""

import numpy as np
import pandas as pd
import pytest

from scripts import compare_prop_matchups
from src.prop_matchups import (
    IDEAS,
    STYLE,
    add_inputs_for_market,
    apply_corrections,
    describe_coaches,
    fill_blanks,
    find_corrections,
    find_style_groups,
    fit_style_groups,
    list_coaches,
    summarize_style,
)
from src.prop_models import MARKETS, Settings, fit_market, project
from src.props import add_results
from tests.test_props import make_league, rows_for

BY_NAME = {idea.name: idea for idea in IDEAS}
RUSHING = MARKETS[0]


def make_rows(days=60, seed=0):
    """Each day, 8 backs face one of two defenses in turn. Everyone is expected to get 50."""
    random = np.random.default_rng(seed)
    rows = [
        {
            "kickoff": pd.Timestamp("2020-01-01 13:00") + pd.Timedelta(days=day),
            "position": "RB",
            "player_id": f"p{number}",
            "opponent": "soft" if (day + number) % 2 else "tough",
            "style_group": (day + number) % 2,
            "mean": 50.0,
            "expected": 50.0,
            "actual": 50.0 + random.normal(0, 5),
        }
        for day in range(days)
        for number in range(8)
    ]
    return pd.DataFrame(rows)


@pytest.mark.parametrize("name", ["style", "allowed"])
def test_a_planted_position_effect_is_found(name):
    rows = make_rows()
    rows["actual"] += np.where(rows["opponent"] == "soft", 10, -10)
    found = find_corrections(rows, BY_NAME[name], 50)
    last = rows["kickoff"] == rows["kickoff"].max()
    assert found[last & (rows["opponent"] == "soft")].min() > 0.08  # the truth is 20%
    assert found[last & (rows["opponent"] == "tough")].max() < -0.08


def test_a_planted_head_to_head_effect_is_found_for_that_player_only():
    rows = make_rows()
    special = (rows["player_id"] == "p1") & (rows["opponent"] == "soft")
    rows.loc[special, "actual"] += 20
    found = find_corrections(rows, BY_NAME["head_to_head"], 50)
    last_day = rows["kickoff"] >= rows["kickoff"].max() - pd.Timedelta(days=1)
    assert found[last_day & special].max() > 0.15  # pulled down from 40%
    assert found[last_day & ~special].abs().max() < 0.05


def test_corrections_never_use_the_same_day_or_later():
    rows = make_rows()
    day = rows["kickoff"].iloc[200].normalize()
    changed = rows.copy()
    changed.loc[changed["kickoff"] >= day, "actual"] *= 5
    for name in ["style", "allowed", "head_to_head"]:
        before = find_corrections(rows, BY_NAME[name], 50)
        after = find_corrections(changed, BY_NAME[name], 50)
        until = rows["kickoff"].dt.normalize() <= day
        assert before[until].equals(after[until]) and not before.equals(after)


def test_one_game_is_pulled_strongly_and_blanks_are_skipped():
    rows = make_rows(days=3).iloc[[0, 16]].reset_index(drop=True)
    rows["actual"] = [100.0, np.nan]  # twice what was expected, then not played yet
    found = find_corrections(rows, BY_NAME["head_to_head"], 50)
    assert found.tolist() == [0.0, pytest.approx(1 / 21)]


def test_ideas_without_corrections_change_nothing():
    rows = make_rows(days=5)
    ideas = [BY_NAME["coach"], BY_NAME["new_coach"]]
    assert (apply_corrections(rows, ideas, rows["actual"], 50) == 1).all()


# --- Coaches ---


def coach_games():
    return pd.DataFrame(
        {
            "game_id": ["g1", "g2", "g3"],
            "season": [2018, 2018, 2019],
            "home_team": ["A", "A", "B"],
            "away_team": ["B", "B", "A"],
            "kickoff": pd.to_datetime(["2018-09-09 13:00", "2018-09-16 13:00", "2019-09-08 13:00"]),
        }
    )


def test_habits_follow_a_coach_and_a_new_coach_is_noticed():
    who = {("g1", "A"): "Pass", ("g1", "B"): "Run", ("g2", "A"): "Pass", ("g2", "B"): "Run",
           ("g3", "A"): "New", ("g3", "B"): "Pass"}  # fmt: skip
    summary = pd.DataFrame(
        {"game_id": ["g1", "g1", "g2", "g2"], "team": ["A", "B"] * 2,
         "off_pass_rate": [0.9, 0.1] * 2, "off_plays": [70.0, 50.0] * 2}
    )  # fmt: skip
    found = describe_coaches(coach_games(), who, summary, {})
    assert found["g1", "A"]["coach_pass_rate"] == 0.5  # nothing is known yet
    assert found["g2", "A"]["coach_pass_rate"] > found["g2", "B"]["coach_pass_rate"]
    assert found["g3", "B"]["coach_pass_rate"] > found["g2", "A"]["coach_pass_rate"]
    assert found["g3", "B"]["new_coach"] == 1 and found["g3", "A"]["new_coach"] == 1
    assert found["g2", "A"]["new_coach"] == 0  # the first season seen can't tell


def one_day(kickoffs):
    """Games between different teams, each with its own new coaches."""
    count = len(kickoffs)
    games = pd.DataFrame(
        {"game_id": [f"g{n}" for n in range(count)], "season": 2018,
         "home_team": [f"H{n}" for n in range(count)], "away_team": [f"A{n}" for n in range(count)],
         "kickoff": pd.to_datetime(kickoffs)}
    )  # fmt: skip
    keys = [(g.game_id, t) for g in games.itertuples() for t in (g.home_team, g.away_team)]
    summary = pd.DataFrame(keys, columns=["game_id", "team"]).assign(
        off_pass_rate=0.5, off_throw_depth=8.0, off_pressure=0.2, off_plays=60.0
    )
    return games, {key: f"Coach {key}" for key in keys}, summary


SAME_DAY = ["2018-09-09 13:00", "2018-09-09 13:00", "2018-09-09 16:25", "2018-09-10 20:15"]


@pytest.mark.parametrize("changed", [0, 1, 2])
def test_a_new_coach_starts_the_same_whatever_happens_that_day(changed):
    games, who, summary = one_day(SAME_DAY)
    other = summary.copy()
    other.loc[other["game_id"] == f"g{changed}", ["off_pass_rate", "off_plays"]] = [0.9, 90.0]
    backs = {(f"g{changed}", f"H{changed}"): 1.0}
    before = describe_coaches(games, who, summary, {})
    after = describe_coaches(games, who, other, backs)
    for key in before:
        if key[0] != "g3":  # every game that day
            assert before[key] == after[key]
        else:  # the next day may use it
            assert all(before[key][k] != after[key][k] for k in ["coach_pass_rate", "coach_plays"])
            assert before[key]["coach_lead_share"] != after[key]["coach_lead_share"]


def test_coaches_use_one_code_per_franchise():
    schedule = pd.DataFrame({"game_id": ["g"], "home_team": ["OAK"], "away_team": ["KC"],
                             "home_coach": ["One"], "away_coach": ["Two"]})  # fmt: skip
    assert list_coaches(schedule) == {("g", "LV"): "One", ("g", "KC"): "Two"}


def test_a_planted_coach_effect_improves_the_model():
    league = make_league(weeks=60)
    rows = add_results(rows_for(league), league["player_games"])
    random = np.random.default_rng(1)
    rows = rows.assign(
        coach_pass_rate=random.uniform(0.3, 0.7, len(rows)), coach_plays=60.0,
        coach_lead_share=0.6, new_coach=0.0,
    )  # fmt: skip
    rows["team_actual_carries"] = 50 - 50 * rows.groupby(["game_id", "team"])[
        "coach_pass_rate"
    ].transform("first")
    rows["coach_pass_rate"] = 1 - rows["team_actual_carries"] / 50
    rows = add_inputs_for_market(rows, RUSHING)
    extra = BY_NAME["coach"].inputs
    model = fit_market(rows, RUSHING, Settings(0.2, 150), extra=extra)
    assert model["team"]["inputs"]["coach_pass_rate"]["weight"] < -2
    backs = rows[rows["position"] == "RB"]
    assert project(backs, RUSHING, model).notna().all().all()


# --- Styles ---


def test_style_only_counts_choices_in_close_games():
    play = {"game_id": "g", "posteam": "A", "defteam": "B", "two_point_attempt": 0, "down": 1,
            "qtr": 1, "wp": 0.5, "air_yards": np.nan, "sack": 0, "qb_hit": 0, "pass": 0, "rush": 1}  # fmt: skip
    plays = pd.DataFrame(
        [play, play | {"pass": 1, "rush": 0, "air_yards": 10.0, "qb_hit": 1},
         play | {"pass": 1, "rush": 0, "wp": 0.05, "air_yards": 20.0},
         play | {"pass": 1, "rush": 0, "down": 3, "sack": 1}]
    )  # fmt: skip
    game = summarize_style(plays).iloc[0]
    assert game["off_pass_rate"] == 0.5 and game["off_throw_depth"] == 15
    assert game["off_pressure"] == pytest.approx(2 / 3) and game["off_plays"] == 4


def test_a_game_without_close_plays_stays_blank_until_filled():
    play = {"game_id": "g", "posteam": "A", "defteam": "B", "two_point_attempt": 0, "down": 1,
            "qtr": 1, "wp": 0.01, "air_yards": 5.0, "sack": 0, "qb_hit": 0, "pass": 1, "rush": 0}  # fmt: skip
    assert np.isnan(summarize_style(pd.DataFrame([play])).iloc[0]["off_pass_rate"])


def test_a_blank_is_filled_from_earlier_days_only():
    games, _, summary = one_day(["2018-09-02 13:00", *SAME_DAY])
    rate = summary.set_index("game_id")["off_pass_rate"]
    rate["g0"], rate["g1"], rate["g3"], rate["g4"] = 0.7, 0.1, 0.2, 0.3
    rate["g2"] = np.nan  # g1 is at the same time, g3 later that day, and g4 the next day
    summary["off_pass_rate"] = rate.to_numpy()
    filled = fill_blanks(summary, games).set_index("game_id")["off_pass_rate"]
    assert filled["g2"].tolist() == pytest.approx([0.7, 0.7])
    assert filled.drop("g2").equals(rate.drop("g2"))
    summary.loc[summary["game_id"] == "g0", "off_pass_rate"] = np.nan  # the very first day
    assert fill_blanks(summary, games)["off_pass_rate"].iloc[0] == 0.5


def test_style_groups_separate_different_defenses():
    centers = np.array([[0, 0, 0], [5, 0, 0], [0, 5, 0], [0, 0, 5]])
    x = np.repeat(centers, 25, axis=0) + np.random.default_rng(0).normal(0, 0.1, (100, 3))
    rows = pd.DataFrame(x, columns=[f"style_{kind}" for kind in STYLE])
    rows = rows.assign(game_id=range(100), team="A")
    groups = find_style_groups(rows, fit_style_groups(rows)).reshape(4, 25)
    assert all(len(set(group)) == 1 for group in groups) and len(set(groups[:, 0])) == 4


# --- The rule ---


def test_an_idea_must_help_clearly():
    size = 300
    random = np.random.default_rng(0)
    before = pd.DataFrame(
        {"season": np.repeat(range(2018, 2023), size // 5), "game_id": range(size), "games": 8,
         "position": "RB", "last8_carries": 10.0, "actual_rushing_yards": 50.0, "projection": 60.0}
    )  # fmt: skip
    better = before.assign(projection=59.0 + random.normal(0, 1, size))
    noise = before.assign(projection=60.0 + random.normal(0, 5, size))
    assert compare_prop_matchups.judge(before, better, RUSHING)["kept"]
    assert not compare_prop_matchups.judge(before, noise, RUSHING)["kept"]
    assert not compare_prop_matchups.judge(before, before, RUSHING)["kept"]


def test_the_order_is_fixed():
    assert [idea.name for idea in IDEAS] == ["style", "allowed", "coach", "new_coach", "head_to_head"]
