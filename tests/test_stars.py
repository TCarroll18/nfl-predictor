"""Tests for the star ratings. Every player, line and price is made up."""

import math
import subprocess
import sys

import numpy as np
import pandas as pd
import pytest

from scripts import predict_new_props, predict_props
from src.prop_cards import Prop
from src.prop_reasons import MINUS, NEUTRAL, PLUS, STRONG_PLUS
from src.star_cards import (
    SKIP,
    count_levels,
    describe_empty,
    draw_stars,
    draw_why,
    find_crowded,
    keep_props,
    level,
    sort_props,
    write_stars,
)
from src.star_ranges import INPUTS, fit_leaning, fit_shared
from src.star_record import draw_star_record, grade_ratings, summarize_stars
from src.stars import (
    BIG,
    CORNERS,
    GONE,
    LAST8,
    FLIPPED,
    LOW,
    NO_HISTORY,
    NO_LINE,
    NO_PRICE,
    NO_QB,
    NOT_RATED,
    OLD,
    REPLACING,
    add_ratings,
    find_base,
    find_lines,
    is_flipped,
    is_worse,
    keep_new,
    last_ratings,
    pick_reasons,
    rate_all,
    score_matchup,
)

GAME = "2099_17_AAA_BBB"
KICKOFF = pd.Timestamp("2099-01-03T18:00:00Z")
NOW = KICKOFF - pd.Timedelta(minutes=50)
FIRST, LAST = "2099-01-02T23:40:00Z", "2099-01-03T17:05:00Z"
UPCOMING = pd.DataFrame([{"game_id": GAME, "kickoff_utc": KICKOFF, "season": 2099, "week": 17}])


def make_model(leaning=False):
    random = np.random.default_rng(0)
    projection = random.uniform(5, 90, 4000)
    actual = np.clip(np.sqrt(projection) + random.normal(0, 1.5, 4000), 0, None) ** 2
    if not leaning:
        return fit_shared(projection, actual)
    inputs = pd.DataFrame(0.0, index=range(4000), columns=INPUTS).assign(our_margin=random.normal(0, 6, 4000))
    actual = np.clip(np.sqrt(actual) + inputs["our_margin"] * 0.1, 0, None) ** 2
    return fit_leaning(projection, actual, inputs)


SHARED, LEANING = make_model(), make_model(leaning=True)


def player(**changes):
    row = {"game_id": GAME, "player_id": "p", "team": "AAA", "position": "WR", "group": "main", "market": "receiving_yards",
           "projection": 60.0, "last8_average": 60.0, "last8_carries": 0.0, "times": 1.0, "replacing": False,
           "player": "Al", **dict.fromkeys(INPUTS, 0.0)}  # fmt: skip
    row |= changes
    return row | {"plain": changes.get("plain", row["projection"] / row["times"])}


def saved(line, when=LAST, over=-110, under=-110, market="receiving_yards", books=("a", "b"), player_id="p"):
    return [{"saved_at_utc": when, "kickoff_utc": "2099-01-03T18:00:00Z", "game_id": GAME, "player_id": player_id,
             "market": market, "book": book, "line": line, "matched": True, "over_price": over, "under_price": under}
            for book in books]  # fmt: skip


def rate_one(row, lines, label="", found=None, model=SHARED, unconfirmed=(), hidden=(), now=NOW):
    ranges = {"version": "v", "models": {row["market"]: model}}
    table = pd.DataFrame(lines) if lines else None
    return rate_all(pd.DataFrame([row]), ranges, table, lambda _: found, lambda *_: label, set(unconfirmed),
                    dict.fromkeys(hidden, "why"), UPCOMING, "c", now).iloc[0]  # fmt: skip


# --- The rules -----------------------------------------------------------------------------


@pytest.mark.parametrize("chance, stars", [(0.5, 1), (0.5499, 1), (0.55, 2), (0.6, 3), (0.65, 4), (0.6999, 4), (0.7, 5), (0.9, 5)])
def test_base_stars_come_from_the_chance(chance, stars):
    assert find_base(chance) == stars


def test_the_side_is_the_better_chance_and_not_the_projection():
    over, under = rate_one(player(), saved(30.5)), rate_one(player(), saved(110.5))
    assert (over["side"], under["side"]) == ("over", "under")
    assert min(over["chance"], under["chance"]) > 0.6
    # A bad matchup for him, in the range itself: the projection is over and the range isn't.
    leans = rate_one(player(our_margin=-14.0), saved(55.5), model=LEANING)
    assert leans["side"] == "under" and leans["reasons"] == "our_margin"


def test_matchup_half_star_depends_on_our_side():
    assert score_matchup(PLUS, "over") == score_matchup(MINUS, "under") == 0.5
    assert score_matchup(STRONG_PLUS, "under") == -0.5
    assert score_matchup(NEUTRAL, "over") == score_matchup("", "over") == 0
    plain, helped = (rate_one(player(), saved(52.5), label=label) for label in ["", PLUS])
    assert helped["stars"] == plain["stars"] + 0.5 and helped["stars_plain"] == plain["stars"]


@pytest.mark.parametrize("price, worse", [(-110, False), (-130, False), (-131, True), (-200, True), (100, False), (150, False)])
def test_only_a_price_past_minus_130_costs_a_star(price, worse):
    assert is_worse(price) == worse


def test_the_best_price_at_the_line_is_used():
    lines = saved(30.5, over=-150, books=("a", "b")) + saved(30.5, over=-125, books=("c",)) + saved(20.5, over=105, books=("d",))
    row = rate_one(player(), lines)
    assert row["best_price"] == -125 and row["price_off"] == 0
    assert rate_one(player(), saved(30.5, over=-150))["price_off"] == -1


@pytest.mark.parametrize("first, last, off", [(35.5, 30.5, -1), (25.5, 30.5, 0), (30.5, 30.5, 0)])
def test_a_line_that_moved_away_from_our_side_costs_a_star(first, last, off):
    row = rate_one(player(), saved(first, FIRST) + saved(last))
    assert row["side"] == "over" and row["line_off"] == off
    mirrored = rate_one(player(), saved(220 - first, FIRST) + saved(220 - last))
    assert mirrored["side"] == "under" and mirrored["line_off"] == off


def test_deductions_add_up_and_never_go_below_one_star():
    row = rate_one(player(questionable=1.0), saved(35.5, FIRST) + saved(30.5, over=-200), label=MINUS)
    assert (row["price_off"], row["questionable_off"], row["line_off"], row["matchup"]) == (-1, -1, -1, -0.5)
    assert row["stars"] == max(1, row["base"] - 3.5)
    even = rate_one(player(questionable=1.0), saved(58.5, over=-200, under=-200))
    assert even["stars"] == 1


def test_five_stars_is_the_most():
    row = rate_one(player(), saved(12.5), label=PLUS)
    assert row["base"] == 5 and row["matchup"] == 0.5 and row["stars"] == 5


def test_a_leaning_range_skips_the_matchup_and_questionable():
    row = rate_one(player(questionable=1.0), saved(30.5), label=PLUS, model=LEANING)
    assert row["matchup"] == 0 and row["questionable_off"] == 0


def test_newer_stats_show_the_matchup_without_scoring_it():
    row = rate_one(player(market="rb_receptions", position="RB", projection=4.0), saved(2.5, market="receptions"), label=PLUS)
    assert row["skip"] == "" and row["matchup"] == 0 and row["line"] == 2.5


def test_an_adjustment_moves_the_whole_range():
    plain = rate_one(player(plain=60.0), saved(66.5))
    boosted = rate_one(player(plain=60.0, times=1.1, projection=66.0), saved(66.5))
    assert boosted["high"] == pytest.approx(plain["high"] * 1.1, abs=0.1)
    assert boosted["chance"] < plain["chance"]  # the under, on a higher range


def test_a_reason_says_when_there_is_none_of_something():
    leans = pd.Series({"missing": 0.05, "our_margin": -0.2, "wind": 0.01})
    inputs = pd.Series({"missing": 0.0, "our_margin": -7.0, "wind": 12.0})
    assert pick_reasons(leans, inputs, "over") == ["nobody_missing", "wind"]
    assert pick_reasons(leans, inputs, "under") == ["our_margin"]


# --- Skip ----------------------------------------------------------------------------------


def test_every_reason_to_skip():
    def skip(row=None, lines=None, **options):
        found = rate_one(row or player(), saved(45.5) if lines is None else lines, **options)
        assert math.isnan(found["stars"]) == (found["skip"] != "")
        return found["skip"]

    assert skip() == ""
    assert skip(player(replacing=True)) == REPLACING
    assert skip(unconfirmed=[(GAME, "AAA")]) == NO_QB
    assert skip(unconfirmed=[(GAME, "BBB")]) == ""  # the opponent's QB
    assert skip(player(group="expanded role"), hidden=[(GAME, "p")]) == NO_HISTORY
    assert skip(lines=[]) == NO_LINE
    assert skip(lines=saved(45.5, player_id="someone else")) == NO_LINE
    assert skip(lines=saved(45.5, "2099-01-02T17:00:00Z")) == OLD
    assert skip(lines=saved(30.5, over=None)) == NO_PRICE


def test_qb_rushing_is_saved_but_not_rated():
    row = rate_one(player(market="qb_rushing_yards", position="QB"), saved(30.5, market="rushing_yards"))
    assert row["skip"] == NOT_RATED and row["stars"] >= 1 and row["chance"] > 0.5


def test_lines_from_the_future_or_after_kickoff_never_count():
    late = saved(99.5, "2099-01-03T18:00:00Z") + saved(88.5, "2099-01-03T17:30:00Z")
    found = find_lines(pd.DataFrame(saved(30.5) + late), NOW)
    assert found[GAME, "p", "receiving_yards"]["line"] == 30.5


# --- Tags ----------------------------------------------------------------------------------


def test_tags_are_tracked_and_change_no_stars():
    row = rate_one(player(last8_average=20.0), saved(30.5), found={"corners_share": 0.024})
    plain = rate_one(player(), saved(30.5))
    assert row["tags"].split("|") == [BIG, LAST8, CORNERS] and row["stars"] == plain["stars"]
    back = player(market="rushing_yards", position="RB", last8_carries=11.9)
    assert LOW in rate_one(back, saved(45.5, market="rushing_yards"))["tags"]
    assert LOW not in rate_one(back | {"last8_carries": 12.0}, saved(45.5, market="rushing_yards"))["tags"]


def test_a_range_that_leans_the_other_way_is_tagged_as_flipped():
    assert is_flipped("under", 56.1, 51.5) and is_flipped("over", 32.0, 34.5)
    assert not is_flipped("over", 56.1, 51.5) and not is_flipped("under", 2.5, 2.5)
    leans = rate_one(player(our_margin=-14.0), saved(55.5), model=LEANING)
    assert leans["side"] == "under" and FLIPPED in leans["tags"]
    assert FLIPPED not in rate_one(player(), saved(30.5))["tags"]


@pytest.mark.parametrize("script", ["save_prop_lines", "predict_props", "predict_new_props", "save_quick_picks", "save_prop_results"])
def test_broken_star_code_cant_stop_the_other_steps(script):
    code = f"import sys; sys.modules.update(dict.fromkeys(['src.stars', 'src.star_ranges'])); import scripts.{script}"
    subprocess.run([sys.executable, "-c", code], check=True, timeout=60)


def test_broken_star_code_only_warns_after_projections_are_saved(monkeypatch, capsys):
    for name in ["src.stars", "src.star_ranges"]:
        monkeypatch.setitem(sys.modules, name, None)
    predict_props.hand_over_for_stars(None, None, None, None, None, None, None)
    predict_new_props.hand_over_for_stars(None, {})
    assert capsys.readouterr().out.count("star ratings") == 2


# --- Saving --------------------------------------------------------------------------------


def test_only_changes_are_saved_and_a_dropped_player_becomes_skip(tmp_path):
    rows = pd.DataFrame([rate_one(player(), saved(45.5))])
    path = tmp_path / "log.csv"
    rows.to_csv(path, index=False)
    log, later = pd.read_csv(path), NOW + pd.Timedelta(minutes=10)
    same = pd.DataFrame([rate_one(player(), saved(45.5), now=later)])
    assert keep_new(same, log, UPCOMING, "c2", later).empty
    moved = pd.DataFrame([rate_one(player(), saved(47.5), now=later)])
    assert keep_new(moved, log, UPCOMING, "c2", later)["line"].tolist() == [47.5]
    gone = keep_new(same.iloc[:0], log, UPCOMING, "c2", later)
    assert gone["skip"].tolist() == [GONE] and gone["stars"].isna().all()


def test_only_the_last_rating_before_kickoff_counts():
    row = rate_one(player(), saved(45.5))
    late = row.copy()
    late["rated_at_utc"], late["line"] = "2099-01-03T18:00:00Z", 99.5
    found = last_ratings(pd.DataFrame([row, late]))
    assert found[GAME, "p", "receiving_yards"]["line"] == 45.5


# --- The page ------------------------------------------------------------------------------


def make_prop(stars=0.0, skip="", side="over", chance=0.6, game="g", market="receiving_yards", projection=60.0, line=45.5,
              label="", **rating):  # fmt: skip
    about = {"low": 30.0, "high": 80.0, "projection": projection, "base": 4, "matchup": 0, "price_off": 0, "questionable_off": 0,
             "line_off": 0, "reasons": "", "tags": "", "range_version": "A"}  # fmt: skip
    return Prop("Al", "AAA", "WR", market, projection, 50.0, line, 3, False, "", "", game, "p", label=label, skip=skip,
                stars=stars, side="" if skip else side, chance=chance, rating=about | rating)  # fmt: skip


def test_half_stars_go_with_the_whole_star_below_and_skip_comes_last():
    props = [make_prop(skip="No line"), make_prop(4, chance=0.66), make_prop(4.5), make_prop(5), make_prop(4, chance=0.69)]
    assert [level(p) for p in props] == [SKIP, 4, 4, 5, 4]
    assert count_levels(props) == {5: 1, 4: 3, 3: 0, 2: 0, 1: 0, SKIP: 1}
    assert [(p.stars, p.chance) for p in sort_props(props)[:4]] == [(5, 0.6), (4.5, 0.6), (4, 0.69), (4, 0.66)]
    assert sort_props(props)[-1].skip


def test_an_empty_level_points_to_the_next_one_down():
    counts = {5: 0, 4: 0, 3: 2, 2: 1, 1: 0, SKIP: 9}
    assert describe_empty([5], counts) == ("No 5-star props right now.", 3)
    assert describe_empty([5, 4], counts) == ("No 5-star or 4-star props right now.", 3)
    assert describe_empty([1], counts)[1] is None and describe_empty([SKIP], counts)[1] is None


def test_side_and_matchup_filters():
    props = [make_prop(4, label=PLUS), make_prop(3, side="under", label=MINUS), make_prop(skip="Not rated", label=NEUTRAL)]
    assert keep_props(props, side="over") == [props[0], props[2]]  # unrated: the side our projection is on
    assert keep_props(props, matchup="minus") == [props[1]] and keep_props(props, "over", "neutral") == [props[2]]


def test_three_strong_picks_in_one_game_are_a_warning():
    props = [make_prop(4), make_prop(4.5), make_prop(5), make_prop(4, game="h"), make_prop(3.5)]
    assert find_crowded(props) == {"g": 3}


def test_stars_are_written_for_eyes_and_screen_readers():
    assert write_stars(4.5) == "★★★★½" and write_stars(1) == "★"
    assert 'aria-label="4.5 stars, under"' in draw_stars(make_prop(4.5, side="under"))
    assert "Skip: No line" in draw_stars(make_prop(skip="No line"))
    assert ">Not rated<" in draw_stars(make_prop(skip="Not rated"))


def test_the_open_row_explains_everything_except_the_chance():
    prop = make_prop(3.5, side="under", chance=0.6789, label=MINUS, matchup=0.5, price_off=-1, tags="Big disagreement")
    text = draw_why(prop)
    for words in ["Projection is over, but his range leans under.", "30 to 80 yards", "Tougher matchup supports the under", "+½",
                  "worse than −130", "Big disagreement", "not from beating real lines", "★★★½ Under"]:  # fmt: skip
        assert words in text, words
    assert "%" not in text and "67.9" not in text and "0.67" not in text
    assert "4 points too confident" in draw_why(make_prop(5, market="passing_yards"))
    assert "Kept between 1 and 5" in draw_why(make_prop(5, label=PLUS, base=5, matchup=0.5))
    reasons = draw_why(make_prop(4, range_version="B", reasons="our_margin|workload"))
    assert "Biggest reasons: the expected margin and his expected workload" in reasons


def test_a_rating_for_other_numbers_is_not_shown():
    row = rate_one(player(), saved(45.5))
    ratings = last_ratings(pd.DataFrame([row]))
    prop = Prop("Al", "AAA", "WR", "receiving_yards", 60.0, 60.0, 45.5, 2, False, "", "", GAME, "p")
    assert add_ratings([prop], ratings)[0].stars == row["stars"]
    for changed in [{"line": 46.5}, {"projection": 61.0}, {"line": None}]:
        other = Prop(**(vars(prop) | changed))
        assert add_ratings([other], ratings)[0].skip == "Not rated yet"


# --- The record ----------------------------------------------------------------------------


def test_the_record_grades_our_side_and_keeps_groups_apart():
    rows = [rate_one(player(player_id=name, group=group), saved(line, player_id=name))
            for name, group, line in [("win", "main", 30.5), ("loss", "main", 30.5), ("push", "main", 30), ("out", "main", 30.5),
                                      ("extra", "expanded role", 30.5)]]  # fmt: skip
    rows.append(rate_one(player(player_id="qb", market="qb_rushing_yards"), saved(30.5, market="rushing_yards", player_id="qb")))
    results = {GAME: {name: {"receiving_yards": yards} for name, yards in [("win", 40), ("loss", 10), ("push", 30), ("extra", 40)]}
               | {"out": None}}  # fmt: skip
    graded = grade_ratings(pd.DataFrame(rows), results, {GAME: {"qb": {"rushing_yards": 50}}})
    assert dict(zip(graded["result"], graded["skip"])).keys() == {"win", "loss", "push", ""}
    found = summarize_stars(graded)
    assert (found["all"]["wins"], found["all"]["losses"], found["all"]["pushes"], found["did_not_play"]) == (1, 1, 1, 1)
    assert found["expanded"]["wins"] == 1 and found["all"]["too_early"]
    assert sum(sides["results"] for sides in found["stars"].values()) == 2
    assert found["sides"]["Overs"]["results"] == 2 and found["sides"]["Unders"]["results"] == 0
    text = draw_star_record(found)
    assert found["top"]["results"] == sum(found["stars"][name]["results"] for name in ["5★", "4★"])
    assert "Top picks (4★ and 5★)" in text and "Flipped side" in text
    assert "Too early to judge" in text and "without the matchup half star" in text


def test_nothing_graded_yet_has_an_empty_record():
    graded = grade_ratings(pd.DataFrame([rate_one(player(), saved(45.5))]), {}, {})
    assert graded.empty and summarize_stars(graded)["all"]["results"] == 0
