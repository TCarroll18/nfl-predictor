"""The dashboard. Run from the project folder: streamlit run app.py

It only reads saved files and final scores. It never makes a prediction.
"""

import streamlit as st

from views.common import refresh_files, show_update_notice

st.set_page_config(page_title="NFL picks", page_icon="🏈", layout="wide")

page = st.navigation(
    [
        st.Page("views/quick_picks.py", title="Quick picks", default=True),
        st.Page("views/picks.py", title="Picks"),
        st.Page("views/player_props.py", title="Player props"),
        st.Page("views/track_record.py", title="Track record"),
        st.Page("views/ratings.py", title="Ratings"),
        st.Page("views/how_it_works.py", title="How it works"),
    ],
    position="top",
)
refresh_files()  # once for the whole page, so it can't change halfway through
show_update_notice()
page.run()
