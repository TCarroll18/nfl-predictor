"""How the picks have done: live ones first, then the backtest on past seasons."""

import pandas as pd
import streamlit as st

from src.corners import UNBOOSTED_LOG
from src.lines import TOO_FEW, find_share, list_live_games, summarize
from src.live_props import PROPS_LOG, replaced_on
from src.live_totals import compare_with_previous, started_on
from src.prop_cards import MARKET_NAMES, last_saved_lines
from src.prop_lines import describe_save, last_saves
from src.prop_new import MEASURED
from src.prop_new_live import NEW_FIRST_DAY, NEW_RESULTS
from src.prop_reasons import CUTOFFS, DETAILS
from src.prop_record import RESULTS, compare_adjustments, games_to_grade, grade_new_props, grade_props, summarize_all_props, summarize_props
from src.prop_record_cards import draw_adjustment, draw_expanded, draw_games, draw_props_box, draw_summary
from src.quick_cards import draw_graded, draw_record
from src.quick_picks import QUICK_LOG, grade_lists
from src.quick_picks import summarize as summarize_quick
from src.record import (
    count_by_label,
    count_live,
    count_live_labels,
    count_past,
    finished_live_picks,
)
from src.record_cards import (
    draw_against_market,
    draw_difference,
    draw_finished,
    draw_past_winners,
    draw_summaries,
    draw_total_comparison,
    draw_winner,
)
from src.signals import BREAK_EVEN
from src.star_record import draw_star_record, grade_ratings, summarize_stars
from src.style import draw_panel
from src.thin_history import THIN, split_hidden
from src.top_receiver import UNADJUSTED_LOG
from views.common import (
    FOLDER,
    load_finished_or_warn,
    load_hidden,
    load_injury_log,
    load_log,
    load_new_props,
    load_prop_lines,
    load_score_log,
    load_star_log,
    load_total_log,
    read_csv,
    read_json,
    show_last_updated,
)
from views.layout import show_header


def grade_player_props():
    """Return the graded projections, or None if there are none, and whether lines loaded."""
    results = read_json(RESULTS)
    if not results:
        return None, False
    lines = load_prop_lines()
    shown = split_hidden(read_csv(PROPS_LOG), load_hidden())[0]
    rows = grade_props(shown, results, lines, read_json(DETAILS), read_json(CUTOFFS))
    newer = grade_newer_props(lines)
    if newer is not None and not newer.empty:
        rows = pd.concat([rows, newer], ignore_index=True)
    return (None if rows.empty else rows), lines is not None


def grade_newer_props(lines):
    """The same for the stage 19 stats. A problem here never hides the first four."""
    try:
        log, details, cutoffs = load_new_props()
        results = read_json(NEW_RESULTS)
        return grade_new_props(log, results, lines, details, cutoffs) if results else None
    except Exception:
        return None


def find_joined():
    """The day of the newer stats' first game, or None if they aren't logged yet."""
    log = load_new_props()[0]
    log = None if log is None else games_to_grade(log, NEW_FIRST_DAY)
    if log is None or log.empty:
        return None
    return pd.to_datetime(log["kickoff_utc"], utc=True).min().tz_convert("America/New_York")


def make_props_box():
    """The player props box at the top. A problem here never hides the other three."""
    try:
        rows, has_lines = grade_player_props()
        if rows is None:
            return draw_props_box(None, "None yet")
        if not has_lines:
            return draw_props_box(None, "Sportsbook lines aren’t available right now")
        return draw_props_box(summarize_all_props(rows), joined=find_joined())
    except Exception:
        return draw_props_box(None, "Player results aren’t available right now")


def show_player_props():
    """Show the player projections of finished games, one stat at a time."""
    rows, has_lines = grade_player_props()
    if rows is None:
        st.html(
            draw_panel(
                '<p class="big">No player results yet</p><p>Games from December 24, 2026 on '
                "are graded once their stats and snap counts are out, usually the next day.</p>"
            )
        )
        return
    market = st.segmented_control(
        "Player stat", [*read_json("outputs/stage10_models.json")["with_lines"], *(MEASURED if find_joined() else [])],
        default="rushing_yards", format_func=MARKET_NAMES.get, required=True, wrap=True,
    )  # fmt: skip
    if not has_lines:
        st.info(
            "Sportsbook lines aren’t available right now, so only projections and results are shown."
        )
        st.html(draw_games(rows, market, teams, has_lines=False))
        return
    now = pd.Timestamp.now(tz="UTC")
    times = last_saves(last_saved_lines(load_prop_lines()))
    kickoffs = pd.to_datetime(rows.groupby("game_id")["kickoff_utc"].last(), utc=True)
    saved = {game: describe_save(kickoff, times.get(game), now) for game, kickoff in kickoffs.items()}
    summary = summarize_props(rows, market)
    for part in [draw_summary(summary, market), draw_expanded(summary, market),
                 draw_games(rows, market, teams, saved=saved)]:  # fmt: skip
        st.html(part)


def show_quick_picks():
    """Grade the last Today list saved before each game."""
    quick = read_csv(QUICK_LOG)
    lines = load_prop_lines()
    table = grade_lists(quick, scores, read_json(RESULTS), lines, BREAK_EVEN)
    if table.empty:
        st.html(
            draw_panel(
                '<p class="big">No quick picks graded yet</p><p>The last Today list saved before '
                "each game is graded once the game ends. Player props wait for their stats, "
                "usually the next day.</p>"
            )
        )
        return
    if lines is None:
        st.info("Sportsbook lines aren’t available right now, so player props are left out here.")
    st.html(draw_record(summarize_quick(table)))
    picks = finished_live_picks(log, teams, scores, pd.Timestamp.now(tz="UTC"))
    st.html(draw_graded(table, {pick.game_id: pick for pick in picks}))


log = load_log()
teams = read_json("outputs/teams.json")
results = {}
for season in sorted(log["season"].unique()):
    results |= load_finished_or_warn(int(season))
scores = {game: tuple(result["score"]) for game, result in results.items()}
final_lines = {game: (result["spread"], result["total"]) for game, result in results.items()}

show_header("Track record")
show_last_updated()

# --- Live picks ---

st.subheader("Live picks, logged before kickoff")
finished = finished_live_picks(log, teams, scores, pd.Timestamp.now(tz="UTC"))
if not finished:
    first = pd.to_datetime(log["kickoff_utc"], utc=True).min().tz_convert("America/New_York")
    st.html(
        draw_panel(
            '<p class="big">No results yet</p>',
            f"<p>{log['game_id'].nunique()} picks are logged. The first game is on "
            f"{first:%A, %B} {first.day}, and results will show here once it ends.</p>",
        )
    )
else:
    total_log = load_total_log()
    games = list_live_games(log, load_score_log(), scores, final_lines, total_log)
    spread, total = [summarize(games[games["what"] == what]) for what in ["spread", "total"]]
    live = count_live(finished)
    wrong = live["games"] - live["right"]
    st.html(draw_summaries(live["right"], wrong, spread, total, make_props_box()))
    st.subheader("Live: winner")
    st.html(draw_winner(live, count_live_labels(finished)))
    st.subheader("Live: spread")
    st.html(draw_against_market(spread))
    st.subheader("Live: total")
    since = started_on(total_log)
    if since is not None:
        st.caption(
            f"Since {since:%B} {since.day}, {since.year}, our total accounts for forecast wind, "
            "forecast rain and quarterback changes. Earlier games count with the total we showed then."
        )
    injury_log = load_injury_log()
    injuries_since = started_on(injury_log)
    if injuries_since is not None:
        st.caption(
            f"Since {injuries_since:%B} {injuries_since.day}, {injuries_since.year}, it also counts "
            "missing players."
        )
    st.html(draw_against_market(total))
    if injuries_since is not None:
        st.html(draw_total_comparison(compare_with_previous(injury_log, scores)))
    st.subheader("Every finished game")
    st.html(draw_finished(finished, games))

# --- Live player props ---

NEWER = {
    "outputs/stage14_models.json": (
        "receiving yards and catches use a newer version that looks at recent trends and how long "
        "and steady a player’s record is"
    ),
    "outputs/stage16_models.json": (
        "receiving yards also count whether a player is in his first two seasons"
    ),
    "outputs/stage17_models.json": (
        "receiving yards and catches also use a Role Score: the targets we expect from his recent "
        "snaps, targets and yards"
    ),
    "outputs/stage23_models.json": (
        "RB rushing yards also use a Role Score: the carries we expect from his recent snaps, "
        "carries and yards"
    ),
}


def note_new_versions():
    """Say when each newer version took over, once it has been logged."""
    log, notes = read_csv(PROPS_LOG), []
    for name, what in NEWER.items():
        since = replaced_on(log, read_json(name).get("version"))
        if since is not None:
            notes.append(f"Since {since:%B} {since.day}, {since.year}, {what}.")
    if notes:
        gains = "The gain in testing was small." if len(notes) == 1 else "The gains in testing were small."
        ending = "Earlier games count with the projection we showed then."
        st.caption(" ".join([*notes, gains, ending]))
    joined = find_joined()
    if joined is not None:
        st.caption(
            f"RB receptions, RB receiving yards and QB rushing yards joined on {joined:%B} {joined.day}, "
            f"{joined.year}. In testing they ran slightly high: players beat them about 46% of the time. "
            "The start date, December 26, was set before that night’s 8:00 PM kickoff. Bengals at Colts, "
            "earlier that day, doesn’t count, because its projections were never logged."
        )


def note_thin_history():
    """Say when "Not enough history" started, and what it leaves out."""
    settings = read_json(THIN)
    if settings.get("in_use"):
        first = pd.Timestamp(settings["first_day"])
        st.caption(
            f"From games on {first:%B} {first.day}, {first.year} on, expanded role receivers and tight ends with "
            "fewer than 8 targets in their last 8 games show “Not enough history”, and those numbers don’t "
            "count here. Earlier results stay as they are. The cutoff was picked after a first test was thrown "
            "out, so it’s a display choice, not a proven line."
        )


st.subheader("Live: player props")
try:
    note_new_versions()
    note_thin_history()
    show_player_props()
    logs = {"corners": read_csv(UNBOOSTED_LOG), "top_out": read_csv(UNADJUSTED_LOG)}
    compared = compare_adjustments(split_hidden(read_csv(PROPS_LOG), load_hidden())[0], *logs.values(), read_json(RESULTS))
    for name, (player_games, stats) in compared.items():
        if logs[name] is not None:  # it has applied at least once
            st.html(draw_adjustment(name, player_games, stats))
except Exception:  # whatever went wrong, the other results still show
    st.info("Player results aren’t available right now.")

# --- Live star ratings ---


def show_stars():
    """Grade the last rating saved before each game."""
    ratings = load_star_log()
    if ratings is None:
        st.info("Star ratings aren’t available right now.")
        return
    rows = grade_ratings(ratings, read_json(RESULTS), read_json(NEW_RESULTS))
    if rows[rows["skip"] == ""].empty:
        st.html(
            draw_panel(
                '<p class="big">No star results yet</p><p>The last rating saved before each game is graded once '
                "the players’ stats are out, usually the next day.</p>"
            )
        )
        return
    st.html(draw_star_record(summarize_stars(rows)))


st.subheader("Live: star ratings")
st.caption(
    "Stars rank how strong our case is for one side of a prop line. Their rules were set before any result, and never "
    "change because of one. The record starts with the game on December 31, 2026. QB rushing yards aren’t rated."
)
try:
    show_stars()
except Exception:  # whatever went wrong, the other results still show
    st.info("Star results aren’t available right now.")

# --- Live quick picks ---

st.subheader("Live: quick picks")
try:
    show_quick_picks()
except Exception:  # whatever went wrong, the other results still show
    st.info("Quick pick results aren’t available right now.")

# --- Backtest on past seasons ---

past = pd.read_csv(FOLDER / "outputs" / "stage5_test_predictions.csv")
total, seasons = count_past(past)
backtest = read_json("outputs/line_backtest.json")  # empty until the backtest has run

st.subheader("Backtest: 2023 to 2026")
if backtest:
    st.html(
        draw_summaries(
            total["right"], total["games"] - total["right"], backtest["spread"], backtest["total"]
        )
    )
st.html(
    draw_panel(
        "<p><strong>These weren’t live picks.</strong> The models learned from 2016 to 2022, "
        "then were tested on later games, through December 21, 2026. Spreads and totals are "
        "a backtest against the lines in the data.</p>"
        "<p>Live results are the fairer test. The backtest used the quarterbacks who really "
        "started, and the data doesn’t say when its lines were recorded. It has one line per "
        "game, so line movement can’t be shown.</p>"
    )
)

st.subheader("Backtest: winner")
better = "more" if total["model"] > total["market"] else "less"
st.html(
    draw_panel(
        f"<p>The model picked {total['right']:,} of {total['games']:,} winners. That is "
        f"better than always picking the home team, but slightly {better} often right "
        "than the betting favorite.</p>",
        draw_past_winners(total, seasons),
        '<p class="note">Each percentage has its 95% range below it. Ties and neutral-site '
        "games are left out.</p>",
    )
)

if backtest:
    st.subheader("Backtest: spread")
    st.html(draw_against_market(backtest["spread"], is_live=False))
    st.subheader("Backtest: total")
    st.caption("This tested our earlier total, which didn’t account for weather or QB changes.")
    st.html(draw_against_market(backtest["total"], is_live=False))

st.subheader("Does more confident mean more often right?")
labels = count_by_label(past)
bars = "".join(
    f'<div class="row"><div class="top"><span><strong>{row["label"]}</strong>, '
    f'{row["games"]} games</span><strong>{row["right"]:.0%} right</strong></div>'
    f'<div class="meter" aria-hidden="true"><span style="width:{row["right"]:.1%}"></span></div>'
    f'<p class="note">The model expected {row["expected"]:.0%}. Likely range: '
    f'{row["low"]:.0%} to {row["high"]:.0%}.{" Too early to judge." if row["games"] < TOO_FEW else ""}</p></div>'
    for row in labels
)
shares = {}
for row in labels:
    right = round(row["right"] * row["games"])
    shares[row["label"]] = find_share(right, row["games"] - right)
st.html(
    draw_panel(
        "<p>The same past winner picks, grouped by the label each would get.</p>",
        bars,
        draw_difference(shares["Strong"], shares["Toss-up"]),
    )
)
