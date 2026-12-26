"""Tests for stage 17. Every game and player is made up."""

import json

import numpy as np
import pandas as pd
import pytest

from scripts import predict_props
from src.prop_cards import draw_prop, list_props
from src.prop_role import (
    INPUTS,
    LATE,
    add_player_facts,
    add_role_scores,
    combine_roles,
    describe,
    describe_roles,
    find_injured,
    fit_score,
    is_out_of_race,
    list_wanted,
    rank_receivers,
    role_score,
)
from tests.test_live_props import TEAMS, log_rows, player
from tests.test_prop_experience import saved
from views import common


def game(share=0.2, snaps=0.8, targets=6.0, injured=False, yards=50.0, position="WR"):
    return {"part_targets": share, "offense_pct": snaps, "offense_snaps": snaps * 60, "targets": targets,
            "receiving_yards": yards, "part_air": share, "injured": injured, "position": position}  # fmt: skip


# --- One player ---


def test_last_game_last_3_and_last_8():
    row = describe([game(share=share) for share in [0.9, *[0.1] * 5, 0.2, 0.3, 0.4]])
    assert row["share_1"] == pytest.approx(0.4) and row["share_3"] == pytest.approx(0.3)
    assert row["share_8"] == pytest.approx((0.5 + 0.9) / 8)  # the 9th game back is gone
    assert row["targets_per_snap"] == pytest.approx(6 / 48) and row["recent_yards"] == 50


def test_a_game_he_left_injured_is_left_out():
    usual = [game() for _ in range(8)]
    left = describe([*usual, game(share=0.01, snaps=0.3, injured=True)])
    assert left["left_injured"] and left["snaps_1"] == pytest.approx(0.8)
    assert left["share_1"] == left["share_8"] == pytest.approx(0.2)
    # Low snaps alone don't count, and neither does an injury he played through.
    assert describe([*usual, game(snaps=0.3)])["snaps_1"] == pytest.approx(0.3)
    assert not describe([*usual, game(snaps=0.7, injured=True)])["left_injured"]


def test_missing_snaps_are_skipped_and_no_games_give_nothing():
    games = [game(), game() | {"offense_pct": np.nan, "offense_snaps": np.nan}]
    row = describe(games)
    assert np.isnan(row["snaps_1"]) and row["snaps_3"] == pytest.approx(0.8)
    assert np.isnan(describe([])["share_1"]) and not describe([])["enough_games"]


# --- Part B ---


def test_only_losing_teams_with_13_games_are_out_of_it():
    assert is_out_of_race([1] * 4 + [0] * 9) and not is_out_of_race([1] * 5 + [0] * 8)
    assert not is_out_of_race([0] * 12)
    assert is_out_of_race([0.5] + [1] * 4 + [0] * 8)  # 4.5 of 13 is 34.6%
    assert not is_out_of_race([0.5, 0.5] + [1] * 4 + [0] * 7)  # 5 of 13 is 38.5%


def test_the_ranking_only_uses_who_can_play_before_kickoff():
    histories = {name: [game(targets=n)] for name, n in zip("abcde", [9, 8, 7, 6, 5])}
    histories["qb"] = [game(targets=20, position="QB")]
    everyone = dict.fromkeys([*"abcde", "qb"], 0.0)
    assert rank_receivers(set(everyone), everyone, histories) == dict(zip("abcde", range(1, 6)))
    without = {**everyone, "a": 1.0}  # Out
    without.pop("b")  # no longer on the roster
    assert rank_receivers(set(everyone), without, histories) == {"c": 1, "d": 2, "e": 3}


# --- Games in order ---


def season(weeks=16):
    """Team A loses every game. Each team has five receivers with steady roles."""
    random = np.random.default_rng(0)
    games = pd.DataFrame(
        {"game_id": [f"2018_{w:02}_B_A" for w in range(1, weeks + 1)], "season": 2018,
         "week": range(1, weeks + 1), "game_type": "REG", "home_team": "A", "away_team": "B",
         "home_score": 10, "away_score": 20}
    )  # fmt: skip
    rows = [
        {"game_id": g, "team": team, "player_id": f"{team}{n}", "position": "TE" if n == 4 else "WR",
         "receiving_yards": random.uniform(0, 90), "offense_snaps": random.integers(20, 60),
         "injured": bool(random.random() < 0.2)}
        | game(random.uniform(0.05, 0.4), random.uniform(0.2, 1), 10.0 - n + random.uniform(0, 0.5))
        | {"position": "TE" if n == 4 else "WR"}
        for g in games["game_id"] for team in "AB" for n in range(5)
    ]  # fmt: skip
    roles = pd.DataFrame(rows)
    statuses = {(2018, w, team): {f"{team}{n}": 0.0 for n in range(5)}
                for w in games["week"] for team in "AB"}  # fmt: skip
    return games, roles, statuses


def test_nothing_from_a_game_or_later_ones_is_used():
    games, roles, statuses = season()
    wanted = list_wanted(roles)
    before = describe_roles(games, roles, statuses, wanted)
    late = roles["game_id"] >= "2018_15"
    # Later results change, and only one player per team plays.
    changed = roles[~late | roles["player_id"].isin(["A4", "B4"])].copy()
    changed.loc[changed["game_id"] >= "2018_15", ["targets", "offense_pct", "part_targets"]] = 99.0
    scores = games.assign(home_score=np.where(games["week"] >= 15, 50, games["home_score"]))
    after = describe_roles(scores, changed, statuses, wanted)
    through = before.index.get_level_values("game_id") < "2018_16"
    pd.testing.assert_frame_equal(before[through], after[through])
    assert not before[~through].equals(after[~through])


def test_the_late_factor_is_only_for_ranks_3_to_5_of_the_losing_team():
    games, roles, statuses = season()
    found = describe_roles(games, roles, statuses, list_wanted(roles))[LATE]
    assert found[found == 1].index.tolist() == [
        (f"2018_{week}_B_A", f"A{n}") for week in (14, 15, 16) for n in (2, 3, 4)
    ]


def test_an_upcoming_game_gets_the_same_inputs_as_a_past_one():
    games, roles, statuses = season()
    wanted = {key: names for key, names in list_wanted(roles).items() if key[0] == "2018_16_B_A"}
    past = describe_roles(games, roles, statuses, wanted)
    upcoming = games.assign(home_score=games["home_score"].where(games["week"] < 16),
                            away_score=games["away_score"].where(games["week"] < 16))  # fmt: skip
    live = describe_roles(upcoming, roles[roles["game_id"] < "2018_16"], statuses, wanted)
    pd.testing.assert_frame_equal(past, live)


# --- Data and the score ---


def test_injured_players_are_matched_by_team_and_number():
    plays = pd.DataFrame({
        "game_id": "g", "season": 2014, "week": 3,
        "desc": ["(1:00) pass to 11-L.Fitz. ARI-11-L.Fitz was injured during the play.",
                 "HOU-80-A.John was injured during the play. His return is Questionable.", None, "Run."],
    })  # fmt: skip
    rosters = pd.DataFrame({"season": 2014, "week": [3, 3, 4], "team": ["ARI", "HOU", "ARI"],
                            "jersey_number": ["11", "80", "12D"], "gsis_id": ["a", "b", "c"]})  # fmt: skip
    assert find_injured(plays, rosters) == {("g", "a"), ("g", "b")}


def test_shares_are_of_the_whole_team():
    player_games = pd.DataFrame({"game_id": "g", "team": "A", "player_id": ["a", "b"], "position": "WR",
                                 "targets": [3.0, 9.0], "receiving_yards": 1.0})  # fmt: skip
    stats = pd.DataFrame({"game_id": "g", "player_id": ["a", "b"], "receiving_air_yards": [-5.0, 5.0]})
    snaps = pd.DataFrame({"game_id": "g", "pfr_player_id": ["A"], "offense_snaps": [30], "offense_pct": [0.5]})
    players = pd.DataFrame({"pfr_id": ["A"], "gsis_id": ["a"]})
    table = combine_roles(player_games, stats, snaps, players, {("g", "b")})
    assert table["part_targets"].tolist() == [0.25, 0.75]
    assert table["part_air"].tolist() == [0, 0]  # the team had none
    assert table["injured"].tolist() == [False, True] and np.isnan(table["offense_pct"][1])


def test_the_score_is_a_share_and_a_missing_input_counts_as_average():
    random = np.random.default_rng(0)
    rows = pd.DataFrame(random.uniform(0, 1, (400, len(INPUTS))), columns=INPUTS)
    rows = add_player_facts(rows.assign(position="WR", team_targets=random.uniform(28, 38, 400)))
    rows["actual_targets"] = 2 + 8 * rows["snaps_1"]
    model = fit_score(rows)
    assert np.corrcoef(role_score(rows, model) * rows["team_usual"], rows["actual_targets"])[0, 1] > 0.99
    middle = model["inputs"]["snaps_1"]["center"]
    a, b = [role_score(rows.head(1).assign(snaps_1=value), model).iloc[0] for value in (np.nan, middle)]
    assert a == pytest.approx(b)


# --- Live ---


def test_the_live_score_is_the_same_as_the_backtests():
    games, roles, statuses = season()
    rows = roles[roles["game_id"] == "2018_16_B_A"][["game_id", "team", "player_id", "position"]]
    rows = rows.assign(young=0.0, team_targets=33.0).reset_index(drop=True)
    runner = pd.DataFrame([{"game_id": "2018_16_B_A", "team": "A", "player_id": "rb", "position": "RB",
                            "young": 0.0, "team_targets": 33.0}])  # fmt: skip
    model = json.loads(predict_props.STAGE17.read_text())["role_score"]
    past = describe_roles(games, roles, statuses, list_wanted(rows))
    expected = role_score(add_player_facts(rows.join(past, on=["game_id", "player_id"])), model)
    table = pd.concat([rows, runner], ignore_index=True)
    live = add_role_scores({0.2: table}, games, roles[roles["game_id"] < "2018_16"], model)[0.2]
    assert live["role_score"].iloc[:-1].tolist() == pytest.approx(expected.tolist())
    assert len(live) == len(table) and live["left_injured"].dtype == bool


def test_the_frozen_version_only_has_what_passed():
    frozen = json.loads(predict_props.STAGE17.read_text())
    results = json.loads((common.FOLDER / "outputs/stage17_results.json").read_text())
    assert frozen["version"] == "props-v4" and set(frozen["role_score"]["inputs"]) == set(INPUTS)
    assert set(frozen["models"]) == {name for name, r in results.items() if r["A"]["passed"]}
    assert not any(r["B"]["passed"] for r in results.values() if "B" in r)
    for model in frozen["models"].values():
        assert model["extra"][-1] == ["share", "role_score"]


def test_a_problem_finding_injuries_only_warns(monkeypatch):
    def fail(seasons):
        raise ConnectionError("offline")

    warnings = []
    monkeypatch.setattr(predict_props, "load_rosters", fail)
    monkeypatch.setattr(predict_props, "show_warning", warnings.append)
    assert predict_props.find_injured_lately(2026) == set() and "offline" in warnings[0]


def test_the_page_tags_who_left_injured():
    log = log_rows([player("p1", 40.0, position="WR", market="receiving_yards")])
    cuts = {"receiving_yards": {"Strong minus": -0.09, "Minus": -0.04, "Plus": 0.04, "Strong plus": 0.09}}
    drawn = [
        draw_prop(list_props(log, 2026, 16, "receiving_yards", TEAMS, {},
                             {"g": {"receiving_yards": {"p1": saved(40.0, **more)}}}, cuts)["g"][0])
        for more in ({}, {"left_injured": True})
    ]  # fmt: skip
    assert ["Left last game injured" in html for html in drawn] == [False, True]
