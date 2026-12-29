"""Tests for the quick picks. Every game, player, line and result is made up."""

import json
import re
from pathlib import Path

import pandas as pd
import pytest
import yaml

from scripts import save_quick_picks
from src.live import append_to_log
from src.live_props import ACTIVE, EXPANDED, MAIN, REMOVED
from src.picks import picks_for_week
from src.prop_cards import Prop
from src.prop_record import DID_NOT_PLAY
from src.quick_cards import (
    describe_result,
    draw_graded,
    draw_record,
    draw_rows,
    explain_left_out,
    explain_lines,
    gap_reason,
)
from src.quick_picks import (
    COLUMNS,
    PROPS,
    QUICK_LOG,
    SPREAD,
    SUMMARY,
    TODAY,
    TOTAL,
    WEEK,
    WINNER,
    Row,
    choose_differences,
    choose_winners,
    describe_row,
    find_candidates,
    grade_lists,
    is_big,
    last_list,
    load_settings,
    make_lists,
    make_log_rows,
    prop_reason,
    rank,
    read_rows,
    rows_that_count,
    score_row,
    summarize,
    total_reason,
)
from tests.test_pages import NO_SCORES, open_page, page_text
from tests.test_picks import TEAMS, make_row
from tests.test_picks import make_score as make_saved_score
from views import common

SETTINGS = load_settings()
MISS = SETTINGS["usual_miss"]
NOW = pd.Timestamp("2026-12-27T15:00:00Z")  # Sunday, 10 AM Eastern
FRESH = "2026-12-27T14:00:00Z"
KICKOFF = "2026-12-27T18:00:00Z"
LATER = "2026-12-28T01:20:00Z"  # still Sunday, Eastern time
MONDAY = "2026-12-29T01:15:00Z"
GAMES = ["2026_16_ANT_BEE", "2026_16_CAT_DOG", "2026_16_ELK_FOX"]


def make_total(game, total=44.0, market=47.0, **changes):
    return {
        "logged_at_utc": FRESH, "win_logged_at_utc": FRESH, "kickoff_utc": KICKOFF, "game_id": game,
        "total": total, "market_total_line": market, "total_range": 17.0, "wind_points": -3.0,
        "rain_points": 0.0, "qb_points": 0.0, "weather": "forecast", "new_qb": False,
    } | changes  # fmt: skip


def make_saved(kickoffs=(KICKOFF, LATER, MONDAY), row=None, total=None, score=None):
    """Everything a run would have saved, for three games. The home teams are picked at 70%."""
    codes = list(TEAMS)[:2]
    log, forecasts, forecast_rows, rain = [], {}, [], []
    for game, kickoff in zip(GAMES, kickoffs):
        extra = (row or {}).get(game, {})
        log.append(make_row(game, 0.7, kickoff, logged_at_utc=FRESH,
                            line_file_updated_at_utc=FRESH) | extra)  # fmt: skip
        forecasts[game] = make_saved_score(0.7) | {"game_id": game} | (score or {}).get(game, {})
        details = make_total(game, **(total or {}).get(game, {}))
        forecasts[game] |= {
            "total": details["total"], "market_total_line": details["market_total_line"],
            "total_details": details,
        }  # fmt: skip
        forecast_rows.append({"saved_at_utc": FRESH, "game_id": game, "wind_knots": 12.0})
        rain.append({"saved_at_utc": FRESH, "game_id": game, "chance": 20.0})
    assert len(codes) == 2
    return {
        "log": pd.DataFrame(log), "forecasts": forecasts, "details": {},
        "winds": pd.DataFrame(forecast_rows), "rain": pd.DataFrame(rain), "props": None,
        "prop_details": {}, "props_run": {"finished_at_utc": FRESH}, "lines": None,
    }  # fmt: skip


def make_prop(player, projection, game=GAMES[0], market="rushing_yards", **changes):
    codes = list(TEAMS)
    return {
        "logged_at_utc": FRESH, "kickoff_utc": KICKOFF, "season": 2026, "week": 16, "game_id": game,
        "team": codes[0], "opponent": codes[1], "player_id": f"id-{player}", "position": "RB",
        "market": market, "group": MAIN, "status": ACTIVE, "projection": projection,
        "player": player,
    } | changes  # fmt: skip


def make_line(player, line, game=GAMES[0], market="rushing_yards", saved=FRESH, **changes):
    return {
        "saved_at_utc": saved, "kickoff_utc": KICKOFF, "game_id": game, "book": "a",
        "market": market, "player_id": f"id-{player}", "matched": True, "line": line,
        "over_price": -110, "under_price": -110,
    } | changes  # fmt: skip


def with_props(props, lines, **options):
    return make_saved(**options) | {"props": pd.DataFrame(props), "lines": pd.DataFrame(lines)}


def find(saved, now=NOW):
    return find_candidates(saved, TEAMS, now, SETTINGS)


def kinds(rows, game=GAMES[0]):
    return sorted(row.kind for row in rows if row.game_id == game)


def row(kind=TOTAL, game="g1", ours=47.0, market=44.0, player="", **changes):
    values = dict(kind=kind, game_id=game, kickoff=pd.Timestamp(KICKOFF), side="over", ours=ours,
                  market=market, reason="", player=player, player_id=player)  # fmt: skip
    return Row(**values | changes)


# --- The ranking rule ---


def test_the_usual_misses_are_the_saved_2018_to_2022_results():
    def read(name):
        return json.loads(Path(f"outputs/{name}_results.json").read_text())

    props = read("stage10")
    expected = {
        "spread": read("stage8")["margin"]["average_miss"]["model"],
        "total": read("stage12")["versions"]["together"]["all_games"]["new_miss"],
    } | {name: props[name]["main_group"]["final"]["model"] for name in PROPS}
    assert MISS == {name: round(value, 4) for name, value in expected.items()}


def test_gaps_are_compared_in_usual_misses():
    # 5.4 points of total is half its usual miss, and 10 rushing yards only a third.
    total, prop = row(ours=49.4, market=44.0), row("rushing_yards", ours=60.0, market=50.0, player="a")
    assert score_row(total, MISS) == pytest.approx(5.4 / 10.8256)
    assert rank([prop, total], MISS) == [total, prop]
    # Which way we differ doesn't matter.
    assert score_row(row(ours=40.0, market=44.0), MISS) == score_row(row(ours=48.0, market=44.0), MISS)


def test_at_most_two_for_a_game_one_for_a_player_and_ten_in_all():
    crowded = [row(game="g1", ours=60.0 - i, market=44.0, kind=kind) for i, kind in
               enumerate([TOTAL, SPREAD, TOTAL])]  # fmt: skip
    assert len(choose_differences(crowded, SETTINGS)) == 2
    twice = [row("receptions", "g1", 8.0, 4.0, "a"), row("receiving_yards", "g1", 90.0, 60.0, "a"),
             row(TOTAL, "g1", 45.0, 44.0)]  # fmt: skip
    chosen = choose_differences(twice, SETTINGS)
    assert [r.kind for r in chosen] == ["receptions", TOTAL]  # the total takes the second place
    many = [row(game=f"g{i}", ours=50.0 + i, market=44.0) for i in range(15)]
    chosen = choose_differences(many, SETTINGS)
    assert [r.ours for r in chosen] == [64.0 - i for i in range(10)]
    assert len(choose_differences(many[:4], SETTINGS)) == 4  # fewer qualify, so fewer show


def test_the_top_five_winners_by_chance():
    winners = [row(WINNER, f"g{i}", 0.5 + i / 20, 0.5) for i in range(8)]
    assert [r.game_id for r in choose_winners(winners, SETTINGS)] == ["g7", "g6", "g5", "g4", "g3"]


# --- What is left out ---


@pytest.mark.parametrize(
    "kind, cutoff",
    [(SPREAD, 2), (TOTAL, 2), ("rushing_yards", 5), ("receiving_yards", 5), ("receptions", 0.4),
     ("passing_yards", 12)],
)  # fmt: skip
def test_gaps_called_toss_up_or_small_are_left_out(kind, cutoff):
    line = 5.5
    for sign in [1, -1]:  # over and under, or either team
        assert is_big(row(kind, ours=line + sign * cutoff, market=line, player="a"))  # on the cutoff
        assert is_big(row(kind, ours=line + sign * (cutoff + 0.1), market=line, player="a"))
        assert not is_big(row(kind, ours=line + sign * (cutoff - 0.01), market=line, player="a"))


def test_small_gaps_never_reach_a_list_or_use_up_a_place():
    saved = with_props(
        [make_prop("small", 54.0), make_prop("big", 60.0)],
        [make_line("small", 50.5), make_line("big", 50.5)],
        total={GAMES[0]: {"total": 46.0}},  # 1 point from the market
        score={GAMES[0]: {"market_spread_line": 5.0}},  # under a point away
    )
    winners, differences, _ = find(saved)
    assert [(r.kind, r.player) for r in differences if r.game_id == GAMES[0]] == [
        ("rushing_yards", "big")
    ]
    assert GAMES[0] in {r.game_id for r in winners}  # the winners have no minimum gap


def test_a_normal_game_has_a_winner_a_spread_and_a_total():
    winners, differences, counts = find(make_saved())
    assert len(winners) == 3 and kinds(differences) == [SPREAD, TOTAL] and len(counts) == 3
    assert differences[1].side == "under" and str(differences[1].kickoff.tz) == "UTC"


def test_an_unconfirmed_qb_leaves_the_whole_game_out():
    saved = with_props([make_prop("a", 70.0)], [make_line("a", 50.5)],
                       row={GAMES[0]: {"away_qb_flags": "Questionable"}})  # fmt: skip
    winners, differences, counts = find(saved)
    assert GAMES[0] not in {r.game_id for r in winners + differences}
    assert [count["unconfirmed"] for count in counts] == [True, False, False]


def test_missing_lines_and_borrowed_totals_are_left_out():
    saved = make_saved(
        row={GAMES[0]: {"home_moneyline": None, "away_moneyline": None}},
        score={GAMES[0]: {"market_spread_line": None}, GAMES[1]: {"total_used": "market"}},
        total={GAMES[0]: {"market_total_line": None}},
    )
    winners, differences, _ = find(saved)
    assert GAMES[0] not in {r.game_id for r in winners + differences}
    assert kinds(differences, GAMES[1]) == [SPREAD]


def test_numbers_exactly_on_the_line_have_no_side():
    saved = with_props([make_prop("a", 50.5)], [make_line("a", 50.5)],
                       total={GAMES[0]: {"total": 47.0}})  # fmt: skip
    assert kinds(find(saved)[1]) == [SPREAD]


@pytest.mark.parametrize("table", ["winds", "rain"])
@pytest.mark.parametrize("problem", ["missing", "old", "blank"])
def test_without_both_forecasts_only_the_total_and_props_wait(table, problem):
    saved = with_props([make_prop("a", 70.0)], [make_line("a", 50.5)])
    column = "wind_knots" if table == "winds" else "chance"
    if problem == "missing":
        saved[table] = saved[table][saved[table]["game_id"] != GAMES[0]]
    elif problem == "old":
        saved[table].loc[0, "saved_at_utc"] = "2026-12-26T14:59:00Z"
    else:
        saved[table].loc[0, column] = None
    winners, differences, counts = find(saved)
    assert kinds(differences) == [SPREAD] and winners[0].game_id == GAMES[0]
    assert counts[0]["no_forecast"]


def test_indoor_games_never_wait_for_a_forecast():
    saved = make_saved(total={GAMES[0]: {"weather": "indoors"}})
    saved["winds"] = saved["rain"] = None
    assert kinds(find(saved)[1]) == [SPREAD, TOTAL]


def test_old_numbers_are_left_out():
    old = "2026-12-26T14:59:00Z"  # a minute over a day
    for change in [{"logged_at_utc": old}, {"line_file_updated_at_utc": old}]:
        winners, differences, counts = find(make_saved(row={GAMES[0]: change}))
        assert GAMES[0] not in {r.game_id for r in winners + differences} and counts[0]["old"]
    assert kinds(find(make_saved(total={GAMES[0]: {"logged_at_utc": old}}))[1]) == [SPREAD]
    props, lines = [make_prop("a", 70.0)], [make_line("a", 50.5)]
    assert "rushing_yards" in kinds(find(with_props(props, lines))[1])
    assert "rushing_yards" not in kinds(find(with_props(props, [make_line("a", 50.5, saved=old)]))[1])
    stopped = with_props(props, lines) | {"props_run": {"finished_at_utc": old}}
    assert "rushing_yards" not in kinds(find(stopped)[1])


def test_which_props_qualify():
    props = [make_prop("main", 70.0), make_prop("expanded", 70.0, group=EXPANDED),
             make_prop("removed", 70.0, status=REMOVED), make_prop("no line", 70.0)]  # fmt: skip
    lines = [make_line(name, 50.5) for name in ["main", "expanded", "removed"]]
    lines.append(make_line("no line", 50.5, matched=False))
    found = [r for r in find(with_props(props, lines))[1] if r.is_prop]
    assert [(r.player, r.side, r.market) for r in found] == [("main", "over", 50.5)]


def test_games_that_have_kicked_off_are_left_out():
    winners, differences, counts = find(make_saved(), pd.Timestamp("2026-12-27T17:56:00Z"))
    assert GAMES[0] not in {r.game_id for r in winners + differences} and len(counts) == 2


def test_today_is_eastern_time_and_this_week_has_every_game():
    lists = make_lists(make_saved(), TEAMS, SETTINGS, NOW)
    assert {r.game_id for r in lists[TODAY][0]} == set(GAMES[:2])  # one ends on Monday in UTC
    assert {r.game_id for r in lists[WEEK][0]} == set(GAMES)
    saturday = pd.Timestamp("2026-12-27T04:30:00Z")
    saved = make_saved(row={game: {"logged_at_utc": "2026-12-27T04:00:00Z"} for game in GAMES})
    assert set(make_lists(saved, TEAMS, SETTINGS, saturday)) == {WEEK}


# --- The public file ---


def public_rows(line_a, line_b, line_c=50.5):
    """The saved file for three players in two games, whose lines set their ranking."""
    props = [make_prop("Zed", 70.0), make_prop("Abe", 70.0), make_prop("Moe", 70.0, GAMES[1])]
    lines = [make_line("Zed", line_a), make_line("Abe", line_b), make_line("Moe", line_c, GAMES[1])]
    saved = with_props(props, lines)
    lists = make_lists(saved, TEAMS, SETTINGS, NOW)
    return lists, make_log_rows(lists, 2026, 16, "v1", "abc", NOW)


def test_the_order_of_the_public_rows_does_not_show_the_ranking():
    first, one = public_rows(line_a=20.5, line_b=30.5, line_c=10.5)
    second, two = public_rows(line_a=31.5, line_b=19.5, line_c=25.5)
    ranked = [[r.player for r in lists[TODAY][1] if r.is_prop] for lists in (first, second)]
    assert ranked == [["Moe", "Zed", "Abe"], ["Abe", "Moe", "Zed"]]
    # The rankings differ, but the files are exactly the same.
    pd.testing.assert_frame_equal(one, two)
    for scope in [TODAY, WEEK]:
        rows = one[(one["scope"] == scope) & (one["kind"] != SUMMARY)]
        keys = list(zip(rows["game_id"], rows["player"]))
        assert keys == sorted(keys)
        assert [p for p in rows["player"] if p] == ["Abe", "Zed", "Moe"]


def test_the_public_file_never_holds_a_prop_line(tmp_path):
    _, rows = public_rows(line_a=20.5, line_b=30.5, line_c=11.5)
    props = rows[rows["kind"].isin(PROPS)]
    assert len(props) and props["market"].isna().all()
    assert list(rows.columns) == COLUMNS
    assert not {"rank", "score", "gap", "line", "price", "books"} & set(COLUMNS)
    path = tmp_path / "log.csv"
    append_to_log(path, rows)
    text = path.read_text()
    for number in ["20.5", "30.5", "11.5", "49.5", "39.5", "58.5", "-110"]:  # lines, gaps and price
        assert number not in text, number
    # Spreads and totals come from public data, so theirs are saved.
    assert rows[rows["kind"].isin([SPREAD, TOTAL, WINNER])]["market"].notna().all()


def test_the_script_only_prints_counts(tmp_path, monkeypatch, capsys):
    saved = with_props([make_prop("Zed", 70.0)], [make_line("Zed", 20.5)])
    monkeypatch.setattr(save_quick_picks, "load_saved", lambda: saved)
    monkeypatch.setattr(save_quick_picks, "read_json", lambda path: TEAMS)
    monkeypatch.setattr(save_quick_picks, "utc_now", lambda: NOW)
    save_quick_picks.run(dry_run=True)
    printed = capsys.readouterr().out
    assert "1 props" in printed and "Zed" not in printed and "20.5" not in printed

    def fail():
        raise ValueError("Zed 20.5")

    shown = []
    monkeypatch.setattr(save_quick_picks, "load_saved", fail)
    monkeypatch.setattr(save_quick_picks, "show_on_github", shown.append)
    monkeypatch.setattr("sys.argv", ["x", "--dry-run"])
    with pytest.raises(SystemExit):
        save_quick_picks.main()
    assert "Zed" not in capsys.readouterr().out + " ".join(shown)


def test_the_workflow_saves_the_lists_after_the_lines_and_projections():
    jobs = yaml.safe_load(Path(".github/workflows/run.yml").read_text())["jobs"]
    steps = [step.get("run", "") for step in jobs["props"]["steps"]]
    place = {name: next(i for i, run in enumerate(steps) if name in run)
             for name in ["save_prop_lines", "predict_props", "save_quick_picks"]}  # fmt: skip
    assert place["save_quick_picks"] > max(place["save_prop_lines"], place["predict_props"])
    step = jobs["props"]["steps"][place["save_quick_picks"]]
    assert "env" not in step and "--dry-run" in step["run"]


# --- Reading a list back ---


def test_a_saved_list_gives_back_the_same_ranking(tmp_path):
    props = [make_prop("Zed", 70.0), make_prop("Abe", 70.0)]
    lines = [make_line("Zed", 20.5), make_line("Abe", 30.5)]
    lists = make_lists(with_props(props, lines), TEAMS, SETTINGS, NOW)
    path = tmp_path / "log.csv"
    append_to_log(path, make_log_rows(lists, 2026, 16, "v1", "abc", NOW))
    summary, rows = last_list(pd.read_csv(path), TODAY)
    # Newer lines have been saved since. The list still shows the ones it was made from.
    newer = [make_line("Zed", 69.5, saved="2026-12-27T16:00:00Z")]
    found, missing = read_rows(rows, pd.DataFrame(lines + newer))
    again = rank([r for r in found if r.kind != WINNER], MISS)
    assert [(r.player, r.kind, r.market) for r in again] == [
        (r.player, r.kind, r.market) for r in lists[TODAY][1]
    ]
    assert missing == 0 and summary["games"] == 2
    without, missing = read_rows(rows, None)
    assert missing == 2 and not any(r.is_prop for r in without)


# --- Which list counts ---


def logged(when, *games, scope=TODAY, kind=TOTAL, side="over", ours=47.0, market=44.0, **changes):
    """One saved list. `games` are (game, kickoff)."""
    same = dict.fromkeys(COLUMNS) | {"logged_at_utc": when, "scope": scope, "season": 2026, "week": 16}
    rows = [same | {"kind": SUMMARY, "games": len(games), "unconfirmed_qbs": 0, "no_forecast": 0,
                    "out_of_date": 0}]  # fmt: skip
    rows += [same | {"kind": kind, "game_id": game, "kickoff_utc": kickoff, "side": side,
                     "ours": ours, "market": market} | changes for game, kickoff in games]  # fmt: skip
    return rows


EARLY, LATE = (GAMES[0], KICKOFF), (GAMES[1], LATER)


def test_the_last_list_before_each_game_counts():
    log = pd.DataFrame(
        logged("2026-12-27T14:00:00Z", EARLY, LATE)
        + logged("2026-12-27T17:20:00Z", EARLY, LATE)
        + logged("2026-12-27T23:20:00Z", LATE)
    )
    rows = rows_that_count(log)
    assert list(zip(rows["game_id"], rows["logged_at_utc"])) == [
        (GAMES[0], "2026-12-27T17:20:00Z"), (GAMES[1], "2026-12-27T23:20:00Z"),
    ]  # fmt: skip


def test_a_game_dropped_from_its_last_list_does_not_count():
    log = pd.DataFrame(logged("2026-12-27T14:00:00Z", EARLY, LATE) + logged("2026-12-27T17:20:00Z", LATE))
    assert list(rows_that_count(log)["game_id"]) == [GAMES[1]]
    emptied = pd.DataFrame(logged("2026-12-27T14:00:00Z", EARLY) + logged("2026-12-27T17:20:00Z"))
    assert rows_that_count(emptied).empty


def test_the_week_list_and_lists_after_kickoff_never_count():
    assert rows_that_count(pd.DataFrame(logged("2026-12-27T14:00:00Z", EARLY, scope=WEEK))).empty
    assert rows_that_count(pd.DataFrame(logged("2026-12-27T18:01:00Z", EARLY))).empty
    # A list saved while a game was about to start couldn't include it, so the one before counts.
    log = pd.DataFrame(logged("2026-12-27T14:00:00Z", EARLY) + logged("2026-12-27T17:57:00Z", LATE))
    assert list(rows_that_count(log)["game_id"]) == GAMES[:2]


def test_a_postponed_game_counts_once():
    log = pd.DataFrame(
        logged("2026-12-27T14:00:00Z", EARLY)
        + logged("2026-12-28T17:00:00Z", (GAMES[0], "2026-12-29T01:15:00Z"))
    )
    assert list(rows_that_count(log)["logged_at_utc"]) == ["2026-12-28T17:00:00Z"]


# --- Grading ---

RESULT = {GAMES[0]: (20, 24)}  # away, home: the total is 44 and the home team won by 4


def grade(rows, scores=RESULT, results=None, lines=None):
    lines = None if lines is None else pd.DataFrame(lines)
    return grade_lists(pd.DataFrame(rows), scores, results or {}, lines, 0.524)


@pytest.mark.parametrize(
    "kind, side, ours, market, expected",
    [
        (WINNER, "BEE", 0.7, 0.6, "win"), (WINNER, "ANT", 0.7, 0.6, "loss"),
        (SPREAD, "BEE", 6.0, 3.5, "win"), (SPREAD, "ANT", 2.0, 3.5, "loss"),
        (SPREAD, "ANT", 2.0, 4.0, "push"), (TOTAL, "over", 47.0, 43.5, "win"),
        (TOTAL, "under", 40.0, 43.5, "loss"), (TOTAL, "over", 47.0, 44.0, "push"),
    ],
)  # fmt: skip
def test_games_are_graded_against_the_line_on_the_list(kind, side, ours, market, expected):
    table = grade(logged(FRESH, EARLY, kind=kind, side=side, ours=ours, market=market))
    assert list(table["result"]) == [expected]


def test_a_tied_game_is_neither_right_nor_wrong():
    table = grade(logged(FRESH, EARLY, kind=WINNER, side="BEE", ours=0.7, market=0.6),
                  {GAMES[0]: (20, 20)})  # fmt: skip
    assert list(table["result"]) == ["tie"] and summarize(table)["winners"]["results"] == 0


def test_props_use_the_line_their_list_was_made_from():
    prop = dict(kind="rushing_yards", side="over", ours=70.0, market=None, player="Zed",
                player_id="id-Zed", line_saved_at_utc=FRESH)  # fmt: skip
    rows = logged(FRESH, EARLY, **prop)
    lines = [make_line("Zed", 60.5, over_price=-150),
             make_line("Zed", 65.5, saved="2026-12-27T16:00:00Z")]  # fmt: skip
    table = grade(rows, results={GAMES[0]: {"id-Zed": {"rushing_yards": 63}}}, lines=lines)
    assert list(table["result"]) == ["win"] and table["line"][0] == 60.5
    assert table["break_even"][0] == pytest.approx(0.6)
    absent = grade(rows, results={GAMES[0]: {"id-Zed": None}}, lines=lines)
    assert list(absent["status"]) == [DID_NOT_PLAY]
    assert summarize(absent)["did_not_play"] == 1 and summarize(absent)["all"]["results"] == 0
    assert "1 who didn’t play" in draw_record(summarize(absent))
    assert grade(rows, lines=lines).empty  # his stats aren't out yet
    assert grade(rows, results={GAMES[0]: {"id-Zed": {"rushing_yards": 63}}}).empty  # no lines


def test_winners_are_shown_beside_the_betting_favorite():
    games = [(f"2026_16_A{i}_H{i}", KICKOFF) for i in range(4)]
    rows = logged(FRESH)
    for (game, kickoff), market in zip(games, [0.6, 0.4, 0.4, 0.5]):
        rows += logged(FRESH, (game, kickoff), kind=WINNER, side=game.split("_")[3], ours=0.7,
                       market=market)[1:]  # fmt: skip
    scores = dict(zip([game for game, _ in games], [(10, 20), (10, 20), (20, 10), (10, 20)]))
    summary = summarize(grade(rows, scores))
    assert (summary["winners"]["wins"], summary["winners"]["losses"]) == (3, 1)
    # The market liked the other team twice and nobody once. It was right in one of its three.
    assert (summary["favorite"]["wins"], summary["favorite"]["losses"]) == (2, 1)
    assert (summary["winners_same_games"]["wins"], summary["winners_same_games"]["losses"]) == (2, 1)


def test_every_percentage_has_a_range_and_warning():
    html = draw_record(summarize(grade(logged(FRESH, EARLY, market=43.5))))
    for words in ["1-0-0", "95% range", "1 result in 1 game", "Too early to judge", "Break-even 52.4%",
                  "Bigger gaps haven’t been right more often"]:  # fmt: skip
        assert words in html, words
    many = pd.concat([grade(logged(FRESH, (f"2026_16_A{i}_H{i}", KICKOFF), market=43.5),
                            {f"2026_16_A{i}_H{i}": (20, 24)}) for i in range(100)])  # fmt: skip
    summary = summarize(many)
    assert not summary["all"]["too_early"] and summary["props"]["rate"] is None


# --- Words ---


def make_pick(**changes):
    log = pd.DataFrame([make_row(GAMES[0], 0.7, KICKOFF)])
    return picks_for_week(log, 2026, 16, TEAMS, {}, changes.get("scores", {}), NOW)[0]


def test_a_row_says_our_side_and_both_numbers():
    pick = make_pick()
    home, away = pick.home, pick.away
    spread = row(SPREAD, ours=2.4, market=3.5, side=away.code)
    assert describe_row(spread, pick) == (f"{away.nick} +3.5", "+2.5", "+3.5")
    spread = row(SPREAD, ours=5.0, market=-3.0, side=home.code)
    assert describe_row(spread, pick) == (f"{home.nick} +3", "−5", "+3")
    assert describe_row(row(TOTAL, ours=46.3, market=48.5), pick) == ("Under 48.5", "46.5", "48.5")
    prop = row("rushing_yards", ours=56.1, market=39.5, player="Zed", side="over")
    assert describe_row(prop, pick) == ("Zed over 39.5 rushing yards", "56", "39.5")
    winner = row(WINNER, ours=0.7, market=0.62, side=home.code)
    assert describe_row(winner, pick) == (home.nick, "70%", "62%")


def test_reasons_only_name_what_points_our_way():
    saved = make_total("g", wind_points=-3.2, rain_points=0.4)
    assert total_reason(saved, False, gap=3.0) == "Wind takes about 3 points off"
    assert total_reason(saved, True, gap=3.0) == "From both teams’ scoring and efficiency"
    both = make_total("g", wind_points=-2.0, rain_points=-3.0)
    assert total_reason(both, False, gap=3.0) == "Rain and wind take about 5 points off"
    calm = make_total("g", wind_points=0.7, rain_points=0.4)
    assert total_reason(calm, True, gap=3.0) == "Calm, dry weather adds about 1 point"
    qb = make_total("g", wind_points=0.0, qb_points=-2.0)
    assert total_reason(qb, False, gap=3.0) == "This week’s quarterbacks take about 2 points off"
    found = {"role": 40.0, "injuries": 0.0, "script": 1.4, "opponent": 4.6, "wind": -6.0}
    assert prop_reason(found, "rushing_yards", "Ants", True) == "The Ants defense adds about 5 yards"
    assert prop_reason(found, "rushing_yards", "Ants", False) == "The wind forecast takes about 6 yards off"
    # One point says little about a 6-point gap, and 3 yards little about a 40-yard role.
    assert total_reason(calm, True, gap=6.0) == "From both teams’ scoring and efficiency"
    usual = found | {"opponent": 3.0}
    assert prop_reason(usual, "rushing_yards", "Ants", True) == "Mostly recent workload and efficiency: about 40 yards"
    assert prop_reason(None, "rushing_yards", "Ants", True) == "What drives it wasn’t saved"


def make_player(reasons, projection, **changes):
    return Prop("Zed", "GB", "QB", "passing_yards", projection, 270.0, None, 0, False, "",
                opponent="Ants", reasons=reasons, wind_mph=20, **changes)  # fmt: skip


def test_a_player_reason_names_what_explains_most_of_the_gap():
    found = {"role": 246.0, "injuries": 0.0, "script": -0.7, "opponent": 11.3, "wind": -24.0}
    prop = make_player(found, 232.6)

    def reason(line, side="under", ours=232.6, prop=prop):
        return gap_reason(row("passing_yards", ours=ours, market=line, side=side, player="Zed"), prop)

    assert reason(264.5) == "20 mph wind: −24 yards"  # his role is only 18.5 of the 32 yards
    assert reason(280.5) == "Recent workload and efficiency: about 246 yards, below the 280.5 line"
    assert reason(225.5, "over") == "Recent workload and efficiency: about 246 yards, above the 225.5 line"
    assert reason(240.5, "over", 250.0, make_player(found | {"wind": 0.0}, 250.0)) == "Ants defense: +11 yards"
    # Without reasons for exactly this projection, the saved words stay.
    assert reason(264.5, ours=240.0) == reason(264.5, prop=None) == ""
    assert reason(264.5, prop=make_player(None, 232.6)) == ""


def test_results_stay_in_plain_words():
    over = make_pick(scores={GAMES[0]: (20, 24)})
    assert describe_result(row(WINNER), over, "played", "win").startswith("✓ Right · ")
    assert describe_result(row(), over, "played", "loss").startswith("✗ Loss · ")
    prop = row("rushing_yards", player="Zed")
    assert "stats come out the next day" in describe_result(prop, over, "", "")
    assert describe_result(prop, make_pick(), "", "") == "In progress"
    assert describe_result(prop, over, DID_NOT_PLAY, "").startswith("Didn’t play")


def test_an_empty_list_says_when_prop_lines_are_saved():
    log = pd.DataFrame([make_row(GAMES[0], 0.7, KICKOFF), make_row(GAMES[1], 0.7, LATER)])
    picks = picks_for_week(log, 2026, 16, TEAMS, {}, {}, NOW)
    text = explain_lines(picks, set(), NOW)  # 10 AM Eastern
    assert "soon after noon ET" in text and text.count(" at ") == 2
    assert explain_lines(picks, {GAMES[0]}, NOW).count(" at ") == 1
    assert explain_lines(picks, set(GAMES), NOW) == ""
    late = explain_lines(picks, set(), pd.Timestamp("2026-12-27T20:00:00Z"))  # 3 PM
    assert late.startswith("No prop lines have been saved yet for") and "around" not in late


def test_a_player_row_shows_when_its_line_was_saved():
    prop = row("rushing_yards", player="Zed", line_saved_at="2026-12-26T23:11:00Z")
    picks = {"g1": make_pick()}
    page = draw_rows([prop, row()], picks, lambda row: "")
    assert page.count('class="saved"') == 1 and "Sat 6:11&nbsp;PM" in page  # Eastern time


def test_games_that_were_left_out_are_explained():
    summary = {"unconfirmed_qbs": 1, "out_of_date": 0, "no_forecast": 3}
    text = explain_left_out(summary)
    assert "1 game was left out because a QB is unconfirmed" in text and "3 outdoor games" in text
    assert explain_left_out(dict.fromkeys(summary, 0)) == ""


# --- The pages ---

REAL_GAME = "2026_16_GB_CHI"


def show_log(monkeypatch, rows, lines=None):
    read = common.read_csv

    def fake(name):
        if Path(name) != QUICK_LOG:
            return read(name)
        if isinstance(rows, Exception):
            raise rows
        return None if rows is None else pd.DataFrame(rows, columns=COLUMNS)

    monkeypatch.setattr(common, "read_csv", fake)
    monkeypatch.setattr(common, "load_prop_lines", lambda: lines)


@pytest.mark.parametrize("rows", [None, ValueError("damaged")])
def test_the_page_opens_with_no_list(monkeypatch, rows):
    show_log(monkeypatch, rows)
    app = open_page("quick_picks", monkeypatch)
    text = page_text(app)
    assert "Bigger gaps haven’t been right more often in our testing." in text
    assert "Next update" in text or "running late" in text or "manually" in text
    assert "No quick picks graded yet" in page_text(open_page("track_record", monkeypatch)) or rows


def test_the_pages_never_recommend_anything(monkeypatch):
    show_log(monkeypatch, None)
    text = page_text(open_page("quick_picks", monkeypatch, NO_SCORES)).lower()
    text = re.sub(r"<style>.*?</style>", "", text, flags=re.DOTALL)
    for word in [" lock", "best play", "best bet", "recommend"]:
        assert word not in text, word
    code = " ".join(Path(name).read_text().lower() for name in
                    ["src/quick_cards.py", "views/quick_picks.py"])  # fmt: skip
    assert "best play" not in code and "best bet" not in code


def test_graded_rows_are_listed_by_day():
    pick = make_pick(scores=RESULT)
    table = grade(logged(FRESH, EARLY, market=43.5))
    html = draw_graded(table, {GAMES[0]: pick})
    assert "Dec 27: 1 row<" in html and "Over 43.5" in html and "✓ Win" in html


@pytest.mark.parametrize("scope, words", [(TODAY, "No big differences today."),
                                          (WEEK, "No big differences this week.")])  # fmt: skip
def test_a_list_with_no_big_differences_says_so(monkeypatch, scope, words):
    log = common.load_log()
    game = log.iloc[-1]
    kickoff = pd.Timestamp(game["kickoff_utc"])
    now = kickoff - pd.Timedelta(hours=3)
    real = pd.Timestamp.now
    monkeypatch.setattr(common, "load_log", lambda: log)
    rows = logged((now - pd.Timedelta(hours=1)).strftime("%Y-%m-%dT%H:%M:%SZ"), scope=scope)
    for saved in rows:
        saved |= {"season": game["season"], "week": game["week"]}
    show_log(monkeypatch, rows)

    class Clock(pd.Timestamp):
        @classmethod
        def now(cls, tz=None):
            return now if tz else real()

    monkeypatch.setattr(pd, "Timestamp", Clock)
    app = open_page("quick_picks", monkeypatch)
    if scope == WEEK:
        app.segmented_control[0].set_value(WEEK).run()
    assert words in page_text(app)


@pytest.mark.parametrize("scope, days, heading", [
    (TODAY, 0, "Playing now"), (WEEK, 0, "Playing now"),
    (TODAY, 0, "Finished today"), (WEEK, 0, "Finished this week"), (WEEK, 1, "Finished this week"),
])  # fmt: skip
def test_games_stay_after_kickoff(monkeypatch, scope, days, heading):
    log = common.load_log()
    log = log[log["week"] <= 16]
    kickoff = pd.Timestamp(log[log["game_id"] == REAL_GAME].iloc[-1]["kickoff_utc"])
    now = kickoff + pd.Timedelta(hours=1, days=days)
    rows = logged((kickoff - pd.Timedelta(hours=1)).strftime("%Y-%m-%dT%H:%M:%SZ"),
                  (REAL_GAME, kickoff.strftime("%Y-%m-%dT%H:%M:%SZ")),
                  kind=WINNER, side="CHI", ours=0.69, market=0.62)  # fmt: skip
    scores = {REAL_GAME: (17, 24)} if heading != "Playing now" else {}
    show_log(monkeypatch, rows)
    real = pd.Timestamp.now

    class Clock(pd.Timestamp):
        @classmethod
        def now(cls, tz=None):
            return now if tz else real()

    monkeypatch.setattr(common, "load_log", lambda: log)
    monkeypatch.setattr(common, "load_scores_or_warn", lambda season: scores)
    monkeypatch.setattr(pd, "Timestamp", Clock)
    app = open_page("quick_picks", monkeypatch)
    app.segmented_control[0].set_value(scope).run()
    text = page_text(app)
    assert heading in text and "GB at CHI" in text
    assert ("Packers 17, Bears 24" in text) == bool(scores)
    assert ("Playing now" in text) != bool(scores)
