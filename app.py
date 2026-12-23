"""The dashboard. Run from the project folder: streamlit run app.py

It only reads saved predictions and final scores. It never makes a prediction.
"""

import json
from pathlib import Path

import nflreadpy as nfl
import pandas as pd
import streamlit as st

from src.cards import draw_cards
from src.picks import (
    biggest_disagreements,
    group_by_day,
    list_weeks,
    most_confident,
    picks_for_week,
)

FOLDER = Path(__file__).parent
ALL, DISAGREE, CONFIDENT = "All games", "Biggest disagreements", "Most confident"


def read_json(path):
    return json.loads(path.read_text()) if path.exists() else {}


@st.cache_data(ttl="10m", show_spinner="Checking for final scores...")
def load_scores(season):
    """Return {game: (away score, home score)} for the season's finished games."""
    nfl.clear_cache()  # nflreadpy keeps its own copy, which would go out of date
    games = nfl.load_schedules([season]).to_pandas()
    games = games.dropna(subset=["home_score", "away_score"])
    return {
        game.game_id: (int(game.away_score), int(game.home_score))
        for game in games.itertuples()
    }


st.set_page_config(page_title="NFL picks", page_icon="🏈", layout="wide")

log = pd.read_csv(FOLDER / "predictions" / "live_log.csv")
teams = read_json(FOLDER / "outputs" / "teams.json")
details = read_json(FOLDER / "predictions" / "live_details.json")

title = st.empty()
view_column, week_column = st.columns([3, 1], vertical_alignment="bottom")
season, week = week_column.selectbox(
    "Week", list_weeks(log), format_func=lambda choice: f"Week {choice[1]}, {choice[0]}"
)
view = view_column.segmented_control(
    "Show", [ALL, DISAGREE, CONFIDENT], default=ALL, required=True, wrap=True
)
title.title(f"Week {week} picks")

try:
    scores = load_scores(season)
except Exception:  # no internet, or the data site is down
    scores = {}
    st.warning("Final scores couldn't be loaded, so finished games may look unfinished.")

picks = picks_for_week(log, season, week, teams, details, scores, pd.Timestamp.now(tz="UTC"))
upcoming = [pick for pick in picks if pick.status == "upcoming"]
next_id = upcoming[0].game_id if upcoming else None

if upcoming and not all(pick.final_injuries for pick in upcoming):
    st.info("Final injury reports weren't out for every game when these picks were logged.")


def show_list(games):
    """Show filtered games in one list, with the day on each card."""
    if games:
        st.html(draw_cards(games, next_id, show_day=True))
    else:
        st.write("None this week.")


if view == ALL:
    for day, games in group_by_day(picks):
        st.subheader(day)
        st.html(draw_cards(games, next_id))
elif view == DISAGREE:
    st.write(
        "The model and the betting market pick different winners, or their "
        "chances are at least 10 points apart. Widest gaps first."
    )
    show_list(biggest_disagreements(picks))
else:
    st.write("Picks with a chance of 65% or more, highest first.")
    show_list(most_confident(picks))
