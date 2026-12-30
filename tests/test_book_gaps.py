"""Tests for the out-of-step sportsbooks measurement. Every line here is made up."""

import pandas as pd
import pytest

from scripts.measure_book_gaps import keep_first, measure, summarize

EARLY, LATE = "2026-12-31T17:00:00Z", "2026-12-31T23:00:00Z"
KICKOFF = "2027-01-01T01:15:00Z"


def rows(lines, saved=EARLY, market="receiving_yards", prices=(-110, -110), player="A"):
    return [
        {"saved_at_utc": saved, "kickoff_utc": KICKOFF, "game_id": "G", "season": 2026, "week": 17,
         "book": f"book{i}", "market": market, "player": player, "player_id": player, "matched": True,
         "line": line, "over_price": prices[0], "under_price": prices[1]}
        for i, line in enumerate(lines)
    ]  # fmt: skip


def run(table, actual=None):
    results = {} if actual is None else {"G": {"A": actual}}
    return measure(pd.DataFrame(table), results)


def yards(number):
    return {"receiving_yards": number, "receptions": number}


def test_exactly_three_yards_counts_and_under_three_does_not():
    assert len(run(rows([47.5, 50.5, 50.5, 50.5]))[1]) == 1
    assert len(run(rows([48.5, 50.5, 50.5, 50.5]))[1]) == 0


def test_a_full_catch_counts_and_half_a_catch_does_not():
    assert len(run(rows([4.5, 5.5, 5.5, 5.5], market="receptions"))[1]) == 1
    assert len(run(rows([5.0, 5.5, 5.5, 5.5], market="receptions"))[1]) == 0


@pytest.mark.parametrize("line, kickoff, cases", [
    (243.5, KICKOFF, 1), (244.5, KICKOFF, 0),  # 7 and 6 yards away
    (247.5, "2026-12-29T01:15:00Z", 1), (248.5, "2026-12-29T01:15:00Z", 0),  # Week 16 keeps 3
])  # fmt: skip
def test_passing_needs_seven_yards_from_december_31(line, kickoff, cases):
    table = rows([line, 250.5, 250.5, 250.5], saved="2026-12-28T17:00:00Z", market="passing_yards")
    assert len(run([row | {"kickoff_utc": kickoff} for row in table])[1]) == cases


def test_three_other_books_are_needed_and_a_book_is_not_in_its_own_median():
    assert run(rows([40.5, 50.5, 50.5]))[0].empty
    cases = run(rows([40.5, 50.5, 52.5, 60.5]))[1]
    assert cases.set_index("book").loc["book0", "others"] == 52.5


@pytest.mark.parametrize("line, actual, result", [
    (45.5, 48, "won"), (45.5, 40, "lost"), (45, 45, "push"),  # below the others, so over
    (55.5, 52, "won"), (55.5, 60, "lost"),  # above the others, so under
])  # fmt: skip
def test_the_others_side_is_graded_at_the_out_of_step_line(line, actual, result):
    cases = run(rows([line, 50.5, 50.5, 50.5]), yards(actual))[1]
    assert cases["result"].tolist() == [result]


def test_players_who_did_not_play_or_have_no_stats_are_left_out():
    table = pd.DataFrame(rows([45.5, 50.5, 50.5, 50.5]))
    assert measure(table, {"G": {"A": None}})[1]["result"].tolist() == ["didn't play"]
    cases = measure(table, {})[1]
    assert cases["result"].tolist() == ["no stats yet"] and "rate" not in summarize(cases)


def test_break_even_uses_the_price_of_the_side_the_others_favor():
    over = run(rows([45.5, 50.5, 50.5, 50.5], prices=(-150, 120)))[1]
    under = run(rows([55.5, 50.5, 50.5, 50.5], prices=(-150, 120)))[1]
    assert over["break_even"].iloc[0] == pytest.approx(0.6)
    assert under["break_even"].iloc[0] == pytest.approx(100 / 220)


def test_the_line_with_the_closest_prices_is_used():
    extra = rows([30.5], prices=(-400, 280)) + rows([20.5], prices=(-900, None))
    checked, cases = run(extra + rows([50.5] * 4))
    assert len(checked) == 4 and cases.empty


def test_moves_are_seen_from_each_side():
    table = rows([45.5, 50.5, 50.5, 50.5]) + rows([48.5, 49.5, 49.5, 49.5], saved=LATE)
    case = run(table)[1].iloc[0]
    assert (case["book_way"], case["others_way"]) == ("toward", "toward")
    table = rows([45.5, 50.5, 50.5, 50.5]) + rows([44.5, 50.5, 50.5, 50.5], saved=LATE)
    case = keep_first(run(table)[1]).iloc[0]
    assert (case["book_way"], case["others_way"]) == ("away", "none")


def test_the_same_gap_in_two_saves_is_counted_once_at_the_first():
    cases = run(rows([45.5, 50.5, 50.5, 50.5]) + rows([45.5, 50.5, 50.5, 50.5], saved=LATE))[1]
    once = keep_first(cases)
    assert len(cases) == 2 and once["saved_at_utc"].tolist() == [EARLY]


def test_lines_saved_at_kickoff_never_count():
    assert run(rows([45.5, 50.5, 50.5, 50.5], saved=KICKOFF))[0].empty


def test_a_small_count_is_too_early_and_its_range_is_not_too_narrow():
    found = summarize(run(rows([45.5, 50.5, 50.5, 50.5]), yards(60))[1])
    assert found["too_early"] and found["range"][0] < 0.5
