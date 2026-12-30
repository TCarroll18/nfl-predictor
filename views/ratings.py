"""Current team and quarterback ratings, as the model sees them."""

import pandas as pd
import streamlit as st

from src.ratings import DROPBACKS_PER_GAME, rank_qbs, rank_teams
from src.style import draw_panel, draw_table, team_name
from views.common import read_json, show_last_updated
from views.layout import show_header

TEAMS, QBS = "Teams", "Quarterbacks"

teams = read_json("outputs/teams.json")
ratings = read_json("predictions/ratings.json")

show_header("Team ratings")
show_last_updated()
if not ratings:
    st.info("No ratings saved yet. Run: python -m scripts.save_ratings")
    st.stop()

day = pd.Timestamp(ratings["last_game_date"])
st.write(
    f"Through week {ratings['week']}, {ratings['season']}. "
    f"Last game included: {day:%B} {day.day}."
)
view = st.segmented_control("Show", [TEAMS, QBS], default=TEAMS, required=True)

if view == TEAMS:
    rows = [
        (row["place"], team_name(teams[row["team"]]), f"{row['chance']:.0%}",
         row["offense"], row["defense"])
        for row in rank_teams(ratings)
    ]  # fmt: skip
    st.html(
        draw_panel(
            "<p><strong>Beats an average team</strong> is the chance of winning at a "
            "neutral site, based on past results. It doesn’t include this week’s "
            "quarterback or injuries, which the picks do.</p>",
            draw_table(
                ["#", "Team", "Beats an average team", "Offense", "Defense"], rows, (0, 1)
            ),
            '<p class="note">Offense and defense are ranks from 1 to 32, based on how much '
            "each play helped or hurt. The picks rely mostly on results, so a team can "
            "rank high overall with a middling offense or defense.</p>",
        )
    )
else:
    rows = [
        (row["place"], row["name"] + (" *" if row["little_history"] else ""),
         team_name(teams[row["team"]]), f"{row['points']:+.1f}".replace("-", "−"))
        for row in rank_qbs(ratings)
    ]  # fmt: skip
    st.html(
        draw_panel(
            "<p><strong>Points per game</strong> is how much better or worse than an "
            f"average passer he has been, over {DROPBACKS_PER_GAME} pass plays. Recent "
            "games count most.</p>",
            draw_table(["#", "Quarterback", "Team", "Points per game"], rows, (0, 1, 2)),
            '<p class="note">* Little recent playing time, so this is mostly a starting '
            "guess for new quarterbacks. Each team’s expected starter is shown. Ratings "
            "also reflect his receivers, blockers and play-calling.</p>",
        )
    )
