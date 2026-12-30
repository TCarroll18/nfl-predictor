"""This week's player projections, beside the lines saved before kickoff."""

from dataclasses import replace

import pandas as pd
import streamlit as st

from src.live_props import PROPS_LOG
from src.picks import list_weeks, picks_for_week
from src.prop_cards import (
    MARKET_NAMES,
    STYLE,
    draw_list,
    last_saved_lines,
    list_props,
    most_common_lines,
    search_props,
)
from src.prop_hand import HAND_FILE, add_hand, read_hand
from src.prop_lines import describe_save, last_saves, late_is_missing
from src.prop_new import MEASURED
from src.prop_new_live import lines_for_new, merge_details
from src.prop_reasons import CUTOFFS, DETAILS
from src.prop_record import GAP_CUTOFFS
from src.star_cards import (
    LEVELS,
    count_levels,
    describe_empty,
    draw_stars,
    draw_why,
    find_crowded,
    keep_props,
    level,
    name_level,
    sort_props,
)
from src.star_cards import STYLE as STAR_STYLE
from src.stars import OVER, UNDER, add_ratings, last_ratings
from src.style import draw_panel
from views.common import (
    load_hidden,
    load_log,
    load_new_props,
    load_prop_lines,
    load_scores_or_warn,
    load_star_log,
    read_csv,
    read_json,
    show_last_updated,
)
from views.layout import show_header

ALL, ALL_GAMES = "All", "All games"
SIDES = {ALL: "All", OVER: "Overs", UNDER: "Unders"}
MATCHUPS = {ALL: "All", "plus": "Easier", "neutral": "Average", "minus": "Tougher"}
STARS_FIRST, GAP_FIRST = "Stars", "Biggest gap from the line"
MOST_GAPS = 15
STARS = (draw_stars, draw_why)
# Every filter, and what it is when nothing is filtered. A phone needs room to tap each button.
DEFAULTS = {"stars": [ALL], "game": ALL_GAMES, "stat": ALL, "side": ALL, "matchup": ALL, "order": STARS_FIRST}
BUTTONS = """<style>
.st-key-stars button, .st-key-stat button, .st-key-side button, .st-key-matchup button { min-height: 44px; min-width: 44px; }
.st-key-stars [role="group"] { flex-wrap: wrap; row-gap: 8px; }
.st-key-more_button { display: none; }
@media (max-width: 640px) { .st-key-more_button { display: flex; } .st-key-more_button button { min-height: 44px; } }
</style>"""
# Only phones hide the other filters. Wider screens always show them.
HIDE_FILTERS = """<style>
@media (max-width: 640px) { .st-key-more_filters, .st-key-week_filter { display: none; } }
</style>"""
HOW_TO_READ = """<details class="guide"><summary>How to read this</summary>
<p><strong>Ours</strong> is our middle estimate: he should land above it about as often as below.
<strong>Last 8</strong> is his average over his last 8 games. <strong>Line</strong> is the most
common sportsbook line, saved before kickoff.</p>
<p><strong>Stars</strong> rank how strong the case is for one side of the line, from 1 to 5. They start from how
far the line is into his likely range, which comes from how far our projections missed on 2018 to 2022. Then a
matchup can add or take off half a star. One star comes off if the best price for our side is worse than −130, if he
is Questionable, or if the line moved away from our side. Rushing yards already count the matchup and
Questionable in the range. For RB receptions and RB receiving yards the matchup is shown and not scored.</p>
<p><strong>Stars aren’t proven against real lines.</strong> Sportsbooks know things we don’t, so a 5-star case is
weaker than it looks. The Track record page grades them. In testing, the strongest passing yards cases ran about 4
points too confident, and the stronger RB receptions and RB receiving yards cases may have too.</p>
<p><strong>Skip</strong> means no stars: he is stepping in for a main starter, his team’s quarterback is unconfirmed, there
is no recent line or price, or he doesn’t have enough history. QB rushing yards aren’t rated, because their ranges
were too confident in testing.</p>
<p>On 2018 to 2022 these projections were closer than a player’s recent average. They haven’t been
tested on 2023 to 2026, so we don’t show a chance of going over yet. The Track record page grades
them against real lines, from December 24, 2026 on.</p>
<p><strong>RB receptions, RB receiving yards and QB rushing yards</strong> are newer, and run slightly
high: players beat them about 46% of the time on 2018 to 2022, not half. A quarterback who isn’t
confirmed gets no rushing projection.</p>
<p><strong>The matchup label</strong> shows how much the opponent moves a projection, next to an
average defense. It rates the opponent, not the line: a player can have an easier matchup and still
be under his line. On 2018 to 2022, the top 10% were Much easier and the next 15% Easier. Tougher
works the same way. These effects are small: a rushing projection usually misses by about 27 yards. The
labels haven’t been tested on their own.</p>
<p><strong>What drives it</strong> starts with his recent workload and efficiency against
an average defense, in an even game with no wind and nobody out. Then it adds the real numbers one
at a time. No wind effect can mean calm, indoors or no forecast yet.</p>
<p><strong>Expanded role</strong> means he usually does less, but is expected to start because
someone ahead of him is out. Those projections are less certain.</p>
<p><strong>Not enough history</strong> means an expanded role receiver or tight end has had fewer than 8
targets in his last 8 games, or under one a game if he has played fewer. We leave his number out. The
cutoff is a display choice, not a proven line.</p>
<p><strong>Stepping in for a main starter</strong> means that and more: the player who is out has the most
carries a game of the team’s backs, or the most targets of its wide receivers and tight ends. We have
been too low on these players more often than not. A fix we tested didn’t make the projections more
accurate, so they stay as they are.</p>
<p><strong>Rising young receiver</strong> means he is in his first two seasons, and his last 3 games
averaged at least 1.5 more targets than his last 8. It’s information only. It isn’t a pick, and it
doesn’t change the order.</p>
<p><strong>Left last game injured</strong> means the play-by-play named him as injured, and he played
much less than usual. That game is left out of his Role Score, the work we expect from his recent games, so his number may be too high.</p>
<p><strong>Opponent missing 2+ starting corners</strong> adds 2.4% to a WR or TE’s receiving yards and 2.5% to
his catches. This was the owner’s decision, and it hasn’t passed our usual test.</p>
<p><strong>Top receiver out</strong> means his team’s top receiver, with 7 or more targets a game, has just gone
out. Main group WRs and TEs get 3.9% more yards and 3% more catches. Expanded role ones get 10.2% and 7.9% more. The
quarterback’s passing yards go down 2.1%. This was also the owner’s decision, and it hasn’t passed our usual test.</p>
<p><strong>Set by hand</strong> means we replaced the model’s number on this page, and says why. The
model’s number is still the one we grade and use in Quick picks. Hand-set players are left out of
“Biggest gap from the line”.</p>
<p><strong>Lines</strong> are saved twice: the evening before the game, and again in the last few hours
before kickoff. Thursday games are first saved around noon that day. Before that they say None. The day
and time under each line are when it was saved, Eastern time. It may have moved since. If the late save
didn’t happen, the game says its late lines are missing.</p></details>"""

teams = read_json("outputs/teams.json")
models = read_json("outputs/stage10_models.json")
markets = {name: MARKET_NAMES[name] for name in models["with_lines"]}

show_header("Player props")
show_last_updated()
st.write("Our projections, not yet proven against real sportsbook lines. This isn’t betting advice.")
st.html(draw_panel(HOW_TO_READ))
if models["failed"]:
    names = ", ".join(MARKET_NAMES[name] for name in models["failed"])
    st.html(
        draw_panel(
            f"<p><strong>Left out:</strong> {names}. Our projection didn’t beat a player’s "
            "last 8 games on 2018 to 2022.</p>"
        )
    )

log = read_csv(PROPS_LOG)
if log is None:
    st.html(draw_panel('<p class="big">No projections yet</p><p>They appear after the next update.</p>'))
    st.stop()
new_log, new_details, new_cutoffs = load_new_props()
if new_log is not None:
    log = pd.concat([log, new_log], ignore_index=True)
    markets |= {name: MARKET_NAMES[name] for name in MEASURED}

def keep_choices():
    """Bring back this visitor's filters after they look at another page."""
    saved = st.session_state.setdefault("props_filters", DEFAULTS.copy())
    for name, value in saved.items():
        st.session_state.setdefault(name, value)


def clear_filters():
    for name, value in DEFAULTS.items():
        st.session_state[name] = value


def tidy_stars():
    """All turns the others off, and any other button turns All off."""
    now, before = st.session_state["stars"], st.session_state["props_filters"]["stars"]
    if not now or (ALL in now and ALL not in before):
        st.session_state["stars"] = [ALL]
    else:
        st.session_state["stars"] = [name for name in now if name != ALL]


def switch_filters():
    st.session_state["filters_open"] = not st.session_state.get("filters_open", False)


def name_more_filters():
    """Say how many of the hidden filters are on, so none is forgotten."""
    if st.session_state.get("filters_open"):
        return "Fewer filters"
    used = sum(st.session_state[name] != DEFAULTS[name] for name in ["stat", "side", "matchup", "order"])
    return f"More filters ({used} on)" if used else "More filters"


def show_level(name):
    st.session_state["stars"] = [name]


keep_choices()
st.html(BUTTONS)
search = st.text_input("Search for a player", placeholder="Such as Barkley")
stars_place = st.container()  # drawn last, because its counts depend on the other filters
game_column, week_column = st.columns([3, 1], vertical_alignment="bottom")
season, week = week_column.container(key="week_filter").selectbox(
    "Week", list_weeks(log), format_func=lambda choice: f"Week {choice[1]}, {choice[0]}"
)
scores = load_scores_or_warn(season)
picks = picks_for_week(load_log(), season, week, teams, {}, scores, pd.Timestamp.now(tz="UTC"))
picks = {pick.game_id: pick for pick in sorted(picks, key=lambda pick: pick.kickoff)}
games = [game for game in picks if game in set(log["game_id"])]
if st.session_state["game"] not in games:  # such as after changing the week
    st.session_state["game"] = ALL_GAMES
if st.session_state["stat"] not in markets:
    st.session_state["stat"] = ALL


def name_game(game):
    return f"{picks[game].away.nick} at {picks[game].home.nick}"


chosen = game_column.selectbox(
    "Game", [ALL_GAMES, *games], format_func=lambda game: game if game == ALL_GAMES else name_game(game), key="game"
)
if not st.session_state.get("filters_open"):
    st.html(HIDE_FILTERS)
st.container(key="more_button").button(name_more_filters(), on_click=switch_filters, width="stretch")
more = st.container(key="more_filters")
stat = more.segmented_control(
    "Stat", [ALL, *markets], format_func=lambda name: markets.get(name, ALL), required=True, wrap=True, key="stat"
)
side = more.segmented_control("Over or under", list(SIDES), format_func=SIDES.get, required=True, wrap=True, key="side")
matchup = more.segmented_control(
    "Matchup", list(MATCHUPS), format_func=MATCHUPS.get, required=True, wrap=True, key="matchup"
)
more.caption(
    "Matchup labels rate the opponent, not the line. A player can have an easier matchup and still "
    "be under his line."
)
order_column, clear_column = more.columns([3, 1], vertical_alignment="bottom")
order = order_column.selectbox("Sort by", [STARS_FIRST, GAP_FIRST], key="order")
clear_column.button("Clear filters", on_click=clear_filters, width="stretch")

lines = load_prop_lines()
if lines is None:
    st.info("Sportsbook lines aren’t available right now, so only our projections are shown.")
found = {} if lines is None else most_common_lines(lines)
if lines is not None and new_log is not None:
    found |= most_common_lines(lines_for_new(last_saved_lines(lines)))
times = {} if lines is None else last_saves(last_saved_lines(lines))
saved = merge_details(read_json(DETAILS), new_details)
cutoffs = read_json(CUTOFFS) | new_cutoffs
hidden = load_hidden()
try:
    ratings = last_ratings(load_star_log())
except Exception:  # a damaged file only loses the stars
    ratings = {}
try:
    hand = read_hand(read_csv(HAND_FILE), season, week)
except (OSError, ValueError):  # a damaged file only loses the hand-set numbers
    hand = {}
now = pd.Timestamp.now(tz="UTC")
notes = {game: describe_save(picks[game].kickoff, times.get(game), now) for game in games}


def list_market(name):
    """One stat's props, in the order of their games, with stars."""
    listed = add_hand(list_props(log, season, week, name, teams, found, saved, cutoffs, hidden), hand)
    props = [replace(prop, save_note=notes[game]) for game in games for prop in listed.get(game, [])]
    return add_ratings(props, ratings)


everyone = [prop for name in markets for prop in list_market(name)]

if search.strip():  # look through every game and every kind of projection
    matches = search_props({"all": {"all": everyone}}, search)
    st.write("Searching every game and stat this week. Clear the search to use the filters.")
    if matches:
        st.html(draw_panel(STYLE, STAR_STYLE, draw_list(matches, picks, name_market=True, stars=STARS)))
    else:
        st.html(draw_panel("<p>No player with a projection this week matches that name.</p>"))
    st.stop()

if not ratings:
    st.info("Star ratings aren’t available right now. They come with the next update.")
crowded = find_crowded([p for p in everyone if picks[p.game_id].status != "final"])
if crowded:
    games = ", ".join(f"{name_game(game)} ({count})" for game, count in crowded.items())
    st.warning(
        f"3 or more props with 4 or more stars in the same game: {games}. "
        "Props from one game can all miss together."
    )

filtered = [p for p in everyone if chosen in (ALL_GAMES, p.game_id) and stat in (ALL, p.market)]
filtered = keep_props(filtered, None if side == ALL else side, None if matchup == ALL else matchup)
counts = count_levels(filtered)
labels = {ALL: f"All ({len(filtered)})"} | {name: f"{name_level(name)} ({counts[name]})" for name in LEVELS}
levels = stars_place.pills(
    "Stars", [ALL, *LEVELS], selection_mode="multi", format_func=labels.get, key="stars", on_change=tidy_stars, wrap=True
)
levels = levels or [ALL]
st.session_state["props_filters"] = {name: st.session_state[name] for name in DEFAULTS} | {"stars": levels}

shown = [prop for prop in filtered if ALL in levels or level(prop) in levels]
if order == GAP_FIRST:
    st.write(
        f"The {MOST_GAPS} projections furthest from the line, for how much that stat usually misses, widest first. A "
        "wide gap isn’t evidence that we’re right."
    )
    shown = [p for p in shown if p.line is not None and p.hand is None and not p.is_hidden]
    shown = sorted(shown, key=lambda p: -abs(p.gap) / GAP_CUTOFFS[p.market][1])[:MOST_GAPS]
else:
    shown = sort_props(shown)
if chosen != ALL_GAMES:
    st.caption(notes[chosen])
missing = [name_game(game) for game in games if game in times and late_is_missing(picks[game].kickoff, times[game], now)]
if missing:
    st.caption(f"Late lines are missing for {', '.join(missing)}. Those games show early lines.")


def show(props):
    st.html(draw_panel(STYLE, STAR_STYLE, draw_list(props, picks, name_market=stat == ALL, stars=STARS)))


# As on the Picks page: games to play, then started, then finished ones out of the way.
upcoming, started, finished = (
    [prop for prop in shown if picks[prop.game_id].status == status] for status in ["upcoming", "started", "final"]
)
if upcoming:
    show(upcoming)
if started:
    st.subheader("Started")
    show(started)
if finished:
    count = len({prop.game_id for prop in finished})
    # Open if there is nothing else to see, such as in a past week.
    with st.expander(f"Finished games ({count})", expanded=not (upcoming or started)):
        show(finished)
if not shown:
    if ALL in levels or order == GAP_FIRST:
        text, lower = "No players here for this choice.", None
    else:
        text, lower = describe_empty(levels, counts)
        text += " Try the next level down." if lower else " Try clearing the filters."
    st.html(draw_panel(f"<p>{text}</p>"))
    if lower:
        st.button(f"Show {labels[lower]}", on_click=show_level, args=(lower,))
