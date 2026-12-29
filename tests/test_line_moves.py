"""Tests for measuring line moves, by outputs/line_moves_rules.md. Every line here is made up."""

import pandas as pd
import pytest

from scripts.measure_line_moves import (
    AWAY,
    NONE,
    TOWARD,
    add_numbers,
    compare_with_last8,
    count_moves,
    find_way,
    main,
    pair_lines,
    split_groups,
)
from src.live_props import ACTIVE, MAIN, REMOVED

KICKOFF = "2027-01-03T18:00:00Z"  # Sunday 1:00 PM Eastern
EARLY, LATE = "2027-01-02T23:11:00Z", "2027-01-03T17:12:00Z"  # 6:11 PM and 12:12 PM


def line(saved, number, book="a", player="p", game="g", kickoff=KICKOFF, week=17, **changes):
    return {"saved_at_utc": saved, "kickoff_utc": kickoff, "game_id": game, "week": week, "book": book,
            "market": "rushing_yards", "player_id": player, "matched": True, "line": number,
            "over_price": -110, "under_price": -110} | changes  # fmt: skip


def logged(ours, last8=50.0, at="2027-01-02T17:00:00Z", **changes):
    return {"logged_at_utc": at, "game_id": "g", "player_id": "p", "market": "rushing_yards",
            "status": ACTIVE, "group": MAIN, "version": "v", "projection": ours,
            "last8_average": last8} | changes  # fmt: skip


def measure(lines, log):
    return add_numbers(pair_lines(pd.DataFrame(lines))[0], pd.DataFrame(log))


@pytest.mark.parametrize(
    "number, move, expected",
    [(70, 1, TOWARD), (70, -1, AWAY), (50, -1, TOWARD), (50, 1, AWAY), (70, 0, NONE), (60, 1, "")],
)
def test_which_way_a_line_moved(number, move, expected):
    assert find_way(number, 60.0, move) == expected


def test_books_are_averaged_and_the_hours_are_kept():
    lines = [line(EARLY, 60.5), line(LATE, 62.5), line(EARLY, 61.5, "b"), line(LATE, 61.5, "b"),
             line(EARLY, 90.5, "c")]  # fmt: skip
    row = measure(lines, [logged(70.0)]).iloc[0]
    assert (row["early"], row["move"]) == (61.0, 1.0)  # book c has no late line, so it's left out
    assert row["hours"] == pytest.approx(18.02, abs=0.01)
    assert (row["way"], row["last8_way"]) == (TOWARD, AWAY)


def test_a_number_exactly_on_the_average_line_has_no_side():
    lines = [line(saved, number + move, book) for book, number in zip("abcde", [3.5, 3.5, 3.5, 4.5, 4.5])
             for saved, move in [(EARLY, 0), (LATE, 1)]]  # fmt: skip
    assert measure(lines, [logged(3.9)]).iloc[0]["way"] == ""


def test_a_game_without_its_late_save_is_missing_and_left_out():
    # 11:03 AM isn't late enough for a 1:00 PM game, and nothing after kickoff ever counts.
    lines = [line(EARLY, 60.5), line("2027-01-03T16:03:00Z", 62.5), line("2027-01-03T18:00:00Z", 65.5)]
    props, missing = pair_lines(pd.DataFrame(lines))
    assert props.empty and missing == ["g"]


def test_older_games_only_need_saves_two_hours_apart():
    kickoff = "2026-12-27T21:25:00Z"
    lines = [line("2026-12-27T17:10:00Z", 60.5, kickoff=kickoff), line("2026-12-27T19:11:00Z", 61.5, kickoff=kickoff)]
    assert len(pair_lines(pd.DataFrame(lines))[0]) == 1
    lines[1]["saved_at_utc"] = "2026-12-27T19:09:00Z"
    props, missing = pair_lines(pd.DataFrame(lines))
    assert props.empty and missing == []


def test_only_projections_from_before_the_early_save_count():
    lines = [line(EARLY, 60.5), line(LATE, 62.5)]
    later = logged(40.0, at="2027-01-02T23:17:00Z")  # 6 minutes after
    assert measure(lines, [logged(70.0), later]).iloc[0]["ours"] == 70.0
    same_run = logged(40.0, at="2027-01-02T23:15:00Z")
    assert measure(lines, [logged(70.0), same_run]).iloc[0]["ours"] == 40.0
    assert measure(lines, [later]).empty
    assert measure(lines, [logged(70.0), logged(70.0, at="2027-01-02T20:00:00Z", status=REMOVED)]).empty


def test_newer_stats_are_found_under_the_books_names():
    lines = [line(EARLY, 20.5), line(LATE, 22.5)]
    assert measure(lines, [logged(30.0, market="qb_rushing_yards")]).iloc[0]["stat"] == "qb_rushing_yards"


def make_rows(ways):
    return pd.DataFrame(
        [{"game_id": game, "way": ours, "last8_way": last8, "hours": 18.0} for game, ours, last8 in ways]
    )


def test_counts_and_the_comparison_use_the_same_props():
    rows = make_rows([("a", TOWARD, AWAY), ("a", TOWARD, TOWARD), ("b", AWAY, TOWARD), ("b", TOWARD, ""),
                      ("b", NONE, NONE), ("c", "", TOWARD)])  # fmt: skip
    found = count_moves(rows)
    assert (found[TOWARD], found[AWAY], found[NONE], found["games"]) == (3, 1, 1, 2)
    assert found["share"] == 0.75 and found["by_game"] == (1, 0, 1)
    both = compare_with_last8(rows)
    assert both["props"] == 3 and both["ours"] == both["last8"] == pytest.approx(2 / 3)
    assert both["gain"] == 0 and (both["split"], both["split_ours"]) == (2, 1)
    assert both["range"][0] < 0 < both["range"][1]


def test_thursdays_and_week_18_are_separate():
    kickoffs = {"thu": ("2027-01-01T01:15:00Z", 17), "sun": (KICKOFF, 17), "w18": ("2027-01-10T18:00:00Z", 18),
                "w16": ("2026-12-27T18:00:00Z", 16), "jan_thu": ("2027-01-08T01:15:00Z", 18)}  # fmt: skip
    rows = pd.DataFrame([{"game_id": g, "kickoff": pd.Timestamp(k), "week": w} for g, (k, w) in kickoffs.items()])
    found = {name: list(group["game_id"]) for name, group in split_groups(rows).items()}
    assert found == {"Main result": ["sun", "w18"], "Main result without Week 18": ["sun"],
                     "Week 18": ["w18"], "Week 16": ["w16"], "Thursday games": ["thu", "jan_thu"]}  # fmt: skip


def test_only_totals_are_printed(tmp_path, monkeypatch, capsys):
    log = pd.DataFrame([logged(70.0, 65.0)])
    for name in ["PROPS_LOG", "NEW_LOG"]:
        path = tmp_path / f"{name}.csv"
        log[: 1 if name == "PROPS_LOG" else 0].to_csv(path, index=False)
        monkeypatch.setattr(f"scripts.measure_line_moves.{name}", path)
    pd.DataFrame([line(EARLY, 61.25), line(LATE, 63.75)]).to_csv(tmp_path / "lines.csv", index=False)
    monkeypatch.setattr("sys.argv", ["", str(tmp_path / "lines.csv"), str(tmp_path / "out.csv")])
    main()
    printed = capsys.readouterr().out
    assert "Main result: 1 toward" in printed and "too early to judge" in printed
    assert "61.25" not in printed and "63.75" not in printed
    assert pd.read_csv(tmp_path / "out.csv")["hours"].notna().all()
