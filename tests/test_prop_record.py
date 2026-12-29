"""Tests for grading player props. Every player, line and result is made up."""

import json
from pathlib import Path

import pandas as pd
import polars as pl
import pytest
import yaml

from scripts import save_prop_results
from src.live_props import ACTIVE, EXPANDED, MAIN, REMOVED
from src.prop_record import (
    DID_NOT_PLAY,
    WAITING,
    count_sides,
    find_gap_size,
    find_results,
    games_to_grade,
    grade_props,
    merge_results,
    summarize_all_props,
    summarize_props,
)
from src.prop_record_cards import draw_games, draw_props_box, draw_summary
from tests.test_pages import open_page, page_text
from views import common

GAME = "2026_16_HOU_PHI"
KICKOFF = "2026-12-25T01:15:00Z"
CUTOFFS = json.loads(Path("outputs/stage10_matchup_cutoffs.json").read_text())
TEAMS = {"HOU": {"nick": "Texans"}, "PHI": {"nick": "Eagles"}}


def logged(player="p1", projection=60.0, **changes):
    return {
        "logged_at_utc": "2026-12-24T17:00:00Z", "kickoff_utc": KICKOFF, "season": 2026,
        "week": 16, "game_id": GAME, "team": "PHI", "opponent": "HOU", "player_id": player,
        "position": "RB", "market": "rushing_yards", "group": MAIN, "status": ACTIVE,
        "projection": projection, "last8_average": 50.0, "player": f"Made-up {player}",
    } | changes  # fmt: skip


def line(player="p1", number=55.5, book="a", over=-110, under=-110, **changes):
    return {
        "saved_at_utc": "2026-12-24T20:00:00Z", "kickoff_utc": KICKOFF, "game_id": GAME,
        "book": book, "market": "rushing_yards", "player_id": player, "matched": True,
        "line": number, "over_price": over, "under_price": under,
    } | changes  # fmt: skip


def grade(log, results, lines, details=None):
    if isinstance(results, dict) and GAME not in results:
        results = {GAME: results}
    lines = None if lines is None else pd.DataFrame(lines, columns=list(line()))
    return grade_props(pd.DataFrame(log), results, lines, details or {}, CUTOFFS)


def yards(number):
    return {"rushing_yards": number, "receiving_yards": 0, "receptions": 0, "passing_yards": 0}


# --- Grading ---


def test_wins_losses_and_pushes():
    log = [logged("win"), logged("loss"), logged("push"), logged("under", 40.0), logged("on", 55.0)]
    lines = [line(p, 55.0) for p in ["win", "loss", "push", "under", "on"]]
    results = {"win": yards(70), "loss": yards(20), "push": yards(55), "under": yards(10), "on": yards(90)}
    rows = grade(log, results, lines)
    assert list(rows["result"]) == ["win", "loss", "push", "win", ""]
    sides = count_sides(rows)
    assert (sides["wins"], sides["losses"], sides["pushes"], sides["on_the_line"]) == (2, 1, 1, 1)
    assert sides["results"] == 3 and sides["rate"] == 2 / 3  # the push isn't in the percentage
    assert sides["too_early"]


def test_a_missing_line_is_left_out_of_every_comparison():
    rows = grade([logged("a"), logged("b")], {"a": yards(70), "b": yards(500)}, [line("a")])
    summary = summarize_props(rows, "rushing_yards")
    assert summary["miss"] == {"results": 1, "games": 1, "ours": 10, "last8": 20, "line": 14.5}
    assert summary["sides"]["results"] == 1 and summary["no_line"] == 1
    assert "No line" in draw_games(rows, "rushing_yards", TEAMS)
    assert "Late lines are missing" in draw_games(rows, "rushing_yards", TEAMS, saved={GAME: "Late lines are missing."})


def test_players_who_did_not_play_are_left_out():
    rows = grade([logged("a"), logged("b"), logged("c")], {"a": yards(0), "b": None},
                 [line("a"), line("b"), line("c")])  # fmt: skip
    assert list(rows["status"]) == ["played", DID_NOT_PLAY, WAITING]
    summary = summarize_props(rows, "rushing_yards")
    assert summary["miss"]["results"] == summary["sides"]["results"] == summary["did_not_play"] == 1
    page = draw_games(rows, "rushing_yards", TEAMS)
    assert "Didn’t play" in page and "Not known yet" in page


def test_the_last_projection_and_line_before_kickoff_count():
    after = "2026-12-25T01:16:00Z"
    log = [logged(projection=90.0, logged_at_utc="2026-12-24T12:00:00Z"), logged(projection=60.0),
           logged(projection=10.0, logged_at_utc=after)]  # fmt: skip
    lines = [line(number=80.5, saved_at_utc="2026-12-24T17:00:00Z"), line(number=55.5),
             line(number=20.5, saved_at_utc=after)]  # fmt: skip
    row = grade(log, {"p1": yards(70)}, lines).iloc[0]
    assert (row["ours"], row["line"], row["result"]) == (60.0, 55.5, "win")
    gone = logged(status=REMOVED, logged_at_utc="2026-12-24T22:00:00Z")
    assert grade([logged(), gone], {"p1": yards(70)}, lines).empty


def test_only_games_from_december_24_eastern_count():
    # 04:59 UTC on December 24 is still December 23 in the East.
    log = pd.DataFrame([logged("old", kickoff_utc="2026-12-24T04:59:00Z"),
                        logged("new", kickoff_utc="2026-12-24T05:00:00Z")])  # fmt: skip
    assert list(games_to_grade(log)["player_id"]) == ["new"]


@pytest.mark.parametrize(
    "market, ours, number, size",
    [
        ("rushing_yards", 60.4, 55.5, "Small"), ("rushing_yards", 60.5, 55.5, "Medium"),
        ("receiving_yards", 45.5, 55.5, "Medium"), ("receiving_yards", 45.4, 55.5, "Large"),
        ("receptions", 4.9, 4.5, "Medium"), ("receptions", 5.3, 4.5, "Medium"),
        ("receptions", 5.4, 4.5, "Large"), ("passing_yards", 212.5, 200.5, "Medium"),
        ("passing_yards", 224.6, 200.5, "Large"), ("passing_yards", 212.4, 200.5, "Small"),
    ],
)  # fmt: skip
def test_gap_sizes(market, ours, number, size):
    assert find_gap_size(ours, number, market) == size


def test_break_even_averages_our_side_over_the_books_with_the_line():
    lines = [line(book="a", over=-150, under=130), line(book="b", over=100, under=-120),
             line(book="c", over=None, under=-110), line(book="d", number=70.5, over=900)]  # fmt: skip
    over = grade([logged()], {"p1": yards(70)}, lines)
    assert over["break_even"][0] == pytest.approx((0.6 + 0.5) / 2)
    under = grade([logged(projection=40.0)], {"p1": yards(70)}, lines)
    assert under["break_even"][0] == pytest.approx((100 / 230 + 120 / 220 + 110 / 210) / 3)
    unpriced = grade([logged()], {"p1": yards(70)}, [line(over=None, under=None)])
    assert unpriced["result"][0] == "win" and count_sides(unpriced)["break_even"] is None


def test_strong_matchups_join_plus_and_minus():
    shares = {"a": 0.5, "b": CUTOFFS["rushing_yards"]["Plus"], "c": 0.0, "d": -0.5}
    details = {GAME: {"rushing_yards": {
        p: {"projection": 60.0, "opponent_share": share} for p, share in shares.items()}}}  # fmt: skip
    rows = grade([logged(p) for p in "abcde"], {p: yards(70) for p in "abcde"},
                 [line(p) for p in "abcde"], details)  # fmt: skip
    assert list(rows["matchup"]) == ["Plus", "Plus", "Neutral", "Minus", ""]
    assert "No label saved" in draw_summary(summarize_props(rows, "rushing_yards"), "rushing_yards")


def test_expanded_roles_are_kept_apart():
    rows = grade([logged("a"), logged("b", group=EXPANDED)], {"a": yards(70), "b": yards(0)},
                 [line("a"), line("b")])  # fmt: skip
    summary = summarize_props(rows, "rushing_yards")
    assert (summary["sides"]["wins"], summary["sides"]["losses"]) == (1, 0)
    assert (summary["expanded"]["sides"]["wins"], summary["expanded"]["sides"]["losses"]) == (0, 1)
    # Both show side by side, but the main count leaves the expanded role out.
    main = draw_summary(summary, "rushing_yards").split("By size of gap")[0]
    assert "Expanded role, counted separately" in main and "1-0-0" in main and "0-1-0" in main


def test_the_box_adds_up_all_four_stats_without_expanded_roles():
    players = {"a": yards(70) | {"receptions": 1}, "b": yards(70), "c": None}
    rows = grade(
        [logged("a"), logged("a", 5.0, market="receptions"), logged("b", group=EXPANDED), logged("c")],
        players,
        [line("a"), line("a", 3.5, market="receptions"), line("b"), line("c")],
    )
    summary = summarize_all_props(rows)
    box = draw_props_box(summary)
    assert '<p class="big">1-1-0</p>' in box  # one win, one loss, and "c" didn't play
    assert "Expanded role, counted separately: 1-0-0" in box
    assert '<span class="new">Too early to judge</span>' in box
    assert "2 results in 1 game" in box and "Props are usually graded the next day." in box
    # The warning goes away once there are 100 decided results.
    summary["main"] = count_sides(make_decided(10, 10))
    assert "Too early to judge" not in draw_props_box(summary)


def make_decided(games, per_game):
    """Whole games go one way, so their players are as linked as can be."""
    rows = [("win" if g % 2 else "loss", f"g{g}") for g in range(games) for _ in range(per_game)]
    table = pd.DataFrame(rows, columns=["result", "game_id"])
    return table.assign(status="played", ours=60.0, line=55.5, break_even=0.5)


def test_ranges_draw_whole_games_and_are_never_too_narrow():
    alone, linked = count_sides(make_decided(120, 1)), count_sides(make_decided(12, 10))
    assert alone["results"] == linked["results"] == 120 and not alone["too_early"]
    assert linked["high"] - linked["low"] > 2 * (alone["high"] - alone["low"])
    one_game = count_sides(make_decided(2, 5).query("result == 'win'"))
    assert one_game["rate"] == 1 and one_game["low"] < 0.6


# --- What really happened ---

PLAYERS = pd.DataFrame({"pfr_id": ["A1", "B1", "C1", None], "gsis_id": ["a", "b", "c", "d"]})


def make_stats(player="a", rushing=70, game=GAME):
    row = {"game_id": game, "position": "RB", "carries": 10, "rushing_yards": rushing, "targets": 0,
           "receptions": 0, "receiving_yards": 0, "attempts": 0, "passing_yards": 0}  # fmt: skip
    other = row | {"team": "HOU", "player_id": "x"}
    return pd.DataFrame([row | {"team": "PHI", "player_id": player}, other])


def make_snaps(*played):
    rows = [(GAME, "PHI", name, "RB", 20) for name in played] + [(GAME, "HOU", "X1", "RB", 9)]
    return pd.DataFrame(rows, columns=["game_id", "team", "pfr_player_id", "position", "offense_snaps"])


def test_results_tell_zero_yards_from_not_playing():
    log = pd.DataFrame([logged(p) for p in "abcd"] + [logged("q", position="QB")])
    found = find_results(log, {GAME}, make_stats(), make_snaps("A1", "B1"), PLAYERS)
    # b played without a stat, c didn't play, and d has no snap ID, so nobody can tell.
    assert found == {GAME: {"a": yards(70), "b": yards(0), "c": None, "q": None}}


def test_a_game_waits_for_its_score_stats_and_snaps():
    log = pd.DataFrame([logged("a")])
    stats, snaps = make_stats(), make_snaps("A1")
    assert find_results(log, set(), stats, snaps, PLAYERS) == {}
    assert find_results(log, {GAME}, stats[:1], snaps, PLAYERS) == {}
    assert find_results(log, {GAME}, stats, snaps[:0], PLAYERS) == {}


def test_corrections_replace_old_numbers_and_gaps_erase_nothing():
    saved = {GAME: {"a": yards(70), "b": yards(3)}, "older": {"c": None}}
    merged = merge_results(saved, {GAME: {"a": yards(68)}})
    assert merged == {GAME: {"a": yards(68), "b": yards(3)}, "older": {"c": None}}
    corrected = grade([logged(projection=80.0)], {"p1": yards(69)}, [line(number=69.5)])
    assert corrected["result"][0] == "loss"


def test_the_script_saves_corrections_and_never_a_line(monkeypatch, tmp_path, capsys):
    log, path = tmp_path / "log.csv", tmp_path / "results.json"
    pd.DataFrame([logged("a")]).to_csv(log, index=False)
    monkeypatch.setattr(save_prop_results, "PROPS_LOG", log)
    monkeypatch.setattr(save_prop_results, "RESULTS", path)
    commits = []
    monkeypatch.setattr(save_prop_results, "commit_and_push", lambda *a, **k: commits.append(a))
    schedule = pl.DataFrame({"game_id": [GAME], "home_score": [10], "away_score": [20],
                             "spread_line": [3.5], "total_line": [44.5]})  # fmt: skip
    tables = {"load_schedules": schedule, "load_snap_counts": pl.from_pandas(make_snaps("A1"))}
    for name, table in tables.items():
        monkeypatch.setattr(save_prop_results.nfl, name, lambda seasons, table=table: table)
    monkeypatch.setattr(save_prop_results.nfl, "load_players", lambda: pl.from_pandas(PLAYERS))

    def run(rushing, dry_run=False):
        stats = pl.from_pandas(make_stats(rushing=rushing))
        monkeypatch.setattr(save_prop_results.nfl, "load_player_stats", lambda seasons: stats)
        save_prop_results.run(dry_run)

    run(70, dry_run=True)
    assert not path.exists()
    run(70)
    run(70)  # nothing changed, so nothing is committed
    run(68)
    assert json.loads(path.read_text()) == {GAME: {"a": yards(68)}} and len(commits) == 2
    printed = capsys.readouterr().out.replace(str(path), "")  # the folder's name can have a 68 in it
    assert "44.5" not in path.read_text() and "68" not in printed


def test_the_step_cannot_affect_anything_else():
    props = yaml.safe_load(Path(".github/workflows/run.yml").read_text())["jobs"]["props"]
    assert props["continue-on-error"]
    names = [step.get("name") for step in props["steps"]]
    step = props["steps"][names.index("Save player results")]
    assert names.index("Save player results") > names.index("Log player projections")
    assert step["timeout-minutes"] <= 5 and "env" not in step  # it is given no key
    assert "!cancelled()" in step["if"]


# --- The page ---

FINAL = pl.DataFrame({"game_id": [GAME], "home_score": [10.0], "away_score": [20.0],
                      "spread_line": [-7.5], "total_line": [36.0]})  # fmt: skip


def show(monkeypatch, results, lines, schedule=None):
    """Open the real page with made-up projections, results and lines."""
    read_json, read_csv = common.read_json, common.read_csv

    def fake_json(name):
        if Path(name).name == "prop_results.json":
            return json.loads(results)
        return read_json(name)

    log = pd.DataFrame([logged("p1"), logged("p2", group=EXPANDED)])
    monkeypatch.setattr(common, "read_json", fake_json)
    monkeypatch.setattr(
        common, "read_csv", lambda name: log if Path(name).name == "props_log.csv" else read_csv(name)
    )
    monkeypatch.setattr(common, "load_prop_lines", lambda: lines)
    app = open_page("track_record", monkeypatch, *([] if schedule is None else [schedule]))
    text = page_text(app)
    assert "Backtest: winner" in text  # everything after it still shows
    return text + " ".join(info.value for info in app.info)


RESULTS = json.dumps({GAME: {"p1": yards(70), "p2": yards(20)}})


def test_an_empty_page_says_so(monkeypatch):
    assert "No player results yet" in show(monkeypatch, "{}", None)


def test_the_page_grades_finished_games(monkeypatch):
    text = show(monkeypatch, RESULTS, pd.DataFrame([line("p1"), line("p2")]))
    for words in ["Too early to judge", "Break-even 52.4%", "Expanded role", "By matchup",
                  "Texans at Eagles", "✓ Win<br>Over", "✗ Loss<br>Over"]:  # fmt: skip
        assert words in text, words


def test_no_token_still_lists_the_results(monkeypatch):
    text = show(monkeypatch, RESULTS, None)
    assert "lines aren’t available" in text and "Lines not loaded" in text
    assert "Average miss</h4>" not in text


@pytest.mark.parametrize("damaged", ["{not json", '{"2026_16_HOU_PHI": 5}'])
def test_a_damaged_file_only_hides_this_section(monkeypatch, damaged):
    assert "Player results aren’t available" in show(monkeypatch, damaged, pd.DataFrame([line()]))


@pytest.mark.parametrize(
    "results, lines, words",
    [
        (RESULTS, pd.DataFrame([line("p1"), line("p2")]), "1-0-0"),
        (RESULTS, None, "Sportsbook lines aren’t available right now"),
        ("{}", None, "None yet"),
        ("{not json", None, "Player results aren’t available right now"),
    ],
)
def test_the_box_never_hides_the_other_three(monkeypatch, results, lines, words):
    text = show(monkeypatch, results, lines, FINAL)
    boxes = text.split("Player props</h4>")
    assert "Winner</h4>" in boxes[0] and "Spread</h4>" in boxes[0] and "Total</h4>" in boxes[0]
    assert words in boxes[1].split("</section>")[0]
