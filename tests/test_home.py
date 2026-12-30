"""Tests for the home page and the links around every page."""

import re
import tomllib

import pytest

from src.home import describe_last_week, draw_next, find_next, read_test
from src.site_style import CLOUD, LAYOUT
from src.style import draw_table
from tests.test_pages import PAGES, final_scores, open_page, page_text
from views import common, layout


class Side:
    def __init__(self, nick, chance=60, uncertain=False):
        self.nick, self.chance, self.qb_uncertain = nick, chance, uncertain


class Made:
    """A made-up pick, with only what the home page reads."""

    def __init__(self, status="upcoming", result="", day="2099-01-03 20:15", forecast=None, uncertain=False):
        import pandas as pd

        self.status, self.result, self.favorite, self.disagrees = status, result, None, False
        self.kickoff, self.forecast = pd.Timestamp(day, tz="America/New_York"), forecast
        self.away, self.home = Side("Lions"), Side("Bears", uncertain=uncertain)
        self.pick = self.home


class Forecast:
    def __init__(self, used="model"):
        self.score, self.total, self.total_used = "Bears 24, Lions 20", "44.5", used


def test_the_next_game_is_the_first_one_left():
    found = find_next([Made(day="2099-01-04 13:00"), Made(forecast=Forecast()), Made("final", day="2099-01-01 13:00")])
    assert (found.teams, found.when) == ("Lions at Bears", "Saturday, 8:15 PM ET")
    assert (found.pick, found.score, found.total, found.unsure) == ("Bears", "Bears 24–20", "44.5", "")
    assert find_next([Made("final"), Made("started")]) is None


def test_a_borrowed_total_and_a_missing_score_are_left_off():
    for forecast in [None, Forecast("market")]:
        text = draw_next(find_next([Made(forecast=forecast)]))
        assert "60%" in text and "Predicted" not in text and "Total" not in text


def test_an_unconfirmed_qb_is_named():
    assert "QB unconfirmed: Bears" in draw_next(find_next([Made(uncertain=True)]))


def test_last_week_waits_until_every_game_is_final():
    done = [Made("final", "right"), Made("final", "wrong"), Made("final", "tie")]
    weeks = {(2099, 1): done, (2099, 2): [Made("final", "right"), Made()]}
    assert describe_last_week(weeks) == "Week 1: 1 of 2 winners right"
    assert describe_last_week({(2099, 2): weeks[2099, 2]}) is None and describe_last_week({}) is None


def test_the_test_results_come_from_the_saved_file():
    found = read_test(common.read_json("outputs/stage6_results.json"))
    assert found == {"years": "2023 to 2026", "games": "1,046", "model": "66.7%", "market": "67.7%"}
    assert read_test({}) is None


def test_missing_files_only_hide_their_part(monkeypatch):
    whole = page_text(open_page("home", monkeypatch))
    assert "66.7%" in whole and "Does it work?" in whole
    real = common.read_json
    monkeypatch.setattr(common, "read_json", lambda name: {} if "stage6" in name or "teams" in name else real(name))
    monkeypatch.setattr(common, "load_score_log", lambda: real_log)
    real_log = common.read_csv("predictions/score_log.csv")
    app = open_page("home", monkeypatch)
    text = page_text(app)
    assert not app.exception and not app.error and not app.warning
    assert "66.7%" not in text and "Next game" not in text and "Does it work?" in text


def test_home_never_warns_without_internet(monkeypatch):
    app = open_page("home", monkeypatch, ConnectionError("offline"))
    assert not app.warning and "NFL Game Predictor" in app.title[0].value


def find_links(app):
    return [link.proto.page for link in app.main.get("page_link")]


@pytest.mark.parametrize("page", PAGES)
def test_every_page_links_to_every_other(page, monkeypatch):
    app = open_page(page, monkeypatch)
    links = find_links(app)
    names = {"", "picks", "player_props", "quick_picks", "track_record", "ratings", "how_it_works", "more"}
    assert names <= set(links), page
    assert app.session_state["page_file"] == f"views/{page}.py"
    assert "Current page" in page_text(app)


def test_every_file_in_the_links_exists():
    for file, *_ in [*layout.TOP, *layout.TABS]:
        assert (common.FOLDER / file).exists(), file
    assert {file for file, _ in layout.TOP} == {file for file, *_ in layout.TABS[:4]} | set(layout.IN_MORE)


def test_every_font_file_is_here():
    config = tomllib.loads((common.FOLDER / ".streamlit/config.toml").read_text())
    faces = config["theme"]["fontFaces"]
    assert config["server"]["enableStaticServing"] and len(faces) == 6
    for face in faces:
        assert (common.FOLDER / face["url"].removeprefix("app/")).exists()


def test_room_is_left_for_the_tabs_and_streamlits_badges():
    assert "position: fixed" in LAYOUT and "padding-bottom: calc(96px" in LAYOUT
    assert "padding-bottom: calc(50px" in CLOUD and "padding-bottom: calc(144px" in CLOUD


def test_last_week_shows_on_the_home_page(monkeypatch):
    log = common.load_log()
    games = log[log["week"] == 16]["game_id"].unique()
    assert "of 16 winners right" in page_text(open_page("home", monkeypatch, final_scores(*games)))


def test_a_stacked_table_names_every_cell_for_phones():
    plain = draw_table(["Date", "A & B"], [("Dec 1", "<3")])
    assert "data-name" not in plain and 'class="table"' in plain
    stacked = draw_table(["Date", "A & B"], [("Dec 1", "<3")], stack=True)
    assert 'class="table stack"' in stacked and 'data-name="A &amp; B">&lt;3</td>' in stacked


def test_the_header_has_a_plain_background():
    """Safari once left out the green when it was drawn as a border image, so white words had nothing behind them."""
    assert "border-image" not in LAYOUT and "100vmax" not in LAYOUT
    rule = LAYOUT.split(".st-key-header, .st-key-hero {")[1].split("}")[0]
    assert "background-color: #0E3B2C" in rule and "width: 100vw" in rule and ".stMain { overflow-x: hidden; }" in LAYOUT


def test_streamlits_buttons_leave_with_the_header():
    assert ".stApp { timeline-scope: --page; }" in LAYOUT and ".stMain { scroll-timeline: --page block; }" in LAYOUT
    assert "animation-timeline: --page" in LAYOUT and "@keyframes leave" in LAYOUT


def test_no_link_or_button_changes_size_under_the_mouse():
    for names, rule in re.findall(r"([^{}]+)\{([^{}]*)\}", LAYOUT):
        if ":hover" in names:
            assert not re.search(r"padding|margin|width|height|font-size|border:", rule), names.strip()
