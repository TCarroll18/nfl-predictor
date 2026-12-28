"""Tests for what drives each projection, and the matchup labels. No internet."""

import json
from dataclasses import replace

import pandas as pd
import pytest

from scripts import predict_props
from src.live_props import ACTIVE, MAIN
from src.prop_cards import (
    Prop,
    compare_with_line,
    draw_badge,
    draw_key_matchups,
    draw_prop,
    draw_reasons,
    filter_props,
    key_matchups,
    list_props,
    pick_key,
)
from src.prop_models import MARKETS, Settings, fit_market, project
from src.prop_reasons import (
    CUTOFFS,
    REASONS,
    add_games,
    explain,
    explain_players,
    find_cutoffs,
    is_stepping_in,
    label_matchup,
    ordinary_values,
    reasons_for,
    round_reasons,
)
from src.props import add_results, summarize_teams
from tests.test_live_props import player
from tests.test_props import make_league, rows_for

CUTS = json.loads(CUTOFFS.read_text())
TEAMS = {"PHI": {"nick": "Eagles"}, "HOU": {"nick": "Texans"}}


@pytest.fixture(scope="module")
def league():
    league = make_league(weeks=30)
    league["games"] = league["games"].assign(home_score=24, away_score=20)
    league["wind"] = {game: 15.0 for game in league["games"]["game_id"][::2]}
    rows = add_results(rows_for(league), league["player_games"])
    rows["questionable"] = [float(n % 5 == 0) for n in range(len(rows))]
    models = {m.name: fit_market(rows, m, Settings(0.2, m.pulls[0])) for m in MARKETS}
    return league, rows, models


def ordinary(league, until=30):
    games = league["games"].iloc[:until]
    return ordinary_values(summarize_teams(league["player_games"]), games, 2018)


# --- Adding up ---


@pytest.mark.parametrize("market", MARKETS, ids=lambda market: market.name)
def test_the_reasons_add_up_to_the_projection(league, market):
    made, rows, models = league
    rows = rows[rows["position"].isin(market.positions)]
    found = explain(rows, market, models[market.name], ordinary(made))
    expected = project(rows, market, models[market.name])["projection"]
    assert (found[REASONS].sum(axis=1) - expected).abs().max() < 1e-9
    assert found["opponent"].abs().max() > 0 and found["wind"].abs().max() > 0
    for row in found.to_dict("records"):
        shown = round_reasons(row, market.name)
        assert sum(shown[name] for name in REASONS) == pytest.approx(shown["total"], abs=1e-9)


def test_an_ordinary_game_has_no_effects(league):
    made, rows, models = league
    values = ordinary(made)
    assert values["our_total"] == 44 and values["our_margin"] == 0
    rows = rows[rows["position"] == "RB"].assign(**values)
    found = explain(rows, MARKETS[0], models["rushing_yards"], values)
    assert (found.drop(columns="role") == 0).all().all()


def test_only_finished_games_decide_what_is_ordinary(league):
    made, _, _ = league
    changed = dict(made, player_games=made["player_games"].copy())
    later = changed["player_games"]["game_id"] >= made["games"]["game_id"].iloc[20]
    changed["player_games"].loc[later, ["carries", "rushing_yards"]] *= 3
    assert ordinary(made, 20) == ordinary(changed, 20)
    assert ordinary(made, 21) != ordinary(changed, 21)


def test_explaining_does_not_change_the_rows_or_the_model(league):
    made, rows, models = league
    rows_before, models_before = rows.copy(), json.dumps(models)
    found = explain_players({0.2: rows}, models, ordinary(made))
    pd.testing.assert_frame_equal(rows, rows_before)
    assert json.dumps(models) == models_before
    assert {market for game in found.values() for market in game} == set(models)


# --- Labels ---


def test_labels_start_exactly_at_their_cutoffs():
    cut = {"Strong minus": -0.09, "Minus": -0.04, "Plus": 0.04, "Strong plus": 0.09}
    shares = [-0.2, -0.09, -0.089, -0.04, -0.039, 0, 0.039, 0.04, 0.089, 0.09]
    assert [label_matchup(share, cut) for share in shares] == [
        "Strong minus", "Strong minus", "Minus", "Minus", "Neutral", "Neutral", "Neutral",
        "Plus", "Plus", "Strong plus",
    ]  # fmt: skip


def test_a_tenth_are_strong_and_a_quarter_are_plus_or_better():
    shares = pd.Series(range(1000)) / 1000 - 0.5
    labels = shares.map(lambda share: label_matchup(share, find_cutoffs(shares)))
    counts = labels.value_counts(normalize=True)
    for label, expected in {"Strong plus": 0.1, "Plus": 0.15, "Neutral": 0.5,
                            "Minus": 0.15, "Strong minus": 0.1}.items():  # fmt: skip
        assert counts[label] == pytest.approx(expected, abs=0.005)


def test_every_market_has_cutoffs_in_order():
    assert set(CUTS) == {market.name for market in MARKETS}
    for cut in CUTS.values():
        assert cut["Strong minus"] < cut["Minus"] < 0 < cut["Plus"] < cut["Strong plus"]


# --- The pages ---


def reasons(opponent, share, projection=60.0, market="rushing_yards"):
    parts = {"role": projection - opponent, "injuries": 0.0, "script": 0.0,
             "opponent": opponent, "wind": 0.0, "opponent_share": share}  # fmt: skip
    return {"projection": projection} | round_reasons(parts, market) | {"opponent_share": share}


def make_props(players, lines=None):
    """`players` maps an ID to (market, opponent's effect, its share)."""
    rows, details = [], {"g": {}}
    for name, (market, effect, share) in players.items():
        row = player(name, market=market, status=ACTIVE, group=MAIN, player=name)
        rows.append(row | {"logged_at_utc": "2026-12-27T12:00:00Z", "season": 2026, "week": 16,
                           "kickoff_utc": "2026-12-27T18:00:00Z"})  # fmt: skip
        details["g"].setdefault(market, {})[name] = reasons(effect, share, market=market)
    return pd.DataFrame(rows), details


def show(log, details, market="rushing_yards", lines=None):
    return list_props(log, 2026, 16, market, TEAMS, lines or {}, details, CUTS).get("g", [])


def test_a_label_always_shows_its_number():
    log, details = make_props({"a": ("rushing_yards", 3.24, 0.05), "b": ("receptions", -0.12, -0.04)})
    prop = show(log, details)[0]
    assert ">Easier matchup, +3.2 yards<" in draw_badge(prop)
    assert prop.note.startswith("The Texans usually allow more rushing than average.")
    assert ">Much tougher matchup, −0.12 catches<" in draw_badge(show(log, details, "receptions")[0])


def test_reasons_are_hidden_unless_they_match_the_logged_number():
    log, details = make_props({"a": ("rushing_yards", 3.2, 0.05)})
    log["projection"] = 61.0
    assert reasons_for(details, log.iloc[0]) is None
    prop = show(log, details)[0]
    assert prop.label == "" and "wasn’t saved" in draw_reasons(prop)


def test_filters_put_the_clearest_first():
    players = {"a": ("rushing_yards", 3, 0.05), "b": ("rushing_yards", 7, 0.12),
               "c": ("rushing_yards", -4, -0.06), "d": ("rushing_yards", 0, 0.0)}  # fmt: skip
    lines = {("g", "a", "rushing_yards"): (59.5, 3, ""), ("g", "c", "rushing_yards"): (70.5, 3, "")}
    props = {"g": show(*make_props(players), lines=lines)}
    names = {view: [p.player for p in filter_props(props, view)] for view in ["plus", "minus", "gap"]}
    assert names == {"plus": ["b", "a"], "minus": ["c"], "gap": ["c", "a"]}


def key(players):
    log, details = make_props(players)
    return key_matchups(log, 2026, 16, TEAMS, details, CUTS)["g"]["PHI"]


def test_key_matchups_show_strong_ones_first_and_one_player_a_market():
    stands_out, props = key({
        "back": ("rushing_yards", 3, 0.06), "catcher": ("receiving_yards", -4, -0.08),
        "other": ("receiving_yards", -2, -0.09), "same": ("receptions", -0.5, -0.09),
        "thrower": ("passing_yards", 1, 0.002),
    })  # fmt: skip
    assert stands_out and [p.player for p in props] == ["catcher", "back"]


def test_without_a_strong_one_the_smaller_ones_are_listed():
    stands_out, props = key({"back": ("rushing_yards", 3, 0.06), "thrower": ("passing_yards", 1, 0.002)})
    assert not stands_out and [p.player for p in props] == ["back"]
    stands_out, props = key({"back": ("rushing_yards", 1, 0.01), "thrower": ("passing_yards", 1, 0.002)})
    assert not stands_out and [p.label for p in props] == ["Neutral", "Neutral"]

    class Pick:
        class away:  # noqa: N801
            code, nick = "PHI", "Eagles"

        class home:  # noqa: N801
            code, nick = "HOU", "Texans"

    html = draw_key_matchups(Pick, {"PHI": (stands_out, props)})
    assert html.index("No standout matchups") < html.index("Average matchup, +1.0 yards")
    assert "don’t change the pick" in html and "Texans" not in html
    assert draw_key_matchups(Pick, None) == ""


def test_at_most_two_of_each_kind():
    markets = ["rushing_yards", "receiving_yards", "passing_yards"]
    players = {market: (market, 5 + n, 0.2 - n / 100) for n, market in enumerate(markets)}
    log, details = make_props(players)
    props = [prop for market in markets for prop in show(log, details, market)]
    assert [p.player for p in pick_key(props)[1]] == markets[:2]


# --- Saving ---


def test_a_problem_with_the_reasons_only_warns(monkeypatch, capsys):
    def fail(*args):
        raise ValueError("broken")

    monkeypatch.setattr(predict_props, "ordinary_values", fail)
    upcoming = pd.DataFrame({"game_id": ["g"], "season": [2026], "week": [16]})
    predict_props.save_reasons({}, {}, pd.DataFrame(), None, upcoming, dry_run=False)
    assert "WARNING: What drives the projections wasn't saved" in capsys.readouterr().out


def test_games_that_started_keep_their_reasons():
    saved = json.loads(add_games({"old": 1, "next": 1}, {"next": 2}))
    assert saved == {"old": 1, "next": 2}


@pytest.mark.parametrize(
    "opponent, projection, label, text",
    [
        (2.7, 42.0, "Strong plus", "The matchup adds 2.7 yards, but our number is still 7.5 below his line."),
        (2.7, 52.0, "Plus", "The matchup adds 2.7 yards, and our number is 2.5 above his line."),
        (-2.7, 42.0, "Minus", "The matchup takes 2.7 yards off, and our number is 7.5 below his line."),
        (-2.7, 52.0, "Strong minus", "The matchup takes 2.7 yards off, but our number is still 2.5 above his line."),
        (2.7, 49.5, "Plus", "The matchup adds 2.7 yards, and our number is about the same as his line."),
        (0.1, 42.0, "Neutral", ""),
    ],
)
def test_the_matchup_is_compared_with_the_line_in_words(opponent, projection, label, text):
    prop = Prop("A", "MIN", "WR", "receiving_yards", projection, 54.0, 49.5, 5, False, "",
                reasons={"opponent": opponent}, label=label)  # fmt: skip
    assert compare_with_line(prop) == text
    assert compare_with_line(replace(prop, line=None)) == ""


# --- Stepping in for a main starter ---


@pytest.mark.parametrize("main_out, moving_up, last8, expected", [
    (True, True, 5.0, True),
    (False, True, 5.0, False),  # only role players are out
    (True, False, 5.0, False),  # he isn't taking a starting spot
    (True, True, 9.0, False),  # he is in the main group
])  # fmt: skip
def test_who_is_stepping_in(main_out, moving_up, last8, expected):
    rows = pd.DataFrame([{"position": "RB", "games": 10, "last8_carries": last8, "moving_up": moving_up,
                          "main_out_carries": main_out}])  # fmt: skip
    rushing = next(market for market in MARKETS if market.name == "rushing_yards")
    assert is_stepping_in(rows, rushing).tolist() == [expected]


@pytest.mark.parametrize("market, position, share", [
    ("rushing_yards", "RB", "62% of the time for rushing yards"),
    ("receiving_yards", "WR", "56% of the time for receiving yards"),
])  # fmt: skip
def test_the_warning_shows_only_that_stats_figure(market, position, share):
    prop = Prop("A", "MIN", position, market, 31.2, 20.0, 40.5, 5, True, "")
    assert "Stepping in" not in draw_prop(prop)
    prop.stepping_in = True
    html = draw_prop(prop)
    assert f"Players like this beat our number {share} (2018–2022)." in html
    assert html.count("% of the time") == 1
    assert '<strong class="number">31<' in html  # the projection doesn't change
