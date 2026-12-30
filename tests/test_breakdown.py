"""Tests for the game breakdown. They use made-up games."""

import re

import pandas as pd
import pytest

from src.breakdown import (
    Extra,
    Gap,
    beats_break_even,
    collect_extras,
    describe_signal,
    find_gaps,
    strongest_lean,
)
from src.cards import draw_card, draw_lean, say_confidence, say_gap
from src.lines import GAPS
from src.picks import brightness, group_by_day, stand_out
from src.record import LABELS
from tests.test_injury_report import make_player
from tests.test_picks import BEFORE, PARTS, make_picks, make_row, pick_with_score


def record(low, rate=0.6, games=200):
    return {"wins": 120, "losses": 80, "pushes": 3, "games": games, "rate": rate,
            "low": low, "high": 0.7, "too_early": games < 100}  # fmt: skip


def backtest(low, **options):
    groups = dict.fromkeys(GAPS, record(low, **options))
    return {"spread": {"by_gap": groups}, "total": {"by_gap": groups}}


def gap(what, size):
    return Gap(what, "", "", size, "")


# --- Our side of each line ---


def our_side(pick):
    """The words of the "Our side" line on the closed card."""
    line = re.search(r'<p class="ours sides">(.*?)</p>', draw_card(pick))
    return re.sub(r"\s+", " ", re.sub("<[^>]+>", " ", line.group(1))).strip() if line else None


def test_the_card_names_our_side_of_each_line():
    # The Bees (home) are picked by 5.9, and our total is 1.2 under the market's.
    pick = pick_with_score(market_spread_line=7.5)
    total = f"{pick.forecast.exact_market_total:g}"
    assert our_side(pick) == (  # not the team we pick to win
        f"Our side: Ants +7.5 (1.6 points from the market) Under {total} (1.2 points from the market)"
    )
    assert "Bees −3 (2.9 points from the market)" in our_side(pick_with_score(market_spread_line=3.0))


def test_our_side_when_a_line_is_missing_equal_or_borrowed():
    assert our_side(pick_with_score(market_spread_line=None, market_total_line=None)) is None
    pick = pick_with_score()
    same = pick_with_score(market_spread_line=pick.forecast.margin, market_total_line=None)
    assert our_side(same) == "Our side: none on the spread"
    borrowed = our_side(pick_with_score(total_used="market"))
    assert "Bees +3" in borrowed and "Under" not in borrowed and "total" not in borrowed
    # Both round to 6, but the grading uses the exact numbers, so there is a side.
    assert our_side(pick_with_score(market_spread_line=6.0, market_total_line=None)) == (
        "Our side: Ants +6 (0.1 points from the market)"
    )
    assert say_gap(3.02, 3.0) == "under 0.1 points from the market"


def test_the_card_says_its_label_is_about_winning():
    assert [say_confidence(name) for name in LABELS] == [
        "Toss-up", "Lean to win", "Confident to win", "Strong to win"
    ]  # fmt: skip
    pick = pick_with_score()
    assert f'<span class="label">{say_confidence(pick.confidence)}</span>' in draw_card(pick)
    assert pick.confidence in LABELS  # the label the record page grades is unchanged


# --- The strongest lean ---


@pytest.mark.parametrize(
    "chance, spread, total, expected",
    [
        (4.9, 1.9, 1.9, None),  # nothing is clear
        (5.0, 1.9, 1.9, "Win chance"),
        (4.9, 2.0, 1.9, "Spread"),
        (9.0, 1.0, 3.7, "Total"),  # 9 percentage points count as 3.6
        (9.0, 1.0, 3.5, "Win chance"),
        (4.9, 1.9999999999, 0.0, "Spread"),  # 2, as the computer stores it
    ],
)
def test_the_widest_clear_gap_wins(chance, spread, total, expected):
    lean = strongest_lean([gap("Win chance", chance), gap("Spread", spread), gap("Total", total)])
    assert (lean and lean.what) == expected


def test_gaps_are_told_from_the_picks_side():
    # The Bees (home) are picked at 70%, by 5.9. The market has the Ants by 3.
    chance, spread, total = find_gaps(pick_with_score())
    assert spread.ours == "Bees −5.9" and spread.market == "Bees +3.0"
    assert "we rate the Bees 8.9 points better" in spread.lean and spread.label == "Strong"
    assert total.lean == "ours is 1.2 points lower than the market’s"
    assert chance.ours == "70.0%" and "we give the Bees" in chance.lean
    # The Ants (away) are picked, but the market likes them even more.
    away = find_gaps(pick_with_score(0.3, market_spread_line=-9.0))[1]
    assert away.ours == "Ants −5.9" and away.market == "Ants −9.0"
    assert "we rate the Bees 3.1 points better" in away.lean


def test_missing_numbers_are_left_out():
    no_lines = pick_with_score(market_spread_line=None, market_total_line=None)
    assert [g.what for g in find_gaps(no_lines)] == ["Win chance"]
    borrowed = pick_with_score(total_used="market")
    assert "Total" not in [g.what for g in find_gaps(borrowed)]
    nothing = make_picks(make_row(home_moneyline=None, away_moneyline=None))[0]
    assert find_gaps(nothing) == [] and "no market line to compare" in draw_card(nothing)


def test_effects_on_the_win_chance_are_never_just_points():
    saved = {"logged_at_utc": BEFORE, "log_odds_parts": PARTS, "missing": {}}
    card = draw_card(make_picks(make_row(), details={"g1": saved})[0])
    assert re.search(r"\(adds about \d+ percentage points? to the win chance\)", card)
    assert re.search(r"\(takes about \d+ percentage points? off the win chance\)", card)
    assert not re.search(r"about \d+ points", card)


# --- Whether it is proven ---


def test_only_a_whole_range_above_break_even_is_proven():
    assert beats_break_even(record(0.525))
    assert not beats_break_even(record(0.523)) and not beats_break_even(None)
    lean = find_gaps(pick_with_score())
    assert "No proven edge" in draw_lean(lean, backtest(0.52))
    assert "No proven edge" in draw_lean(lean, {})  # no backtest saved
    assert "No proven edge" not in draw_lean(lean, backtest(0.53))
    # The win chance has no record against the odds, so it can never be proven.
    chance = [Gap("Win chance", "", "", 30, "")]
    assert "No proven edge" in draw_lean(chance, backtest(0.53))
    assert "No clear lean" in draw_lean([gap("Spread", 1)], backtest(0.53))


def test_the_track_record_uses_the_groups_and_says_when_it_is_too_early():
    card = draw_card(pick_with_score(), extra=Extra(backtest=backtest(0.5)))
    assert "Spread, more than 4 points</td><td>120-80-3" in card
    assert "Total, under 2 points" in card and "No record against the odds yet" in card
    assert "Strong gaps weren’t right more often" in card
    early = draw_card(pick_with_score(), extra=Extra(backtest=backtest(0.5, games=40)))
    assert "Too early to judge (40 games)" in early and "60.0%" not in early


# --- Labels and signals ---


def row(**changes):
    return {"game_id": "g1", "kickoff_utc": "2026-12-27T18:00:00Z", "signal": "wind",
            "logged_at_utc": "2026-12-27T12:00:00Z", "saved_at_utc": "2026-12-27T12:00:00Z",
            "is_on": True, "side": "under", "line": 45.5, "label": "not proven",
            "wind_knots": 13.0} | changes  # fmt: skip


def test_the_last_row_before_kickoff_counts():
    late = {"logged_at_utc": "2026-12-27T19:00:00Z", "saved_at_utc": "2026-12-27T19:00:00Z"}
    rows = pd.DataFrame([row(wind_knots=20.0), row(wind_knots=13.0), row(wind_knots=30.0, **late)])
    signals = pd.DataFrame([row(), row(signal="new_qb"), row(signal="new_qb", is_on=False)])
    extra = collect_extras(["g1", "g2"], rows, signals)
    assert extra["g1"].wind_knots == 13 and extra["g1"].windy_mph == 15
    assert [s["signal"] for s in extra["g1"].signals] == ["wind"]
    assert extra["g2"].windy_mph is None and not extra["g2"].signals
    assert collect_extras(["g1"])["g1"].windy_mph is None  # nothing saved


def test_labels_only_show_when_they_apply():
    plain = draw_card(pick_with_score(), extra=Extra(wind_knots=12.9))
    assert 'class="tags"' not in plain and "Wind" not in plain
    players = [make_player(f"Al {name}", first_out_at_utc=BEFORE) for name in ["Fox", "<Elk>", "Yak"]]
    saved = {"logged_at_utc": BEFORE, "log_odds_parts": PARTS, "missing": {"AAA": players}}
    now = pd.Timestamp(BEFORE) + pd.Timedelta(hours=1)
    doubt = make_row(home_qb_flags="Questionable")
    card = draw_card(make_picks(doubt, details={"g1": saved}, now=now)[0], extra=Extra(wind_knots=13))
    face = card.split("</summary>")[0]
    for words in ["Wind 15 mph", "? QB unconfirmed: BBB", "Newly out, AAA: Fox, &lt;Elk&gt; +1"]:
        assert words in face, words
    assert "Al Yak</strong> (AAA) is newly out" in card


@pytest.mark.parametrize(
    "changes, expected",
    [
        ({}, "points to under 45.5"),
        ({"line": None}, "points to the under"),
        ({"side": "BBB", "line": 3.5}, "points to the Bees at −3.5"),  # home, favored
        ({"side": "AAA", "line": 3.0}, "points to the Ants at +3"),
        ({"side": "AAA", "line": 0.0}, "points to the Ants at even"),
        ({"side": "AAA", "line": None}, "points to the Ants against the spread"),
    ],
)
def test_signals_say_which_side_they_point_to(changes, expected):
    assert describe_signal(row(**changes), pick_with_score()) == expected


def test_a_signal_against_our_total_says_so():
    higher = pick_with_score(total=50.0)
    assert "Our total points the other way" in draw_card(higher, extra=Extra(signals=[row()]))
    card = draw_card(pick_with_score(), extra=Extra(signals=[row()]))
    assert "Not proven" in card and "Our total points the other way" not in card
    assert "Our models don’t use them" in card


# --- The card ---


@pytest.mark.parametrize("background", ["#ffffff", "#13241C"])
def test_the_edge_color_always_stands_out(background):
    for color in ["#000000", "#ffffff", "#ffb612", "#0b162a", "#808080"]:
        light, dark = sorted([brightness(stand_out(color, background)), brightness(background)], reverse=True)
        assert (light + 0.05) / (dark + 0.05) >= 3


def test_games_to_play_come_before_started_and_finished_ones():
    picks = make_picks(
        make_row("started", kickoff="2026-12-27T11:00:00Z"), make_row("next"),
        make_row("over", kickoff="2026-12-26T18:00:00Z"), scores={"over": (1, 2)},
    )  # fmt: skip
    assert [games[0].game_id for _, games in group_by_day(picks)] == ["next", "started", "over"]
