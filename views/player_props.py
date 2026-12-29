"""This week's player projections, beside the lines saved before kickoff."""

import pandas as pd
import streamlit as st

from src.live_props import PROPS_LOG
from src.picks import list_weeks, picks_for_week
from src.prop_cards import (
    MARKET_NAMES,
    STYLE,
    draw_game,
    draw_list,
    filter_props,
    last_saved_lines,
    list_props,
    most_common_lines,
    search_props,
)
from src.prop_hand import HAND_FILE, add_hand, read_hand
from src.prop_lines import describe_save, last_saves
from src.prop_new import MEASURED
from src.prop_new_live import lines_for_new, merge_details
from src.prop_reasons import CUTOFFS, DETAILS
from src.style import draw_panel
from views.common import (
    load_hidden,
    load_log,
    load_new_props,
    load_prop_lines,
    load_scores_or_warn,
    read_csv,
    read_json,
    show_last_updated,
)

ALL_GAMES = "All games"
VIEWS = {"all": "All players", "plus": "Easier matchups", "minus": "Tougher matchups",
         "gap": "Biggest gap from the line"}  # fmt: skip
MOST_GAPS = 15
HOW_TO_READ = """<details class="guide"><summary>How to read this</summary>
<p><strong>Ours</strong> is our middle estimate: he should land above it about as often as below.
<strong>Last 8</strong> is his average over his last 8 games. <strong>Line</strong> is the most
common sportsbook line, saved before kickoff.</p>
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

st.title("Player props")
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

search = st.text_input("Search for a player", placeholder="Such as Barkley")
game_column, week_column = st.columns([3, 1], vertical_alignment="bottom")
season, week = week_column.selectbox(
    "Week", list_weeks(log), format_func=lambda choice: f"Week {choice[1]}, {choice[0]}"
)
scores = load_scores_or_warn(season)
picks = picks_for_week(load_log(), season, week, teams, {}, scores, pd.Timestamp.now(tz="UTC"))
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

view = st.segmented_control(
    "Matchups", list(VIEWS), default="all", format_func=VIEWS.get, required=True, wrap=True
)

st.caption(
    "Matchup labels rate the opponent, not the line. A player can have an easier matchup and still "
    "be under his line."
)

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
    hand = read_hand(read_csv(HAND_FILE), season, week)
except (OSError, ValueError):  # a damaged file only loses the hand-set numbers
    hand = {}


def list_market(name):
    return add_hand(list_props(log, season, week, name, teams, found, saved, cutoffs, hidden), hand)


if search.strip():  # look through every game and every kind of projection
    by_market = {name: list_market(name) for name in markets}
    matches = [prop for prop in search_props(by_market, search) if prop.game_id in picks]
    st.write("Searching every game and stat this week. Clear the search to use the filters.")
    if matches:
        st.html(draw_panel(STYLE, draw_list(matches, picks, name_market=True)))
    else:
        st.html(draw_panel("<p>No player with a projection this week matches that name.</p>"))
    st.stop()

props = list_market(market)
shown = [game for game in games if game in props and chosen in (ALL_GAMES, game)]
EXPLAIN = {
    "gap": f"The {MOST_GAPS} projections furthest from the line, widest first. A wide gap isn’t "
    "evidence that we’re right.",
    "matchup": "Biggest effect first, as a share of the projection. Much easier or tougher ones are included.",
}
if view != "all":
    st.write(EXPLAIN["gap" if view == "gap" else "matchup"])


def find_players(status):
    """The games to show with this status, or for a filter, the players in them."""
    these = [game for game in shown if picks[game].status == status]
    if view == "all":
        return these
    found_players = filter_props({game: props[game] for game in these}, view)
    return found_players[:MOST_GAPS] if view == "gap" else found_players


def when_saved(game):
    return describe_save(picks[game].kickoff, times.get(game), pd.Timestamp.now(tz="UTC"))


def show(found_players):
    if view == "all":
        for game in found_players:
            st.html(draw_panel(STYLE, draw_game(picks[game], props[game], when_saved(game))))
    else:
        st.html(draw_panel(STYLE, draw_list(found_players, picks)))


# As on the Picks page: games to play, then started, then finished ones out of the way.
upcoming, started, finished = map(find_players, ["upcoming", "started", "final"])
if upcoming:
    show(upcoming)
if started:
    st.subheader("Started")
    show(started)
if finished:
    count = len({game if view == "all" else game.game_id for game in finished})
    # Open if there is nothing else to see, such as in a past week.
    with st.expander(f"Finished games ({count})", expanded=not (upcoming or started)):
        show(finished)
if not (upcoming or started or finished):
    st.html(draw_panel("<p>No players here for this choice.</p>"))
