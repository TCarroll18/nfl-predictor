"""Tests for the picks page. They use made-up games, not real predictions."""

import json
from pathlib import Path

import pandas as pd
import pytest

from src.cards import UPSET_GAMES, UPSET_RIGHT, draw_card
from src.picks import (
    biggest_disagreements,
    biggest_line_gaps,
    choose_colors,
    color_distance,
    confidence_label,
    explain_pick,
    explain_qb,
    group_by_day,
    most_confident,
    picks_for_week,
)

TEAMS = {
    code: {"name": f"City {nick}", "nick": nick, "color": color, "color2": "#FFFFFF"}
    for code, nick, color in [("AAA", "Ants", "#AA0000"), ("BBB", "Bees", "#0000AA")]
}
NOW = pd.Timestamp("2026-12-27T12:00:00Z")
BEFORE = "2026-12-23T19:00:00Z"


def make_row(game_id="g1", home_prob=0.7, kickoff="2026-12-27T18:00:00Z", **changes):
    return {
        "logged_at_utc": BEFORE, "kickoff_utc": kickoff, "game_id": game_id,
        "season": 2026, "week": 16, "away_team": "AAA", "home_team": "BBB",
        "chosen_home_prob": home_prob, "default_home_prob": 0.6,
        "challenger_home_prob": 0.4,
        "away_qb": "Al", "away_qb_flags": None, "away_qb_reason": "depth chart #1",
        "home_qb": "Bo", "home_qb_flags": None, "home_qb_reason": "depth chart #1",
        "away_qb_changed_by_user": False, "home_qb_changed_by_user": False,
        "home_final_injury_statuses": True, "away_final_injury_statuses": True,
        "away_moneyline": 130.0, "home_moneyline": -150.0,
    } | changes  # fmt: skip


def make_picks(*rows, details=None, scores=None, now=NOW):
    log = pd.DataFrame(rows)
    return picks_for_week(log, 2026, 16, TEAMS, details or {}, scores or {}, now)


@pytest.mark.parametrize(
    "chance, label",
    [(50, "Toss-up"), (54, "Toss-up"), (55, "Lean"), (64, "Lean"),
     (65, "Confident"), (75, "Confident"), (76, "Strong")],
)  # fmt: skip
def test_confidence_labels(chance, label):
    assert confidence_label(chance) == label


def test_the_pick_is_the_likelier_team_and_chances_add_to_100():
    home, away = make_picks(make_row("g1", 0.704), make_row("g2", 0.295))
    assert (home.pick.nick, home.pick.chance) == ("Bees", 70)
    assert (away.pick.nick, away.pick.chance) == ("Ants", 70)
    assert away.home.chance + away.away.chance == 100


def test_disagreement_means_a_different_winner():
    agrees, disagrees = make_picks(make_row("g1", 0.6), make_row("g2", 0.4))
    assert not agrees.disagrees and "✓ Model agrees" in draw_card(agrees)
    assert disagrees.disagrees and "⚠ Model disagrees" in draw_card(disagrees)
    assert disagrees.favorite.nick == "Bees"


def test_the_record_against_the_favorite_shows_only_when_we_disagree():
    agrees, disagrees = make_picks(make_row("g1", 0.6), make_row("g2", 0.4))
    note = "right 46% of the time (76 of 166 games, 2018–2022)"
    assert note in draw_card(disagrees) and note not in draw_card(agrees)
    assert disagrees.pick.chance == 60  # the pick and its chance don't change


def test_the_record_against_the_favorite_matches_the_saved_predictions():
    games = pd.read_csv("outputs/stage6_2018_2022_predictions.csv")
    games = games[(games["neutral_site"] == 0) & (games["home_score"] != games["away_score"])]
    games = games.dropna(subset=["Betting favorite"])
    ours = games["Chosen: logistic, all inputs"] >= 0.5
    upsets = games[ours != (games["Betting favorite"] >= 0.5)]
    right = ours[upsets.index] == (upsets["home_score"] > upsets["away_score"])
    assert (int(right.sum()), len(upsets)) == (UPSET_RIGHT, UPSET_GAMES)


def test_a_missing_or_even_line_is_not_a_disagreement():
    missing, even = make_picks(
        make_row("g1", home_moneyline=None, away_moneyline=None),
        make_row("g2", home_moneyline=-110.0, away_moneyline=-110.0),
    )
    assert not missing.disagrees and "No betting line" in draw_card(missing)
    assert not even.disagrees and "it’s even" in draw_card(even)


def test_filters():
    picks = make_picks(
        make_row("same", 0.58), make_row("other", 0.45), make_row("wide", 0.85)
    )
    assert [p.game_id for p in biggest_disagreements(picks)] == ["other", "wide"]
    assert [p.game_id for p in most_confident(picks)] == ["wide"]


def test_qb_notes():
    assert explain_qb("", "depth chart #1") == ("", False)
    note, uncertain = explain_qb("last game: Joe", "depth chart #1")
    assert note == "Joe started the last game" and not uncertain
    note, uncertain = explain_qb("schedule says Joe; Questionable", "depth chart #1")
    assert "another source lists Joe" in note and uncertain
    note, _ = explain_qb("", "depth chart #2 (Joe is Out)")
    assert note == "Joe is Out"


@pytest.mark.parametrize(
    "score, words",
    [((10, 20), "✓ Pick was right"), ((20, 10), "✗ Pick was wrong"),
     ((17, 17), "Tie, so no pick was right")],
)  # fmt: skip
def test_finished_games_show_the_score_and_result(score, words):
    pick = make_picks(make_row(), scores={"g1": score})[0]
    card = draw_card(pick)
    assert f"Ants {score[0]}, Bees {score[1]}" in card
    assert words in card


def test_a_started_game_without_a_score_is_not_graded():
    pick = make_picks(make_row(), now=pd.Timestamp("2026-12-27T19:00:00Z"))[0]
    assert (pick.status, pick.result) == ("started", "")


def test_only_the_last_prediction_before_kickoff_counts():
    later = make_row(home_prob=0.8, logged_at_utc="2026-12-26T19:00:00Z")
    too_late = make_row(home_prob=0.1, logged_at_utc="2026-12-27T20:00:00Z")
    picks = make_picks(make_row(), later, too_late)
    assert [pick.home.chance for pick in picks] == [80]


def test_days_are_in_kickoff_order_with_finished_games_last():
    picks = make_picks(
        make_row("late", kickoff="2026-12-28T18:00:00Z"),
        make_row("early", kickoff="2026-12-26T18:00:00Z"),
        make_row("next", kickoff="2026-12-27T18:00:00Z"),
        scores={"early": (10, 20)},
    )
    headings = [heading for heading, _ in group_by_day(picks)]
    assert headings == [
        "Sunday, December 27", "Monday, December 28", "Finished: Saturday, December 26",
    ]  # fmt: skip


PARTS = {"elo_log_odds": 0.6, "home_field": 0.15, "qb_change": -0.3, "off_epa_gap": 0.0,
         "def_epa_gap": 0.0, "run_matchup": 0.0, "rest_gap": 0.0,
         "missing_regulars": 0.0}  # fmt: skip


def test_reasons_support_the_pick_and_name_the_right_team():
    reasons, against = explain_pick(PARTS, "Bees", "Ants", home_is_pick=True)
    assert "The Bees have the better results" in reasons[0][1]
    assert all(size > 0 for size, _ in reasons)
    assert "favors the Ants" in against[1] and against[0] < 0


def test_reasons_from_an_earlier_prediction_are_not_shown():
    saved = {"logged_at_utc": BEFORE, "log_odds_parts": PARTS, "missing": {}}
    assert make_picks(make_row(), details={"g1": saved})[0].reasons
    old = saved | {"logged_at_utc": "2026-12-22T00:00:00Z"}
    pick = make_picks(make_row(), details={"g1": old})[0]
    assert not pick.reasons and "Not saved for this prediction" in draw_card(pick)


def test_every_pair_of_teams_gets_different_colors():
    teams = json.loads(Path("outputs/teams.json").read_text())
    for away in teams.values():
        for home in teams.values():
            if away is not home:
                assert color_distance(*choose_colors(away, home)) >= 100


def test_text_from_the_log_is_escaped():
    assert "<b>Al" not in draw_card(make_picks(make_row(away_qb="<b>Al"))[0])


def make_score(home_prob=0.7, **changes):
    home = home_prob >= 0.5
    return {
        "chosen_home_prob": home_prob, "home_margin": 5.9 if home else -5.9,
        "total": 44.3, "margin_range": 16.2, "total_range": 17.6,
        "away_points": 19 if home else 25, "home_points": 25 if home else 19,
        "market_spread_line": -3.0, "market_total_line": 45.5,
    } | changes  # fmt: skip


def pick_with_score(home_prob=0.7, **changes):
    log = pd.DataFrame([make_row(home_prob=home_prob)])
    forecasts = {"g1": make_score(home_prob, **changes)}
    return picks_for_week(log, 2026, 16, TEAMS, {}, {}, NOW, forecasts)[0]


def test_card_shows_the_score_spread_and_total():
    forecast = pick_with_score().forecast
    assert forecast.score == "Bees 25, Ants 19"  # the pick comes first
    assert (forecast.spread, forecast.market_spread) == ("Bees −6", "Ants −3")
    assert (forecast.total, forecast.market_total) == ("44.5", "45.5")
    assert forecast.margin_range == "Bees by 22 to Ants by 10"
    assert forecast.total_range == "27 to 62 points"
    card = draw_card(pick_with_score())
    score = '<span class="pair">Bees 25</span>, <span class="pair">Ants 19</span>'  # a name stays with its points
    assert card.index('class="pick"') < card.index(f"Predicted: {score}")
    assert "About 8 in 10 games" in card


def test_a_close_game_still_favors_the_pick():
    forecast = pick_with_score(0.499, home_margin=-0.03, away_points=22, home_points=21).forecast
    assert forecast.spread == "Ants −0.5" and forecast.score.startswith("Ants 22")


def test_scores_that_do_not_fit_the_pick_are_hidden():
    assert pick_with_score(home_points=10).forecast is None
    log = pd.DataFrame([make_row(home_prob=0.7)])
    earlier = {"g1": make_score(0.71)}
    pick = picks_for_week(log, 2026, 16, TEAMS, {}, {}, NOW, earlier)[0]
    assert pick.forecast is None and "Predicted:" not in draw_card(pick)


def test_missing_or_even_market_lines():
    forecast = pick_with_score(market_spread_line=None, market_total_line=None).forecast
    assert forecast.market_spread == forecast.market_total == "None yet"
    assert pick_with_score(market_spread_line=0).forecast.market_spread == "Even"


def test_spread_and_total_labels_follow_the_gap():
    forecast = pick_with_score(home_margin=5.0, market_spread_line=3.0).forecast
    assert (forecast.spread_label, forecast.total_label) == ("Lean", "Toss-up")
    pick = pick_with_score(home_margin=7.5, market_spread_line=3.0, market_total_line=None)
    assert "4.5 Strong</td>" in draw_card(pick)
    assert "weren’t right more often" in draw_card(pick)


def test_total_gaps_are_over_4_points_and_widest_first():
    over, under, exactly_4, no_line = [
        pick_with_score(total=total, market_total_line=line)
        for total, line in [(44.51, 40.5), (38.0, 45.0), (44.5, 40.5), (44.5, None)]
    ]
    no_score = pick_with_score(home_points=10)
    picks = [over, exactly_4, no_line, no_score, under]
    assert biggest_line_gaps(picks, "total") == [under, over]


def test_spread_gaps_are_over_4_points_and_widest_first():
    small, wide, exactly_4, no_line = [
        pick_with_score(home_margin=6.5, market_spread_line=line) for line in [2.0, -3.0, 2.5, None]
    ]
    no_score = pick_with_score(home_points=10)
    picks = [small, exactly_4, no_line, no_score, wide]
    assert biggest_line_gaps(picks, "spread") == [wide, small]


def test_nothing_on_a_card_recommends_a_bet():
    card = draw_card(pick_with_score(0.3)).lower()
    assert "no proven edge" in card
    card = card.replace("no proven edge", "")  # the one place the word belongs
    for word in ["wager", "value", "edge", "lock", "best bet", "bet on", "take the", "cover"]:
        assert word not in card


def test_only_real_doubt_is_unconfirmed():
    doubt = make_row(home_qb_flags="no final injury status")
    new = make_row(home_qb_flags="last game: Joe")
    assert "QB unconfirmed: on the injury report" in draw_card(make_picks(doubt)[0])
    assert "QB unconfirmed" not in draw_card(make_picks(new)[0])


def test_a_correction_settles_the_doubt_and_shows_its_reason():
    flags = "schedule says Joe; Questionable; no final injury status"
    row = make_row(home_qb_flags=flags, home_qb_reason="Coach said so", home_qb_changed_by_user=True)
    card = draw_card(make_picks(row)[0])
    assert "QB unconfirmed" not in card and "Coach said so" in card
    note, uncertain = explain_qb("he is Out", "My guess", corrected=True)
    assert uncertain and "he is Out" in note
