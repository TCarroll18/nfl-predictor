"""The home page: the next game, links to the other pages, and how the final test went."""

import pandas as pd
import streamlit as st

from src.home import describe_last_week, draw_next, draw_number, find_next, read_test
from src.picks import picks_for_week
from views.common import load_finished, load_forecasts, load_log, load_score_log, read_json, show_update_notice
from views.layout import (
    GAMES,
    HOW,
    PROPS,
    QUICK,
    RECORD,
    TEAMS,
    draw_rows,
    draw_tile,
    draw_top_links,
)

CODE = "https://github.com/TCarroll18/nfl-predictor"


def load_scores(season):
    """The season's final scores, or the saved copy without a warning: this page only leaves parts out."""
    try:
        found = load_finished(season)
    except Exception:
        found = read_json("predictions/final_scores.json")
    return {game: tuple(result["score"]) for game, result in found.items()}


def load_weeks():
    """Return {(season, week): its picks} for the newest logged season."""
    log, teams, now = load_log(), read_json("outputs/teams.json"), pd.Timestamp.now(tz="UTC")
    season = int(log["season"].max())
    scores, forecasts, score_log = load_scores(season), load_forecasts(), load_score_log()
    weeks = sorted(log[log["season"] == season]["week"].unique())
    return {
        (season, int(week)): picks_for_week(log, season, week, teams, {}, scores, now, forecasts, score_log)
        for week in weeks
    }


def find(read, *args):
    """A part's numbers, or None if anything it needs is missing or damaged."""
    try:
        return read(*args)
    except Exception:
        return None


weeks = find(load_weeks) or {}
newest = max(weeks, default=None)
coming = find(find_next, [pick for picks in weeks.values() for pick in picks])
last_week = find(describe_last_week, weeks)
test = find(lambda: read_test(read_json("outputs/stage6_results.json")))

with st.container(key="hero", gap=None):
    draw_top_links()
    words, card = st.columns([1, 1], vertical_alignment="center", gap="large")
    with words.container(key="hero_words", gap=None):
        st.title("NFL Game Predictor", anchor=False)
        st.html('<p class="subtitle">Forecasts every NFL game and grades its own picks in public.</p>')
        with st.container(key="hero_buttons", horizontal=True):
            with st.container(key="button_games", width="content"):
                st.page_link(GAMES, label="See this week’s games")
            with st.container(key="button_how", width="content"):
                st.page_link(HOW, label="How I built it")
    if coming:
        card.html(draw_next(coming))
show_update_notice()

with st.container(key="tiles"):
    games = f"{len(weeks[newest])} picks, Week {newest[1]}" if newest else "Winner, spread and total"
    draw_tile(GAMES, "This week’s games", games, ":material/event_available:", "tile_games")
    draw_tile(PROPS, "Player props", "Rated 1 to 5 stars", ":material/star:", "tile_props")
    draw_rows([
        (QUICK, "Quick picks", "Strongest picks on one screen"),
        (RECORD, "Track record", last_week or "How the picks turned out"),
        (TEAMS, "Team ratings", "All 32 teams, best to worst"),
    ])  # fmt: skip

with st.container(key="tested"):
    with st.container(key="tested_words", gap=None):
        st.subheader("Does it work?", anchor=False)
        if test:
            st.html("<p>It was tested on games it had never seen. It came close to the betting market, but didn’t beat it.</p>")
        st.html(
            f'<p class="soft">Built by Thomas Carroll with Python, scikit-learn and Streamlit. '
            f'<a href="{CODE}" target="_blank" rel="noopener">See the code</a></p>'
        )
        with st.container(key="how_link"):
            st.page_link(HOW, label="How I built and tested it")
    if test:
        years = test["years"]
        st.html('<div class="numbers">' + draw_number(test["model"], f"of winners right, over {test['games']} test games from {years}", main=True)
                + draw_number(test["market"], "for betting favorites in the same games") + "</div>")  # fmt: skip
