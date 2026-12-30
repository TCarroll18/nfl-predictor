"""The home page: two short lists from the week's numbers."""

import pandas as pd
import streamlit as st

from src.cards import draw_card
from src.live_props import PROPS_LOG
from src.picks import picks_for_week
from src.prop_cards import HEAD as PROPS_HEAD
from src.prop_cards import STYLE as PROPS_STYLE
from src.prop_cards import draw_prop, list_props, most_common_lines
from src.prop_reasons import CUTOFFS, DETAILS
from src.prop_record import RESULTS
from src.quick_cards import (
    HONEST,
    STYLE,
    UNTESTED,
    describe_result,
    draw_rows,
    explain_left_out,
    explain_lines,
    gap_reason,
)
from src.quick_picks import (
    EASTERN,
    PROPS,
    QUICK_LOG,
    TODAY,
    WEEK,
    WINNER,
    grade_row,
    is_fresh,
    last_list,
    load_settings,
    rank,
    read_rows,
    rows_that_count,
)
from src.status import describe_next, read_schedule, short_time
from src.style import draw_panel
from views.common import (
    FOLDER,
    load_extras,
    load_forecasts,
    load_key_matchups,
    load_log,
    load_prop_lines,
    load_score_log,
    load_scores_or_warn,
    read_csv,
    read_json,
    read_text,
)
from views.layout import show_header

SCOPES = {TODAY: "Today", WEEK: "This week"}

settings = load_settings(FOLDER / "outputs" / "quick_picks_settings.json")
now = pd.Timestamp.now(tz="UTC")
today = now.tz_convert(EASTERN).date()
log, teams = load_log(), read_json("outputs/teams.json")
season, week = max(log[["season", "week"]].itertuples(index=False, name=None))

show_header("Quick picks")
status = st.empty()
st.write(f"**{HONEST}** {UNTESTED} This isn’t betting advice.")

scores = load_scores_or_warn(season)
picks = picks_for_week(log, season, week, teams, read_json("predictions/live_details.json"), scores,
                       now, load_forecasts(), load_score_log())  # fmt: skip
matchups, extras = load_key_matchups(picks, season, week, teams), load_extras(picks)
picks = {pick.game_id: pick for pick in sorted(picks, key=lambda pick: pick.kickoff)}
todays = [pick for pick in picks.values() if pick.kickoff.date() == today]
try:
    quick = read_csv(QUICK_LOG)
except ValueError:  # a damaged file. The other pages still work.
    quick = None
lines = load_prop_lines()

scope = st.segmented_control(
    "Show", list(SCOPES), default=TODAY if todays else WEEK, format_func=SCOPES.get, required=True
)
summary, saved = last_list(quick, scope)

workflow = read_text(".github/workflows/update.yml")
last_run = read_json("predictions/last_run.json").get("finished_at_utc")
following = describe_next(
    read_schedule(workflow) if workflow else [], pd.Timestamp(last_run) if last_run else None, now
)
made = short_time(pd.Timestamp(summary["logged_at_utc"]), now) if summary else "not saved yet"
status.caption(f"List updated: {made} · {following}")


# --- What each row opens to ---


def find_players():
    """Return {(game, player, market): the numbers on his card}."""
    props = read_csv(PROPS_LOG)
    if props is None:
        return {}
    ids = props.drop_duplicates(["game_id", "player"]).set_index(["game_id", "player"])["player_id"]
    common = {} if lines is None else most_common_lines(lines)
    details, cutoffs = read_json(DETAILS), read_json(CUTOFFS)
    return {
        (game, ids[game, prop.player], market): prop
        for market in PROPS
        for game, found in list_props(
            props, season, week, market, teams, common, details, cutoffs
        ).items()
        for prop in found
    }


players = {} if quick is None else find_players()


def open_row(row):
    """The full game card. A player's row shows his own details first."""
    card = draw_card(picks[row.game_id], show_day=True, matchups=matchups.get(row.game_id, ""),
                     extra=extras.get(row.game_id), is_open=True)  # fmt: skip
    prop = players.get((row.game_id, row.player_id, row.kind))
    if prop is None:
        return card
    return f"{PROPS_STYLE}{PROPS_HEAD}{draw_prop(prop, is_open=True)}{card}"


def find_tags(rows):
    found = {row: players.get((row.game_id, row.player_id, row.kind)) for row in rows}
    return {row: "Questionable" for row, prop in found.items() if prop and "Questionable" in prop.note}


def show(rows, results=None):
    reasons = {
        row: gap_reason(row, players.get((row.game_id, row.player_id, row.kind)))
        for row in rows
        if row.is_prop
    }
    tags = find_tags(rows)
    st.html(draw_panel(STYLE, draw_rows(rows, picks, open_row, results, tags, today, reasons)))


def say(text):
    st.html(draw_panel(f"<p>{text}</p>"))


# --- Games that have kicked off ---


def find_started():
    """The rows that count from games that have kicked off: today's, or the whole week's."""
    if quick is None:
        return []
    games = {
        pick.game_id
        for pick in (todays if scope == TODAY else picks.values())
        if pick.status != "upcoming"
    }
    counted = rows_that_count(quick)
    rows = read_rows(counted[counted["game_id"].isin(games)], lines)[0]
    return sorted(
        rows, key=lambda row: (picks[row.game_id].kickoff, row.game_id, row.kind != WINNER, row.kind)
    )


started = find_started()
playing = [row for row in started if picks[row.game_id].status != "final"]
finished = [row for row in started if picks[row.game_id].status == "final"]

if playing:
    st.subheader("Playing now")
    show(playing)
    st.caption("Our numbers from before kickoff. There are no live scores or stats here. "
               "These move to Finished once the final score is in.")  # fmt: skip


# --- Why there is no list, or the list ---


def find_problem():
    """Say in plain words why there is nothing to show, or return ""."""
    if scope == TODAY:
        if not todays:
            ahead = [pick for pick in picks.values() if pick.status == "upcoming"]
            after = f" The next one is on {ahead[0].kickoff:%A}." if ahead else ""
            return f"No games today.{after}"
        if all(pick.status != "upcoming" for pick in todays):
            return "All of today’s games have kicked off."
    elif all(pick.status != "upcoming" for pick in picks.values()):
        return "Every game this week has kicked off."
    if summary is None:
        return "The first list is saved with the next update."
    made_at = pd.Timestamp(summary["logged_at_utc"])
    if scope == TODAY and made_at.tz_convert(EASTERN).date() != today:
        return "Today’s list is saved with the next update."
    if not is_fresh(made_at, now, settings["fresh_hours"]):
        return "The last list is over a day old, so it’s hidden until the next update."
    if (summary["season"], summary["week"]) != (season, week):
        return "This week’s list is saved with the next update."
    return ""


problem = find_problem()
rows, missing = ([], 0) if problem else read_rows(saved, lines)
rows = [row for row in rows if picks[row.game_id].status == "upcoming"]
winners = sorted([row for row in rows if row.kind == WINNER], key=lambda row: -row.ours)
differences = rank([row for row in rows if row.kind != WINNER], settings["usual_miss"])
skipped = "" if problem else explain_left_out(summary)

if problem:
    say(problem)
else:
    st.subheader("Most confident winners")
    if winners:
        show(winners)
    else:
        say(f"No winner qualifies right now. {skipped}")

    st.subheader("Biggest differences from the market")
    if differences:
        show(differences)
    notes = []
    if lines is None:
        notes.append("Player props can’t be shown right now, because their lines couldn’t be loaded.")
    elif scope == TODAY:
        had = set(lines[lines["matched"]]["game_id"])
        notes.append(explain_lines(todays, had, now))
        waiting = [pick for pick in todays if pick.status == "upcoming" and pick.game_id in had]
        newer = lines[lines["game_id"].isin([pick.game_id for pick in waiting])]["saved_at_utc"]
        if len(newer) and newer.max() > summary["logged_at_utc"]:
            notes.append("Newer prop lines have been saved, and join with the next list.")
    elif not any(row.is_prop for row in differences):
        notes.append("Most player props join on game day, once their lines are saved.")
    if missing and lines is not None:
        notes.append("Some player props are hidden, because their lines couldn’t be found.")
    notes.append(skipped)
    text = " ".join(note for note in notes if note)
    if not differences:
        say(f"No big differences {'today' if scope == TODAY else 'this week'}. {text}")
    else:
        st.caption(
            f"{text} Ranked by how far we are from the market, compared with how far that kind of "
            "number usually misses. Gaps we call Toss-up or Small are left out. At most 2 for each game "
            "and 1 for each player.".strip()
        )

# --- Finished games ---

if finished:
    results = read_json(RESULTS)
    words = {
        row: describe_result(row, picks[row.game_id], *grade_row(row, scores, results))
        for row in finished
    }
    st.subheader("Finished today" if scope == TODAY else "Finished this week")
    show(finished, words)
    st.caption("“This week” keeps these until next week’s picks are out. "
               "The Track record page keeps every result.")  # fmt: skip
