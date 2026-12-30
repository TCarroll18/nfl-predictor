"""The dashboard. Run from the project folder: streamlit run app.py

It only reads saved files and final scores. It never makes a prediction.
"""

import streamlit as st

from views.common import refresh_files
from views.layout import GAMES, HOME, HOW, MORE, PROPS, QUICK, RECORD, TEAMS, draw_frame

st.set_page_config(page_title="NFL Game Predictor", page_icon="🏈", layout="wide")

TITLES = {
    HOME: "Home", GAMES: "This week’s games", PROPS: "Player props", QUICK: "Quick picks",
    RECORD: "Track record", TEAMS: "Team ratings", HOW: "How it works", MORE: "More",
}  # fmt: skip
pages = {file: st.Page(file, title=title, default=file == HOME) for file, title in TITLES.items()}
page = st.navigation(list(pages.values()), position="hidden")  # views/layout.py draws the links
refresh_files()  # once for the whole page, so it can't change halfway through
draw_frame(next(file for file, one in pages.items() if one == page))
page.run()
