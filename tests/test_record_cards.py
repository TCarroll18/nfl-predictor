"""Tests for how the Track record page words its results. All games are made up."""

import pandas as pd

from src.lines import COLUMNS, add_results, find_share, summarize
from src.record_cards import (
    describe_line,
    describe_share,
    draw_against_market,
    draw_difference,
    draw_finished,
    draw_summaries,
    write_margin,
)
from tests.test_picks import make_picks, make_row


def make_games(*rows):
    return add_results(pd.DataFrame(rows, columns=COLUMNS))


def describe(*row):
    return describe_line(make_games(("g1", *row)).to_dict("records")[0], "Bees", "Ants")


def test_every_percentage_has_its_range_games_and_warning():
    text = " ".join(describe_share(find_share(5, 4), break_even=True))
    for words in ["55.6%", "95% range 27% to 81%", "9 games", "52.4%", "Too early to judge"]:
        assert words in text, words
    enough = " ".join(describe_share(find_share(60, 40)))
    assert "100 games" in enough and "Too early" not in enough and "52.4%" not in enough
    assert describe_share(find_share(0, 0)) == ["None yet"]


def test_spreads_name_the_favorite():
    assert write_margin(3.04, "Bees", "Ants") == "Bees −3.0"
    assert write_margin(-5.5, "Bees", "Ants") == "Ants −5.5"
    assert write_margin(0, "Bees", "Ants") == "Even"


def test_one_game_shows_its_side_and_result():
    assert describe("spread", 1.0, 3.0, 2, 3.0) == (
        "Ours: Bees −1.0<br>Market: Bees −3.0<br>Our side: Ants +3 (Lean)<br>✓ Win"
    )
    assert describe("total", 47.0, 44.0, 44, None).endswith("Our side: Over 44 (Lean)<br>Push")
    assert describe("total", 47.0, None, 44, 45.0) == "Ours: 47.0<br>No line when logged"
    assert describe("total", 44.0, 44.0, 40, None).endswith("On the line, so no side")
    assert describe_line(None, "Bees", "Ants") == "Not logged"


def test_a_tied_game_shows_all_three_results():
    picks = make_picks(make_row("g1", 0.7), scores={"g1": (20, 20)})
    games = make_games(("g1", "spread", 5.0, 3.0, 0, 3.0), ("g1", "total", 38.0, 44.0, 40, 44.0))
    html = draw_finished(picks, games)
    assert "Bees 70%<br>Confident<br>Tie" in html
    assert "Our side: Bees −3 (Lean)<br>✗ Loss" in html and "Our side: Under 44 (Strong)<br>✓ Win" in html


def test_strong_is_only_called_better_when_luck_is_unlikely():
    def compare(strong, toss_up):
        return draw_difference(find_share(*strong), find_share(*toss_up))

    assert "Strong did better" in compare((160, 40), (100, 100))
    assert "Strong did worse" in compare((100, 100), (160, 40))
    assert "No clear difference" in compare((52, 48), (50, 50))
    assert "Too early to judge" in compare((99, 0), (50, 50))
    assert "once both have results" in compare((0, 0), (5, 5))


def test_nothing_breaks_when_no_game_had_a_line():
    empty = summarize(make_games())
    assert "No finished games had a line" in draw_against_market(empty)
    assert draw_summaries(0, 0, empty, empty).count("None yet") == 3
