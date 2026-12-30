"""The parts around every page: the green header, the links across the top, and the tabs on phones.

All links are Streamlit's own page links, so moving around never reloads the app.
"""

import streamlit as st

from src.site_style import CLOUD, LAYOUT
from views.common import show_update_notice

HOME, GAMES, PROPS = "views/home.py", "views/picks.py", "views/player_props.py"
QUICK, RECORD, TEAMS = "views/quick_picks.py", "views/track_record.py", "views/ratings.py"
HOW, MORE = "views/how_it_works.py", "views/more.py"

TOP = [
    (HOME, "Home"), (GAMES, "This week’s games"), (PROPS, "Player props"), (QUICK, "Quick picks"),
    (RECORD, "Track record"), (TEAMS, "Team ratings"), (HOW, "How it works"),
]  # fmt: skip
TABS = [
    (HOME, "Home", ":material/home:"), (GAMES, "Games", ":material/calendar_today:"),
    (PROPS, "Props", ":material/star:"), (RECORD, "Record", ":material/bar_chart:"), (MORE, "More", ":material/menu:"),
]  # fmt: skip
IN_MORE = [QUICK, TEAMS, HOW]


def draw_frame(current):
    """Draw the styles and the phone tabs. `current` is this page's file, such as "views/picks.py"."""
    st.session_state["page_file"] = current
    st.html(LAYOUT)
    if "streamlit.app" in (st.context.url or ""):  # Streamlit's own badges cover the corner there
        st.html(CLOUD)
    with st.container(key="tabs", horizontal=True, wrap=False, gap=None):
        for file, label, icon in TABS:
            is_here = file == current or (file == MORE and current in IN_MORE)
            with st.container(key=f"tab_{label.lower()}{'_here' if is_here else ''}"):
                st.page_link(file, label=label, icon=icon, width="stretch")
                say_if_here(is_here)


def say_if_here(is_here):
    """Tell screen readers which link is this page, because Streamlit's links can't."""
    if is_here:
        st.html('<span class="sr">Current page</span>')


def draw_top_links():
    current = st.session_state["page_file"]
    with st.container(key="top_links", horizontal=True, gap=None):
        for file, label in TOP:
            with st.container(key=f"top_{file[6:-3]}{'_here' if file == current else ''}", width="content"):
                st.page_link(file, label=label)
                say_if_here(file == current)


def show_header(title=None, subtitle=""):
    """Draw the green header. Without a title, return a place for one that depends on the page."""
    with st.container(key="header", gap=None):
        draw_top_links()
        with st.container(key="back"):
            st.page_link(HOME, label="Home", icon=":material/arrow_back_ios_new:")
        place = st.empty()
        if title:
            place.title(title, anchor=False)
        if subtitle:
            st.html(f'<p class="subtitle">{subtitle}</p>')
    show_update_notice()
    return place


def draw_rows(rows, key="rows"):
    """A card of links, one under another: (page, title, what it has)."""
    with st.container(key=key, gap=None):
        for file, title, text in rows:
            with st.container(key=f"row_{file[6:-3]}", gap=None):
                st.page_link(file, label=title, icon=":material/chevron_right:", icon_position="right", width="stretch")
                st.html(f"<p>{text}</p>")


def draw_tile(file, title, text, icon, key):
    """A big colored link. All of it can be tapped."""
    with st.container(key=key, gap=None):
        st.page_link(file, label=title, icon=icon, width="stretch")
        st.html(f"<p>{text}</p>")
