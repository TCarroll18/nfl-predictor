"""Tests for "Not enough history". Every player here is made up."""

import io
import json

import pandas as pd
import pytest

from scripts import predict_props
from scripts.check_hidden_props import report
from src.live_props import EXPANDED, MAIN
from src.prop_cards import draw_prop, filter_props, key_matchups, list_props
from src.prop_hand import add_hand
from src.thin_history import (
    HIDDEN_LOG,
    THIN,
    explain,
    find_choices,
    find_hidden,
    make_choice_rows,
    split_hidden,
)
from tests.test_live_props import log_rows, player
from tests.test_pages import open_page, page_text, props_folder  # noqa: F401
from tests.test_prop_reasons import CUTS, reasons

SETTINGS = json.loads(THIN.read_text())
KICKOFF = pd.Timestamp("2027-01-03T18:00:00Z")
NOW = KICKOFF - pd.Timedelta(hours=2)
UPCOMING = pd.DataFrame(
    {"game_id": ["g"], "season": [2026], "week": [17], "kickoff_utc": [KICKOFF]}
)
MODELS = {"receiving_yards": {"share_weight": 0.2}, "receptions": {"share_weight": 0.2}}


def make_tables(*players):
    """Each player is (name, position, games, targets in his last 8, whether he is moving up)."""
    return {0.2: pd.DataFrame(
        [{"game_id": "g", "team": "PHI", "player_id": name, "position": position, "games": games,
          "last8_targets": targets / min(games, 8), "moving_up": moving}
         for name, position, games, targets, moving in players]
    )}  # fmt: skip


def choose(*players, log=None, now=NOW, upcoming=UPCOMING):
    choices = find_choices(make_tables(*players), MODELS, SETTINGS)
    return make_choice_rows(choices, {"p1": "Al Catch"}, log, upcoming, SETTINGS, "abc", now)


@pytest.mark.parametrize(
    "games, targets, hidden",
    [(30, 7, True), (30, 8, False), (8, 7, True), (8, 8, False), (5, 4, True), (5, 5, False),
     (1, 0, True), (1, 1, False), (30, 0, True)],
)  # fmt: skip
def test_the_cutoff_is_one_target_a_game(games, targets, hidden):
    row = choose(("p1", "WR", games, targets, True)).iloc[0]
    assert (row["hidden"], row["games"], row["targets"]) == (hidden, min(games, 8), targets)


def test_only_expanded_role_receivers_and_tight_ends_are_covered():
    rows = choose(("w", "WR", 9, 1, True), ("t", "TE", 9, 1, True), ("b", "RB", 9, 1, True),
                  ("main", "WR", 9, 40, True), ("deep", "WR", 9, 1, False))  # fmt: skip
    assert set(rows["player_id"]) == {"w", "t"}


def test_the_words_match_how_many_games_he_has_played():
    ending = ", so we don’t have enough to go on."
    assert explain(8) == f"Fewer than 8 targets in his last 8 games{ending}"
    assert explain(5) == f"Fewer than 5 targets in his 5 games{ending}"
    assert explain(1) == f"No targets in his only game{ending}"


def test_nothing_is_chosen_after_kickoff_or_before_the_first_day():
    thin = ("p1", "WR", 9, 1, True)
    assert choose(thin, now=KICKOFF).empty
    assert choose(thin, now=KICKOFF + pd.Timedelta(minutes=1)).empty
    early = UPCOMING.assign(kickoff_utc=pd.Timestamp("2026-12-31T04:59:00Z"))  # December 30, Eastern
    assert choose(thin, now=early["kickoff_utc"][0] - pd.Timedelta(hours=1), upcoming=early).empty


def test_only_changes_are_logged_and_the_last_before_kickoff_counts():
    first = choose(("p1", "WR", 9, 7, True))
    assert first["player"].tolist() == ["Al Catch"]
    log = pd.read_csv(io.StringIO(first.to_csv(index=False)))  # as it is read back
    assert choose(("p1", "WR", 9, 7, True), log=log).empty
    changed = choose(("p1", "WR", 9, 8, True), log=log, now=NOW + pd.Timedelta(minutes=5))
    assert changed["hidden"].tolist() == [False]
    assert list(find_hidden(log)) == [("g", "p1")]
    assert find_hidden(pd.concat([log, changed])) == {}
    late = changed.assign(logged_at_utc="2027-01-03T18:00:01Z")  # can't show him again once it starts
    assert list(find_hidden(pd.concat([log, late]))) == [("g", "p1")]
    assert find_hidden(None) == {}


def test_a_new_week_starts_when_the_log_only_has_earlier_games():
    log = choose(("p1", "WR", 9, 7, True)).assign(game_id="last week")
    assert len(choose(("p1", "WR", 9, 7, True), log=log)) == 1


# --- The page ---------------------------------------------------------------------------

TEAMS = {"HOU": {"nick": "Texans"}, "PHI": {"nick": "Eagles"}}
WHY = {("g", "p1"): explain(8)}


def receiver(player_id="p1", projection=4.7, **changes):
    return player(player_id, projection, **({"position": "WR", "market": "receiving_yards", "group": EXPANDED,
                                             "last8_average": 0.5} | changes))  # fmt: skip


def show(players, hidden=WHY, details=None, cutoffs=None):
    lines = {("g", "p1", "receiving_yards"): (6.5, 3, "Mon 6:45 PM")}
    log = log_rows(players)
    return list_props(log, 2026, 16, "receiving_yards", TEAMS, lines, details, cutoffs, hidden)["g"]


def test_the_page_says_why_and_never_gives_the_number_away():
    props = show([receiver(projection=41.7), receiver("p2", 12.3)])
    assert [prop.player for prop in props] == ["p2", "Al Run"]  # last, whatever his number
    html = draw_prop(props[1])
    assert "Not enough history</strong>" in html and explain(8) in html
    assert "42" not in html and "41.7" not in html and "What drives it" not in html
    assert "6.5" in html and "3 books" in html  # the line still shows
    assert "Not enough history" not in draw_prop(props[0])


@pytest.mark.parametrize("change", [{"group": MAIN}, {"market": "receiving_yards", "player_id": "p3"}])
def test_a_main_group_player_and_others_are_never_hidden(change):
    assert not show([receiver() | change])[0].is_hidden


def test_filters_and_key_matchups_leave_him_out():
    details = {"g": {"receiving_yards": {"p1": reasons(1.0, 0.3, 4.7, "receiving_yards")}}}
    for hidden, count in [({}, 1), (WHY, 0)]:
        props = {"g": show([receiver()], hidden, details, CUTS)}
        assert [len(filter_props(props, view)) for view in ("gap", "plus")] == [count, count]
        found = key_matchups(log_rows([receiver()]), 2026, 16, TEAMS, details, {"receiving_yards": CUTS["receiving_yards"]}, hidden)
        assert len(found) == count


def test_a_number_set_by_hand_still_shows_but_not_the_models():
    props = {"g": show([receiver()])}
    hand = {("PHI", "Al Run", "receiving_yards"): (22.0, "New role")}
    html = draw_prop(add_hand(props, hand)["g"][0])
    assert '<strong class="number">22<' in html and "Model: not enough history" in html
    assert "4.7" not in html and "What drives it" not in html


# --- Grading ----------------------------------------------------------------------------


def test_hidden_numbers_are_split_off_with_their_whole_history():
    first = log_rows([receiver(), receiver("p2", 12.0), receiver(market="receptions", projection=0.6)])
    log = pd.concat([first, first.assign(projection=first["projection"] + 1)], ignore_index=True)
    shown, hidden = split_hidden(log, WHY)
    assert set(shown["player_id"]) == {"p2"} and len(hidden) == 4
    assert len(split_hidden(log, {})[0]) == 6 and split_hidden(None, WHY)[0] is None
    main = log.assign(group=MAIN)  # he joined the main group before kickoff
    assert len(split_hidden(main, WHY)[0]) == 6


def test_the_background_report_grades_only_hidden_numbers():
    log = log_rows([receiver(), receiver("p2", 12.0)])
    choices = pd.DataFrame(
        [{"logged_at_utc": log["logged_at_utc"][0], "kickoff_utc": log["kickoff_utc"][0], "game_id": "g",
          "player_id": who, "games": 8, "targets": targets, "hidden": targets < 8}
         for who, targets in [("p1", 5), ("p2", 20)]]
    )  # fmt: skip
    results = {"g": {who: {"receiving_yards": 10, "receptions": 1} for who in ["p1", "p2"]}}
    text = "\n".join(report(log, choices, results, None, {}, {}))
    assert "Hidden, receiving_yards: 1 graded, our average miss 5.30, last-8 average's 9.50" in text
    assert "0 to 7 targets, receiving_yards: 1 graded" in text
    assert "16 or more targets, receiving_yards: 1 graded, our average miss 2.00" in text


def test_a_problem_only_warns(monkeypatch):
    warnings = []
    monkeypatch.setattr(predict_props, "show_warning", warnings.append)
    predict_props.save_choices({}, MODELS, {}, UPCOMING, "abc", NOW, True)
    assert HIDDEN_LOG.name in warnings[0]


def test_the_rules_are_the_ones_in_use():
    assert SETTINGS["in_use"] and SETTINGS["first_day"] == "2026-12-31"
    assert (SETTINGS["positions"], SETTINGS["recent_games"], SETTINGS["least_targets_a_game"]) == (["WR", "TE"], 8, 1)


def save_receiver(folder, projection=4.7):
    """Turn the made-up player into a hidden receiver, and return his row."""
    path = folder / "predictions/props_log.csv"
    row = pd.read_csv(path).iloc[0].to_dict() | {
        "position": "WR", "market": "receiving_yards", "group": EXPANDED, "projection": projection,
    }  # fmt: skip
    pd.DataFrame([row]).to_csv(path, index=False)
    choice = {name: row[name] for name in ["logged_at_utc", "kickoff_utc", "season", "week", "game_id",
                                           "team", "player_id", "player"]}  # fmt: skip
    choice |= {"games": 8, "targets": 5, "hidden": True, "code_commit": "abc"}
    pd.DataFrame([choice]).to_csv(folder / HIDDEN_LOG, index=False)


def test_the_live_page_hides_him_and_the_search_does_too(props_folder, monkeypatch):  # noqa: F811
    save_receiver(props_folder, 87.4)
    app = open_page("player_props", monkeypatch)
    app.text_input[0].set_value("al run").run()
    text = page_text(app)
    assert explain(8) in text and ">87<" not in text and "87.4" not in text


def test_the_track_record_says_when_it_started(monkeypatch):
    text = page_text(open_page("track_record", monkeypatch))
    assert "From games on December 31, 2026 on, expanded role receivers" in text
    assert "a display choice, not a proven line" in text


def test_a_damaged_file_hides_nobody_and_breaks_nothing(props_folder, monkeypatch):  # noqa: F811
    save_receiver(props_folder)
    (props_folder / HIDDEN_LOG).write_text("")
    open_page("player_props", monkeypatch)
