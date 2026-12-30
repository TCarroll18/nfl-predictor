"""This week's picks, one card for each game."""

import pandas as pd
import streamlit as st

from src.cards import draw_cards
from src.picks import (
    biggest_disagreements,
    biggest_line_gaps,
    group_by_day,
    list_weeks,
    most_confident,
    picks_for_week,
)
from views.common import (
    load_extras,
    load_forecasts,
    load_key_matchups,
    load_log,
    load_score_log,
    load_scores_or_warn,
    read_json,
    show_status,
)
from views.layout import show_header

ALL, DISAGREE = "All games", "Biggest disagreements"
SPREADS, TOTALS = "Biggest spread gaps", "Biggest total gaps"
CONFIDENT = "Most confident"

log = load_log()
teams = read_json("outputs/teams.json")
details = read_json("predictions/live_details.json")

title = show_header()
show_status()
view_column, week_column = st.columns([3, 1], vertical_alignment="bottom")
season, week = week_column.selectbox(
    "Week", list_weeks(log), format_func=lambda choice: f"Week {choice[1]}, {choice[0]}"
)
view = view_column.segmented_control(
    "Show", [ALL, DISAGREE, SPREADS, TOTALS, CONFIDENT], default=ALL, required=True, wrap=True
)
title.title(f"Week {week} picks")

scores = load_scores_or_warn(season)

picks = picks_for_week(
    log, season, week, teams, details, scores, pd.Timestamp.now(tz="UTC"), load_forecasts(),
    load_score_log(),
)
matchups = load_key_matchups(picks, season, week, teams)
extras = load_extras(picks)
upcoming = [pick for pick in picks if pick.status == "upcoming"]
next_id = upcoming[0].game_id if upcoming else None

if upcoming and not all(pick.final_injuries for pick in upcoming):
    st.info("Final injury reports weren't out for every game when these picks were logged.")


def show_list(games):
    """Show filtered games in one list, with the day on each card."""
    if games:
        st.html(draw_cards(games, next_id, show_day=True, matchups=matchups, extras=extras))
    else:
        st.write("None this week.")


if view == ALL:
    for day, games in group_by_day([pick for pick in picks if pick.status != "final"]):
        st.subheader(day)
        st.html(draw_cards(games, next_id, matchups=matchups, extras=extras))
    finished = [pick for pick in picks if pick.status == "final"]
    if finished:
        with st.expander(f"Finished games ({len(finished)})"):
            for day, games in group_by_day(finished):
                st.subheader(day.removeprefix("Finished: "))
                st.html(draw_cards(games, matchups=matchups, extras=extras))
elif view == DISAGREE:
    st.write(
        "The model and the betting market pick different winners, or their "
        "chances are at least 10 points apart. Widest gaps first."
    )
    show_list(biggest_disagreements(picks))
elif view in (SPREADS, TOTALS):
    what = "spread" if view == SPREADS else "total"
    st.write(
        f"Our predicted {what} is more than 4 points from the betting market's. "
        "Widest gaps first. In past games, wider gaps weren't right more often."
    )
    show_list(biggest_line_gaps(picks, what))
else:
    st.write("Picks with a chance of 65% or more, highest first.")
    show_list(most_confident(picks))
