"""Tests for stage 16 and the "Rising young receiver" tag. Every game and player is made up."""

import json

import numpy as np
import pandas as pd
import pytest

from scripts import predict_props
from src.live_props import ACTIVE
from src.prop_cards import draw_list, draw_prop, filter_props, list_props
from src.prop_models import MARKETS, Settings, fit_market, project
from src.prop_reasons import explain_players
from src.prop_volume import (
    EXPERIENCE_INPUTS,
    add_experience,
    add_inputs,
    average_shares,
    find_young,
    is_rising,
    latest_records,
)
from tests.test_live_props import TEAMS, log_rows, player
from tests.test_prop_volume import make_chances, make_rows
from tests.test_props import make_league
from views import common

RECEIVING = MARKETS[1]


def test_young_means_the_first_two_seasons():
    rows = pd.DataFrame({"season": 2026, "player_id": ["rookie", "second", "third", "later", "unknown"]})
    rookies = pd.Series({"rookie": 2026, "second": 2025, "third": 2024, "later": 2027})
    assert find_young(rows, rookies).tolist() == [1, 1, 0, 0, 0]


def test_the_trend_only_counts_extra_for_young_players():
    rows = pd.DataFrame({"young": [1.0, 0.0], "trend_targets": [0.04, 0.04]})
    assert add_experience(rows, "targets")["young_x_trend"].tolist() == [0.04, 0]


def young_rows():
    rows = make_rows(20)
    rows = rows[rows["position"].isin(["WR", "TE"]) & (rows["games"] >= 4)].reset_index(drop=True)
    return rows.assign(young=(np.arange(len(rows)) % 3 == 0).astype(float))


def frozen_model(rows):
    ready = add_experience(add_inputs(rows, RECEIVING, 100, rows["season"] > 0), "targets")
    model = fit_market(ready, RECEIVING, Settings(0.2, 100), extra=EXPERIENCE_INPUTS)
    return ready, model | {"share_averages": average_shares(rows, "targets")}


def test_the_live_code_builds_the_same_inputs():
    rows = young_rows()
    ready, model = frozen_model(rows)
    without = {name: value for name, value in model.items() if name != "share_averages"}
    pd.testing.assert_frame_equal(project(rows, RECEIVING, model), project(ready, RECEIVING, without))


def test_the_version_before_ignores_experience():
    before = json.loads(predict_props.STAGE14.read_text())["models"]["receiving_yards"]
    rows = young_rows()
    first, second = [project(rows.assign(young=y), RECEIVING, before) for y in (0.0, 1.0)]
    pd.testing.assert_frame_equal(first, second)


def test_only_receiving_yards_are_frozen():
    frozen = json.loads(predict_props.STAGE16.read_text())
    results = json.loads((common.FOLDER / "outputs/stage16_results.json").read_text())
    assert frozen["version"] == "props-v3"
    assert set(frozen["models"]) == {n for n, r in results.items() if r["passed"]} == {"receiving_yards"}
    added = [pair[1] for pair in frozen["models"]["receiving_yards"]["extra"]]
    assert added[-2:] == ["young", "young_x_trend"]


# --- The tag ---


@pytest.mark.parametrize("changes, expected", [
    ({}, True), ({"targets_jump": 1.49}, False), ({"young": 0.0}, False), ({"position": "RB"}, False),
    ({"position": "TE"}, True),
])  # fmt: skip
def test_who_gets_the_tag(changes, expected):
    row = {"position": "WR", "young": 1.0, "targets_jump": 1.5} | changes
    assert is_rising(pd.DataFrame([row])).tolist() == [expected]


def test_the_jump_is_in_counted_targets_from_earlier_games():
    league = make_league()
    finished = league["games"].iloc[:-1]
    stats = league["player_games"][league["player_games"]["game_id"].isin(finished["game_id"])]
    records = latest_records(finished, stats, make_chances(league)[["snap_share"]])
    name = stats[stats["position"] == "WR"]["player_id"].iloc[0]
    last = stats[stats["player_id"] == name].sort_values("game_id")["targets"].tail(8)
    assert records.loc[name, "targets_jump"] == pytest.approx(last.tail(3).mean() - last.mean())


def test_the_tag_never_changes_a_projection_or_its_reasons():
    rows = young_rows().assign(young=1.0)
    models = {"receiving_yards": frozen_model(rows)[1]}
    ordinary = {"our_total": 45.0, "wind": 0.0}
    plain, tagged = [
        explain_players({0.2: rows.assign(targets_jump=jump)}, models, ordinary) for jump in (0.0, 2.0)
    ]
    for game, markets in tagged.items():
        for name, found in markets["receiving_yards"].items():
            assert found.pop("rising") is True
            assert found == plain[game]["receiving_yards"][name]


def saved(projection, **more):
    return {"projection": projection, "role": projection, "injuries": 0.0, "script": 0.0,
            "opponent": 0.0, "wind": 0.0, "total": projection, "opponent_share": 0.05} | more  # fmt: skip


def test_the_page_shows_the_tag_and_keeps_the_order():
    rows = [player(name, size, position="WR", market="receiving_yards", status=ACTIVE)
            for name, size in [("p1", 40.0), ("p2", 60.0)]]  # fmt: skip
    log = log_rows(rows)
    cuts = {"receiving_yards": {"Strong minus": -0.09, "Minus": -0.04, "Plus": 0.04, "Strong plus": 0.09}}

    def show(**more):
        details = {"g": {"receiving_yards": {"p1": saved(40.0, **more), "p2": saved(60.0)}}}
        return list_props(log, 2026, 16, "receiving_yards", TEAMS, {}, details, cuts)

    first, second = show()["g"], show(rising=True)["g"]
    assert [p.player for p in first] == [p.player for p in second]
    assert [p.player for p in filter_props(show(), "plus")] == [
        p.player for p in filter_props(show(rising=True), "plus")
    ]
    words = "Rising young receiver"
    assert [words in draw_prop(p) for p in second] == [False, True]
    assert not any(words in draw_prop(p) for p in first)
    assert draw_list([], {}).count(words) == 0
