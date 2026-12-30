"""Tests for the dashboard pages. Live results use made-up scores."""

import json
import shutil

import nflreadpy as nfl
import pandas as pd
import polars as pl
import pytest
import streamlit as st
from streamlit.testing.v1 import AppTest

from src.lines import GAPS
from src.market import MARKET, MODEL
from src.ratings import ordinal, rank_qbs, rank_teams
from src.record import count_by_label, count_live, count_live_labels, count_past
from src.stars import COLUMNS
from src.style import Html, draw_table
from tests.test_picks import make_picks, make_row
from views import common

PAGES = ["home", "more", "quick_picks", "picks", "player_props", "track_record", "ratings", "how_it_works"]
NO_SCORES = pl.DataFrame(
    {"game_id": ["x"], "home_score": [None], "away_score": [None],
     "spread_line": [None], "total_line": [None]},
    schema={"game_id": pl.String, "home_score": pl.Float64, "away_score": pl.Float64,
            "spread_line": pl.Float64, "total_line": pl.Float64},
)


def open_page(page, monkeypatch, schedule=NO_SCORES):
    def load(seasons):
        if isinstance(schedule, Exception):
            raise schedule
        return schedule

    st.cache_data.clear()
    monkeypatch.setattr(nfl, "load_schedules", load)
    app = AppTest.from_file("../app.py", default_timeout=30).run()
    if page != "home":
        app.switch_page(f"views/{page}.py").run()
    assert not app.exception
    return app


@pytest.fixture
def first_logs(monkeypatch):
    """Use only the predictions of December 23, so later ones can't change a test."""
    for name in ["load_log", "load_score_log"]:
        log = getattr(common, name)()
        log = log[log["logged_at_utc"] < "2026-12-23T22:00:00Z"]
        monkeypatch.setattr(common, name, lambda log=log: log)
    monkeypatch.setattr(common, "load_total_log", lambda: None)  # it started on December 24


def page_text(app):
    return " ".join(str(getattr(e, "value", "") or getattr(e.proto, "body", "")) for e in app.main)


@pytest.mark.parametrize("page", PAGES)
def test_every_page_opens(page, monkeypatch):
    assert open_page(page, monkeypatch).title[0].value


def test_only_how_it_works_uses_technical_words(monkeypatch):
    for page in PAGES:
        text = page_text(open_page(page, monkeypatch)).lower()
        assert len(text) > 300  # the check really read the page
        found = any(word in text for word in ["log loss", "calibration", "elo)"])
        assert found == (page == "how_it_works"), page


def test_no_internet_only_warns(monkeypatch):
    for page in ["picks", "track_record"]:
        app = open_page(page, monkeypatch, ConnectionError("offline"))
        assert "couldn't be loaded" in app.warning[0].value


def test_track_record_shows_finished_live_games(first_logs, monkeypatch):
    schedule = pl.DataFrame(
        {"game_id": ["2026_16_HOU_PHI"], "home_score": [10.0], "away_score": [20.0],
         "spread_line": [-7.5], "total_line": [36.0]}
    )
    text = page_text(open_page("track_record", monkeypatch, schedule))
    # The Texans won by 10. We had them by 5.1 against a line of 7, so our side lost.
    # The total was 30. We had 42.3 against 35.5, so our side, the over, lost too.
    for words in ["Winner", "Spread", "Total", "1-0", "0-1-0", "Too early to judge",
                  "Texans 20<br>Eagles 10", "Our side: Eagles +7 (Toss-up)<br>✗ Loss",
                  "Our side: Over 35.5 (Strong)<br>✗ Loss", "break-even 52.4%",
                  "0 toward us, 1 away, 0 unchanged",
                  "1 toward us, 0 away, 0 unchanged"]:  # fmt: skip
        assert words in text, words
    assert "recommend" not in text.lower()


def test_live_record_counts_ties_for_neither_and_scores_the_favorite():
    # The betting favorite is always the home team, the Bees.
    picks = make_picks(
        make_row("both_right", 0.7), make_row("model_only", 0.3),
        make_row("market_only", 0.3), make_row("tie", 0.7),
        make_row("no_line", 0.7, home_moneyline=None, away_moneyline=None),
        scores={"both_right": (10, 20), "model_only": (20, 10),
                "market_only": (10, 20), "tie": (17, 17), "no_line": (10, 20)},
    )  # fmt: skip
    assert count_live(picks) == {
        "games": 4, "right": 3, "ties": 1, "market_games": 3,
        "market_right": 2, "model_right_same_games": 2,
    }  # fmt: skip


def test_live_picks_are_counted_by_confidence():
    picks = make_picks(
        make_row("a", 0.8), make_row("b", 0.2), make_row("c", 0.51), make_row("d", 0.8),
        scores={"a": (10, 20), "b": (10, 20), "c": (20, 10), "d": (17, 17)},
    )  # fmt: skip
    counts = {label: (s["games"], s["rate"]) for label, s in count_live_labels(picks).items()}
    assert counts == {"Toss-up": (1, 0), "Lean": (0, None), "Confident": (0, None),
                      "Strong": (2, 0.5)}  # fmt: skip


def make_past(model, market, home_score):
    return pd.DataFrame(
        {"season": 2023, MODEL: model, MARKET: market, "home_score": home_score,
         "away_score": 15, "neutral_site": False}
    )  # fmt: skip


def test_past_record():
    past = make_past([0.9, 0.3, 0.6], [0.4, 0.4, 0.6], [20, 10, 15])  # the last is a tie
    total, seasons = count_past(past)
    assert (total["games"], total["right"], total["market"], total["home"]) == (2, 2, 0.5, 0.5)
    assert seasons[0]["games"] == 2


def test_past_labels_match_the_picks_page():
    rows = count_by_label(make_past([0.546, 0.24, 0.751], [0.5] * 3, [20, 10, 10]))
    assert [(r["label"], r["games"], r["right"]) for r in rows] == [
        ("Lean", 1, 1), ("Confident", 1, 0), ("Strong", 1, 1),
    ]  # fmt: skip


def test_ratings_are_ranked_the_right_way_round():
    ratings = {
        "teams": {"A": {"elo": 1500, "offense": 0.1, "defense": 0.1},
                  "B": {"elo": 1600, "offense": 0.0, "defense": -0.1}},
        "qbs": {"A": {"name": "Al", "rating": -0.1, "recent_dropbacks": 5},
                "B": {"name": "Bo", "rating": 0.1, "recent_dropbacks": 500}},
    }  # fmt: skip
    best, average = rank_teams(ratings)
    assert (best["team"], best["offense"], best["defense"]) == ("B", "2nd", "1st")
    assert average["chance"] == 0.5
    top, bottom = rank_qbs(ratings)
    assert top["points"] == pytest.approx(3.5) and not top["little_history"]
    assert bottom["little_history"]


def test_ordinals():
    assert [ordinal(n) for n in (1, 2, 3, 4, 11, 12, 13, 21, 32)] == [
        "1st", "2nd", "3rd", "4th", "11th", "12th", "13th", "21st", "32nd",
    ]  # fmt: skip


def test_table_text_is_escaped():
    table = draw_table(["a"], [("<b>",), (Html("<i>ok</i>"),)])
    assert "&lt;b&gt;" in table and "<i>ok</i>" in table


def test_chart_columns_have_names_vega_can_read(monkeypatch):
    """Quotes, brackets and dots in a column name leave the chart blank."""
    app = open_page("how_it_works", monkeypatch)
    spec = app.main.get("vega_lite_chart")[0].proto.spec
    fields = []

    def collect(part):
        if isinstance(part, dict):
            fields.extend(v for k, v in part.items() if k == "field")
            part = list(part.values())
        if isinstance(part, list):
            for item in part:
                collect(item)

    collect(json.loads(spec))
    assert fields and all(name.isidentifier() for name in fields)


def test_saved_scores_are_used_without_internet(first_logs, monkeypatch):
    real = common.read_json
    lines = {"spread": -7.5, "total": None}
    saved = {"2026_16_HOU_PHI": {"score": [20, 10]} | lines,
             "2025_01_DAL_PHI": {"score": [20, 24]} | lines}  # fmt: skip
    monkeypatch.setattr(
        common, "read_json", lambda name: saved if "final_scores" in name else real(name)
    )
    text = page_text(open_page("track_record", monkeypatch, ConnectionError("offline")))
    assert "1-0" in text and "Texans 20<br>Eagles 10" in text


@pytest.mark.parametrize("page", ["track_record", "ratings"])
def test_last_updated_is_shown_in_eastern_time(page, monkeypatch):
    real = common.read_json
    run = {"finished_at_utc": "2026-12-24T00:09:00Z"}
    monkeypatch.setattr(
        common, "read_json", lambda name: run if "last_run" in name else real(name)
    )
    app = open_page(page, monkeypatch)
    assert "Last updated: Wednesday, December 23 at 7:09 PM ET" in [c.value for c in app.caption]


def test_backtest_is_labeled_and_has_no_line_movement(monkeypatch):
    """Uses made-up results, whether or not the real backtest has run."""
    share = {"games": 100, "rate": 0.4, "low": 0.31, "high": 0.5, "too_early": False}
    record = {"wins": 40, "losses": 60, "pushes": 7} | share
    summary = {"miss": {"games": 107, "ours": 9.0, "market": 8.0}, "record": record,
               "by_gap": dict.fromkeys(GAPS, record), "movement": share}  # fmt: skip
    real = common.read_json
    results = {"spread": summary, "total": summary}
    monkeypatch.setattr(
        common, "read_json", lambda name: results if "line_backtest" in name else real(name)
    )
    text = page_text(open_page("track_record", monkeypatch))
    assert "backtest against the lines in the data" in text
    assert text.count("40-60-7") == 10  # a summary, all games and 3 groups, twice
    assert "Line movement after" not in text and "saved with our prediction" not in text


def test_track_record_opens_before_the_backtest_has_run(monkeypatch):
    real = common.read_json
    monkeypatch.setattr(
        common, "read_json", lambda name: {} if "line_backtest" in name else real(name)
    )
    text = page_text(open_page("track_record", monkeypatch))
    assert "Backtest: winner" in text and "Backtest: spread" not in text


@pytest.mark.parametrize("what", ["spread", "total"])
def test_line_gap_filters_open(what, monkeypatch):
    app = open_page("picks", monkeypatch)
    app.segmented_control[0].set_value(f"Biggest {what} gaps").run()
    assert not app.exception
    text = page_text(app)
    assert f"Our predicted {what} is more than 4 points from the betting market" in text
    assert 'class="card game"' in text or "None this week." in text


def test_picks_page_shows_one_status_instead_of_last_updated(monkeypatch):
    app = open_page("picks", monkeypatch)
    text = page_text(app)
    assert text.count("Injuries and QBs last checked") == 1
    assert "Last updated" not in text and not app.caption


# --- Player props ---


def keep_week_16(folder):
    """Drop later weeks from the copied logs, so new predictions can't change a test."""
    for path in folder.glob("*.csv"):
        table = pd.read_csv(path, dtype=str, keep_default_na=False)
        if "week" in table and (table["week"] != "16").any():
            table[table["week"] == "16"].to_csv(path, index=False)


@pytest.fixture
def props_folder(tmp_path, monkeypatch):
    """A copy of the saved files, with made-up projections for one logged game."""
    for name in ["outputs", "predictions", ".github"]:
        shutil.copytree(common.FOLDER / name, tmp_path / name)
    keep_week_16(tmp_path / "predictions")
    (tmp_path / "predictions/props_new_log.csv").unlink()  # only the made-up player
    game = common.load_log().iloc[0]
    row = {
        "logged_at_utc": "2026-12-23T20:00:00Z", "kickoff_utc": game["kickoff_utc"],
        "season": game["season"], "week": game["week"], "game_id": game["game_id"],
        "team": game["home_team"], "opponent": game["away_team"], "player_id": "p1",
        "player": "Al <Run>", "position": "RB", "market": "rushing_yards", "group": "main",
        "status": "active", "projection": 71.4, "last8_average": 64.2, "opponent_gap": -0.08,
        "teammates_out": False, "questionable": False, "wind_knots": 0.0,
    }  # fmt: skip
    pd.DataFrame([row]).to_csv(tmp_path / "predictions/props_log.csv", index=False)
    line = {"saved_at_utc": "2026-12-23T21:00:00Z", "kickoff_utc": game["kickoff_utc"],
            "game_id": game["game_id"], "player_id": "p1", "market": "rushing_yards",
            "book": "a", "line": 68.5, "matched": True}  # fmt: skip
    monkeypatch.setattr(common, "FOLDER", tmp_path)
    monkeypatch.setattr(common, "load_prop_lines", lambda: pd.DataFrame([line]))
    monkeypatch.setattr(common, "load_star_log", lambda: None)
    return tmp_path


def test_player_props_show_our_number_and_the_line(props_folder, monkeypatch):
    text = page_text(open_page("player_props", monkeypatch))
    for words in ["Al &lt;Run&gt;", ">71<", ">64<", "68.5", "allow fewer yards per run"]:
        assert words in text, words
    for words in ["recommend", "over 68.5", "% chance"]:
        assert words not in text.lower()
    assert "show a chance of going over yet" in text


def add_second_game(folder):
    """Another of the week's games, with its own player. Return both game IDs."""
    # Its kickoff is always ahead, whatever today's date is.
    live = common.load_log()
    live.loc[live["game_id"] == "2026_16_NYG_DET", "kickoff_utc"] = "2099-12-29T01:15:00Z"
    live.to_csv(folder / "predictions/live_log.csv", index=False)
    path = folder / "predictions/props_log.csv"
    log, games = pd.read_csv(path), common.load_log().drop_duplicates("game_id")
    other = games[games["game_id"] == "2026_16_NYG_DET"].iloc[0]
    row = log.iloc[0].to_dict() | {
        "game_id": other["game_id"], "kickoff_utc": other["kickoff_utc"], "player_id": "p2",
        "player": "Bo Later", "team": "DET", "opponent": "NYG",
    }  # fmt: skip
    pd.concat([log, pd.DataFrame([row])]).to_csv(path, index=False)
    return log["game_id"].iloc[0], other["game_id"]


def final_scores(*games):
    count = len(games)
    return pl.DataFrame(
        {"game_id": list(games), "home_score": [10.0] * count, "away_score": [20.0] * count,
         "spread_line": [-7.5] * count, "total_line": [36.0] * count}
    )  # fmt: skip


@pytest.mark.parametrize("order", ["Stars", "Biggest gap from the line"])
def test_finished_games_go_to_the_bottom_of_player_props(order, props_folder, monkeypatch):
    first, _ = add_second_game(props_folder)
    app = open_page("player_props", monkeypatch, final_scores(first))
    app.selectbox(key="order").set_value(order).run()
    assert [(e.label, e.proto.expanded) for e in app.expander] == [("Finished games (1)", order != "Stars")]
    inside = page_text(type("Part", (), {"main": app.expander[0]}))
    assert "Al &lt;Run&gt;" in inside and "Bo Later" not in inside
    if order == "Stars":  # the other player has no line, so in the gap list only this game is left
        text = page_text(app)
        assert text.index("Bo Later") < text.index("Al &lt;Run&gt;")


def test_finished_player_props_open_when_nothing_else_is_shown(props_folder, monkeypatch):
    both = add_second_game(props_folder)
    app = open_page("player_props", monkeypatch, final_scores(*both))
    assert [(e.label, e.proto.expanded) for e in app.expander] == [("Finished games (2)", True)]
    app = open_page("player_props", monkeypatch, final_scores(both[0]))
    app.selectbox(key="game").set_value(both[0]).run()
    assert [e.proto.expanded for e in app.expander] == [True]


def test_started_games_come_after_the_ones_to_play_if_scores_cant_be_loaded(props_folder, monkeypatch):
    add_second_game(props_folder)
    (props_folder / "predictions/final_scores.json").unlink()  # the saved copy of the scores
    app = open_page("player_props", monkeypatch, ConnectionError("offline"))
    text = page_text(app)
    assert not app.expander and app.warning
    assert text.index("Bo Later") < text.index("Started") < text.index("Al &lt;Run&gt;")


def test_search_looks_through_every_game_and_ignores_the_filters(props_folder, monkeypatch):
    app = open_page("player_props", monkeypatch)
    app.segmented_control(key="matchup").set_value("minus").run()
    text = page_text(app.text_input[0].set_value("AL ru").run())
    assert "Al &lt;Run&gt;" in text and "RB rushing yards" in text and "68.5" in text
    assert "No player with a projection" in page_text(app.text_input[0].set_value("zz").run())
    assert "No player with a projection" in page_text(app.text_input[0].set_value("...").run())
    assert not app.exception


def test_finished_games_are_collapsed_and_breakdowns_survive_damaged_files(props_folder, monkeypatch):
    schedule = pl.DataFrame(
        {"game_id": ["2026_16_HOU_PHI"], "home_score": [10.0], "away_score": [20.0],
         "spread_line": [-7.5], "total_line": [36.0]}
    )  # fmt: skip
    for name in ["predictions/forecast_log.csv", "predictions/signal_log.csv"]:
        (props_folder / name).write_text("")
    (props_folder / "outputs/line_backtest.json").write_text("damaged")
    app = open_page("picks", monkeypatch, schedule)
    assert [e.label for e in app.expander] == ["Finished games (1)"]
    assert "Final: Texans 20, Eagles 10" in app.expander[0].children[1].proto.body
    assert "Strongest lean" in page_text(app)


def test_player_props_work_without_lines(props_folder, monkeypatch):
    monkeypatch.setattr(common, "load_prop_lines", lambda: None)
    app = open_page("player_props", monkeypatch)
    assert any("aren’t available right now" in note.value for note in app.info)
    assert ">71<" in page_text(app) and "68.5" not in page_text(app)


def save_reasons(folder, projection=71.4):
    game = common.load_log().iloc[0]["game_id"]
    row = {"projection": projection, "role": 64.1, "injuries": 0.0, "script": 1.0, "opponent": 6.3,
           "wind": 0.0, "total": 71.4, "opponent_share": 0.0968}  # fmt: skip
    path = folder / "predictions/props_details.json"
    path.write_text(json.dumps({game: {"rushing_yards": {"p1": row}}}))


def test_player_props_show_the_matchup_and_what_drives_it(props_folder, monkeypatch):
    save_reasons(props_folder)
    app = open_page("player_props", monkeypatch)
    text = page_text(app)
    for words in ["Much easier matchup, +6.3 yards", "more rushing than average", "Recent workload and efficiency</td><td>64.1",
                  "Our projection</td><td>71.4 yards"]:  # fmt: skip
        assert words in text, words
    matchup = app.segmented_control(key="matchup")
    assert "Much easier matchup, +6.3" in page_text(matchup.set_value("plus").run())
    assert "No players here for this choice" in page_text(matchup.set_value("minus").run())
    clear = next(b for b in app.button if b.label == "Clear filters")
    assert "68.5" in page_text(clear.click().run())
    assert not app.exception


def test_reasons_for_another_projection_are_not_shown(props_folder, monkeypatch):
    save_reasons(props_folder, projection=70.0)
    text = page_text(open_page("player_props", monkeypatch))
    assert "Much easier matchup, +6.3" not in text and "wasn’t saved" in text


def test_picks_show_key_matchups_only_when_saved(props_folder, monkeypatch):
    before = page_text(open_page("picks", monkeypatch))
    assert "Key matchups" not in before
    save_reasons(props_folder)
    after = page_text(open_page("picks", monkeypatch))
    assert "Key matchups" in after and "These don’t change the pick" in after
    (props_folder / "predictions/props_details.json").write_text("damaged")
    assert page_text(open_page("picks", monkeypatch)) == before


def test_player_props_work_before_the_first_run(props_folder, monkeypatch):
    (props_folder / "predictions/props_log.csv").unlink()
    assert "No projections yet" in page_text(open_page("player_props", monkeypatch))


def test_failed_markets_are_left_off_and_named(props_folder, monkeypatch):
    path = props_folder / "outputs/stage10_models.json"
    models = json.loads(path.read_text())
    del models["with_lines"]["passing_yards"]
    path.write_text(json.dumps(models | {"failed": ["passing_yards"]}))
    app = open_page("player_props", monkeypatch)
    assert "<strong>Left out:</strong> QB passing yards" in page_text(app)
    assert "QB passing yards" not in app.segmented_control[0].options


def test_stars_can_be_filtered_and_several_in_one_game_warn_once(props_folder, monkeypatch):
    first, second = add_second_game(props_folder)
    path = props_folder / "predictions/props_log.csv"
    log = pd.read_csv(path)
    later = log[log["player_id"] == "p2"].iloc[0].to_dict()
    more = [later | {"player_id": f"p{n}", "player": f"Cy Extra{n}"} for n in (3, 4)]
    log = pd.concat([log, pd.DataFrame(more)])
    log.to_csv(path, index=False)
    lines = common.load_prop_lines().iloc[0].to_dict()
    kickoffs = dict(zip(log["game_id"], log["kickoff_utc"]))
    rows, saved = [], []
    for player, game, stars in [("p1", first, 1), ("p2", second, 5), ("p3", second, 4.5), ("p4", second, 4)]:
        about = {"game_id": game, "player_id": player, "market": "rushing_yards", "kickoff_utc": kickoffs[game]}
        saved.append(lines | about)
        rows.append(dict.fromkeys(COLUMNS, "") | about | {
            "rated_at_utc": "2026-12-23T22:00:00Z", "season": 2026, "week": 16, "group": "main",
            "position": "RB", "projection": 71.4, "last8_average": 64.2, "line": 68.5,
            "line_saved_at_utc": lines["saved_at_utc"], "side": "over", "chance": 0.6137, "stars": stars,
            "stars_plain": stars, "base": stars, "matchup": 0.0, "price_off": 0.0, "questionable_off": 0.0,
            "line_off": 0.0, "best_price": -110.0, "break_even": 0.52, "low": 50.0, "high": 90.0,
        })  # fmt: skip
    monkeypatch.setattr(common, "load_prop_lines", lambda: pd.DataFrame(saved))
    monkeypatch.setattr(common, "load_star_log", lambda: pd.DataFrame(rows))
    app = open_page("player_props", monkeypatch)
    assert not app.exception
    warnings = [note.value for note in app.warning if "same game" in note.value]
    assert len(warnings) == 1 and "Giants at Lions (3)" in warnings[0]
    more = next(b for b in app.button if b.label == "More filters")  # only phones show it
    assert "Fewer filters" in [b.label for b in more.click().run().button]
    app.segmented_control(key="side").set_value("over").run()
    next(b for b in app.button if b.label == "Fewer filters").click().run()
    assert "More filters (1 on)" in [b.label for b in app.button]
    app.pills(key="stars").set_value([5, 4]).run()
    text = page_text(app)
    assert text.index("Bo Later") < text.index("Cy Extra3") < text.index("Cy Extra4")
    assert "Al &lt;Run&gt;" not in text and "61%" not in text and "0.61" not in text
    # A quick second tap can still hold All first. Only tapping All last goes back to everyone.
    app.pills(key="stars").set_value(["All", 5, 4]).run()
    assert app.session_state["stars"] == [5, 4]
    app.pills(key="stars").set_value([5, 4, "All"]).run()
    assert app.session_state["stars"] == ["All"]
