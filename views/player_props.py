"""This week's player projections, beside the lines saved before kickoff."""

import pandas as pd
import streamlit as st

from src.live_props import PROPS_LOG
from src.picks import list_weeks, picks_for_week
from src.prop_cards import MARKET_NAMES, STYLE, draw_game, list_props, most_common_lines
from src.style import draw_panel
from views.common import FOLDER, load_log, load_prop_lines, read_json, show_last_updated

ALL_GAMES = "All games"

teams = read_json("outputs/teams.json")
models = read_json("outputs/stage10_models.json")
markets = {name: MARKET_NAMES[name] for name in models["with_lines"]}

st.title("Player props")
show_last_updated()
st.html(
    draw_panel(
        "<p><strong>Ours</strong> is our middle estimate: he should land above it about as "
        "often as below. <strong>Last 8</strong> is his average over his last 8 games. "
        "<strong>Line</strong> is the most common sportsbook line, saved before kickoff.</p>"
        '<p class="note">On 2018 to 2022 these projections were closer than a player’s recent '
        "average. They haven’t been tested on 2023 to 2026 or against real lines, so we don’t "
        "show a chance of going over yet. This isn’t betting advice.</p>",
    )
)
if models["failed"]:
    names = ", ".join(MARKET_NAMES[name] for name in models["failed"])
    st.html(
        draw_panel(
            f"<p><strong>Left out:</strong> {names}. Our projection didn’t beat a player’s "
            "last 8 games on 2018 to 2022.</p>"
        )
    )

path = FOLDER / PROPS_LOG
if not path.exists():
    st.html(draw_panel('<p class="big">No projections yet</p><p>They appear after the next update.</p>'))
    st.stop()

log = pd.read_csv(path)
game_column, week_column = st.columns([3, 1], vertical_alignment="bottom")
season, week = week_column.selectbox(
    "Week", list_weeks(log), format_func=lambda choice: f"Week {choice[1]}, {choice[0]}"
)
picks = picks_for_week(load_log(), season, week, teams, {}, {}, pd.Timestamp.now(tz="UTC"))
picks = {pick.game_id: pick for pick in sorted(picks, key=lambda pick: pick.kickoff)}
games = [game for game in picks if game in set(log["game_id"])]
chosen = game_column.selectbox(
    "Game",
    [ALL_GAMES, *games],
    format_func=lambda game: (
        game if game == ALL_GAMES else f"{picks[game].away.nick} at {picks[game].home.nick}"
    ),
)
market = st.segmented_control(
    "Show", list(markets), default=next(iter(markets)), format_func=markets.get, required=True,
    wrap=True,
)  # fmt: skip

lines = load_prop_lines()
if lines is None:
    st.info("Sportsbook lines aren’t available right now, so only our projections are shown.")
found = {} if lines is None else most_common_lines(lines)
props = list_props(log, season, week, market, teams, found)
shown = [game for game in games if game in props and chosen in (ALL_GAMES, game)]
if not shown:
    st.html(draw_panel("<p>No players here for this market.</p>"))
for game in shown:
    st.html(draw_panel(STYLE, draw_game(picks[game], props[game])))

st.html(
    draw_panel(
        "<p class=\"note\"><strong>Expanded role</strong> means he usually does less, but is "
        "expected to start because someone ahead of him is out. Those projections are less "
        "certain. Lines are saved on the day of the game, or the evening before a morning "
        "one, so earlier in the week they say None.</p>",
    )
)
