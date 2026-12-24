"""The dashboard. Run from the project folder: streamlit run app.py

It only reads saved files and final scores. It never makes a prediction.
"""

import streamlit as st

st.set_page_config(page_title="NFL picks", page_icon="🏈", layout="wide")

st.navigation(
    [
        st.Page("views/picks.py", title="Picks", default=True),
        st.Page("views/player_props.py", title="Player props"),
        st.Page("views/track_record.py", title="Track record"),
        st.Page("views/ratings.py", title="Ratings"),
        st.Page("views/how_it_works.py", title="How it works"),
    ],
    position="top",
).run()
