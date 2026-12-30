"""Draw the quick picks and their results. Every number comes from src/quick_picks.py."""

from html import escape

import pandas as pd

from src.prop_cards import show_number
from src.prop_lines import EASTERN, NOON, at
from src.prop_record import DID_NOT_PLAY
from src.prop_record_cards import describe_sides
from src.quick_picks import SPREAD, TOTAL, WINNER, describe_row
from src.record_cards import PICK_RESULTS, RESULTS, join_lines, write_record
from src.status import clock
from src.style import draw_panel, draw_table

STYLE = """<style>
.quick, .quick-head { border-bottom: 1px solid var(--line); }
.card .quick { margin: 0; border-top: 0; }
.quick:last-child { border-bottom: 0; }
.quick > summary, .quick-head { display: grid; align-items: baseline; gap: 0 8px;
  grid-template-columns: minmax(0, 1fr) 52px 58px; }
.card .quick > summary { list-style: none; padding: 9px 0; font-weight: 400; }
.quick > summary::-webkit-details-marker { display: none; }
.quick-head { color: var(--soft); font-size: 14px; padding: 4px 0; }
.quick .number, .quick-head span + span { text-align: right; font-variant-numeric: tabular-nums; }
.quick .side { font-weight: 700; font-size: 17px; }
.quick .side::before { content: "▸ "; color: light-dark(#0E3B2C, #FFD23F); }
.quick[open] .side::before { content: "▾ "; }
.quick strong.number { font-size: 17px; }
.quick > summary small { color: var(--soft); font-size: 14px; white-space: nowrap; }
.quick > summary small.saved { display: block; font-size: 12px; white-space: normal; }
.quick > summary > .why { grid-column: 1 / -1; color: var(--soft); font-size: 14px; }
.quick .full { padding: 4px 0 14px; }
.quick .full .card.game { margin-top: 8px; }
.wide .quick .full p { margin: 0; }
.wide .quick .full td { text-align: left; }
.wide .quick .full th { vertical-align: top; }
.wide .quick .full td:last-child, .wide .quick .full .gaps td { text-align: right; }
.wide .quick .full .gaps td:first-child { text-align: left; }
@media (min-width: 800px) {
  .quick > summary, .quick-head { grid-template-columns: minmax(0, 11fr) minmax(0, 9fr) 70px 70px; }
  .quick > summary > *, .quick-head > * { grid-row: 1; }
  .quick > summary > :nth-child(2), .quick-head > :nth-child(2) { grid-column: 3; }
  .quick > summary > :nth-child(3), .quick-head > :nth-child(3) { grid-column: 4; }
  .card .quick > summary > .why { grid-column: 2; } }
</style>"""

HONEST = "Bigger gaps haven’t been right more often in our testing."
UNTESTED = "Player props haven’t been tested against real lines yet."


# --- What explains a player's gap ----------------------------------------------------


def gap_reason(row, prop):
    """Name what explains the most of the gap between the line and our projection.

    The gap is how far his recent workload and efficiency are from the line, plus what each
    reason adds, so these parts always add up to it. The largest one on our side is named. This
    depends on the line, so it is worked out when the page opens and never saved in the public log.
    """
    if prop is None or not prop.reasons or prop.projection != row.ours:
        return row.reason  # the reasons belong to another projection, so keep the saved words
    found, is_over = prop.reasons, row.side == "over"
    moves = {name: found[name] for name in ["injuries", "script", "opponent", "wind"]}
    moves["role"] = found["role"] - row.market
    moves |= {name: found.get(name, 0) for name in ["corners", "top_out"]}
    name = max(moves, key=lambda key: moves[key] if is_over else -moves[key])
    unit = "catches" if row.kind == "receptions" else "yards"
    if name == "role":
        where = "above" if is_over else "below"
        size = f"about {show_number(found['role'], row.kind)} {unit}"
        return f"Recent workload and efficiency: {size}, {where} the {row.market:g} line"
    names = {
        "injuries": "Teammates’ injuries" if is_over else "Injuries",
        "script": "Expected game script",
        "opponent": f"{prop.opponent} defense",
        "corners": "Opponent missing starting corners",
        "top_out": "Top receiver out",
        "wind": f"{prop.wind_mph} mph wind" if prop.wind_mph else "Calm weather",
    }
    size = show_number(abs(moves[name]), row.kind)
    return f"{names[name]}: {'+' if is_over else '−'}{size} {'yard' if size == '1' else unit}"


# --- The lists --------------------------------------------------------------------


def draw_rows(rows, picks, inside, results=None, tags=None, today=None, reasons=None):
    """One line for each row, which opens to show what `inside` returns for it.

    `results` maps a row to the words that say how it went, for games that have started.
    `reasons` maps a player's row to what explains its gap. Other rows use their saved reason.
    """
    parts = ['<div class="quick-head"><span>Tap a row for the details</span><span>Ours</span>'
             "<span>Market</span></div>"]  # fmt: skip
    for row in rows:
        pick = picks[row.game_id]
        side, ours, market = describe_row(row, pick)
        when = clock(pick.kickoff).removesuffix(" ET")
        if pick.kickoff.date() != today:
            when = f"{pick.kickoff:%a} {when}"
        game = f"{pick.away.code} at {pick.home.code}, {when}"
        tag = (tags or {}).get(row, "")
        tag = f' <span class="unsure">{escape(tag)}</span>' if tag else ""
        saved = ""
        if row.is_prop and row.line_saved_at:
            moment = pd.Timestamp(row.line_saved_at).tz_convert(EASTERN)
            when = clock(moment).removesuffix(" ET").replace(" ", "&nbsp;")  # keeps "6:11 PM" together
            saved = f'<small class="saved">{moment:%a} {when}</small>'
        why = escape((reasons or {}).get(row, row.reason))
        if results is not None:
            why = f"<strong>{escape(results[row])}</strong>"
        parts.append(
            f'<details class="quick"><summary><span><span class="side">{escape(side)}</span> '
            f"<small>{escape(game)}</small>{tag}</span>"
            f'<strong class="number">{escape(ours)}</strong>'
            f'<span class="number">{escape(market)}{saved}</span>'
            f'<span class="why">{why}</span></summary>'
            f'<div class="full">{inside(row)}</div></details>'
        )
    return "".join(parts)


def describe_result(row, pick, status, result):
    """How a row went, once its game has kicked off."""
    score = ""
    if pick.score:
        score = f"{pick.away.nick} {pick.score[0]}, {pick.home.nick} {pick.score[1]}"
    if status == DID_NOT_PLAY:
        return f"Didn’t play · {score}" if score else "Didn’t play"
    if result:
        names = {"win": PICK_RESULTS["right"], "loss": PICK_RESULTS["wrong"], "tie": PICK_RESULTS["tie"]}
        return f"{(names if row.kind == WINNER else RESULTS)[result]} · {score}"
    if score and row.is_prop:
        return f"Final: {score}. Player stats come out the next day."
    return f"Final: {score}" if score else "In progress"


# --- Why a list is empty or short ----------------------------------------------------


def names(picks):
    """Such as "Packers at Bears and Rams at Seahawks"."""
    games = [f"{pick.away.nick} at {pick.home.nick}" for pick in picks]
    return games[0] if len(games) == 1 else f"{', '.join(games[:-1])} and {games[-1]}"


def explain_lines(picks, with_lines, now):
    """Say which of today's games have no prop lines yet, and when they are saved."""
    waiting = [pick for pick in picks if pick.kickoff > now and pick.game_id not in with_lines]
    later, due = [], []
    for pick in waiting:
        noon = at(pick.kickoff.tz_convert(EASTERN), NOON)
        (due if noon <= now or pick.kickoff < noon else later).append(pick)
    parts = []
    if later:
        parts.append(f"Prop lines for {names(later)} are saved soon after noon ET.")
    if due:
        parts.append(f"No prop lines have been saved yet for {names(due)}.")
    return " ".join(parts)


def explain_left_out(summary):
    """Why games in this list were skipped, in plain words, or ""."""

    def count(name, one, many):
        number = int(summary[name])
        return "" if not number else one if number == 1 else many.format(number)

    parts = [
        count("unconfirmed_qbs", "1 game was left out because a QB is unconfirmed.",
              "{} games were left out because a QB is unconfirmed."),
        count("out_of_date", "1 game was left out because its numbers are over a day old.",
              "{} games were left out because their numbers are over a day old."),
        count("no_forecast", "1 outdoor game has no weather forecast yet, so its total and props are left out.",
              "{} outdoor games have no weather forecast yet, so their totals and props are left out."),
    ]  # fmt: skip
    return " ".join(part for part in parts if part)


# --- The Track record page -----------------------------------------------------------


def draw_record(summary):
    """The winners beside the betting favorite, then the differences by kind."""

    def row(name, sides, break_even=True):
        lines = describe_sides(sides)
        if not break_even:
            lines = [line for line in lines if "reak-even" not in line and "prices" not in line]
        return name, write_record(sides), join_lines(*lines)

    def winner(name, sides):
        label, _, rest = row(name, sides, break_even=False)
        return label, f"{sides['wins']}-{sides['losses']}", rest

    winners = [winner("Our winners", summary["winners"])]
    if summary["favorite"]["results"]:
        if summary["winners_same_games"]["results"] != summary["winners"]["results"]:
            winners.append(winner("Our winners, games with a favorite", summary["winners_same_games"]))
        winners.append(winner("Betting favorite, same games", summary["favorite"]))
    kinds = [("All differences", "all"), ("Spreads", "spread"), ("Totals", "total"),
             ("Player props", "props")]  # fmt: skip
    absent = summary["did_not_play"]
    return draw_panel(
        "<h4>Most confident winners</h4>",
        draw_table(["Who", "Right-wrong", "How often right"], winners, (0, 1, 2)),
        "<h4>Biggest differences from the market</h4>",
        draw_table(["Kind", "Win-loss-push", "How often on our side"],
                   [row(name, summary[key]) for name, key in kinds], (0, 1, 2)),
        f'<p class="note">Left out: {absent} who didn’t play.</p>' if absent else "",
        '<p class="note">Only the Today list counts: the last one saved before each game, against '
        "the line on that list. Ranges treat rows from the same game as linked. These games are "
        f"also in the results above, so this isn’t extra evidence. {HONEST}</p>",
    )  # fmt: skip


def draw_graded(table, picks):
    """Every graded row, newest day first, which opens to list them."""
    if table.empty:
        return ""
    days = table["kickoff"].dt.tz_convert(EASTERN).dt.date
    parts = []
    for day in sorted(days.unique(), reverse=True):
        rows = []
        for row in table[days == day].sort_values(["kickoff", "game_id", "player"]).itertuples():
            pick = picks[row.game_id]
            entry = _Line(row)
            side, ours, market = describe_row(entry, pick)
            result = describe_result(entry, pick, row.status, row.result).split(" · ")[0]
            rows.append((join_lines(side, f"{pick.away.code} at {pick.home.code}"), ours, market, result))
        date = pd.Timestamp(day)
        parts.append(
            f"<details><summary>{date:%b} {date.day}: {len(rows)} row{'' if len(rows) == 1 else 's'}"
            "</summary>" + draw_table(["Our side", "Ours", "Market", "Result"], rows, (0, 3)) + "</details>"
        )
    return draw_panel("<h4>Every graded quick pick</h4>", *parts)


class _Line:
    """A graded row with the names `describe_row` uses."""

    def __init__(self, row):
        self.kind, self.side, self.ours, self.market, self.player = (
            row.kind, row.side, row.ours, row.line, row.player,
        )  # fmt: skip
        self.is_prop = row.kind not in (WINNER, SPREAD, TOTAL)
