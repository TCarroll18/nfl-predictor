"""Draw the player projections for the Player props page.

Nothing here is a chance of going over, because that hasn't been tested on real lines.
"""

from dataclasses import dataclass
from html import escape

import pandas as pd

from src.live_props import ACTIVE, EXPANDED, last_rows
from src.status import clock

MARKET_NAMES = {
    "rushing_yards": "RB rushing yards",
    "receiving_yards": "WR/TE receiving yards",
    "receptions": "WR/TE receptions",
    "passing_yards": "QB passing yards",
}
# What the opponent allows, in plain words.
ALLOWS = {
    "rushing_yards": "yards per run",
    "receiving_yards": "yards per throw",
    "receptions": "catches per throw",
    "passing_yards": "yards per pass",
}
CLEAR_GAP = 0.03  # under 3% from average is "about average"
WINDY = 13  # knots, or 15 mph, as in the tracked signals
MPH_PER_KNOT = 1.151

STYLE = """<style>
.prop { display: grid; grid-template-columns: minmax(0, 1fr) auto; gap: 4px 16px;
  align-items: center; padding: 11px 0; border-bottom: 1px solid var(--line); }
.prop:last-child { border-bottom: 0; }
.prop .who span { color: var(--soft); font-size: 15px; }
.prop .tag { display: inline-block; border: 1px solid currentColor; border-radius: 99px;
  padding: 0 9px; margin-left: 4px; white-space: nowrap; }
.prop .numbers { display: grid; grid-template-columns: repeat(3, 72px); text-align: right;
  font-variant-numeric: tabular-nums; }
.prop .numbers small { display: block; color: var(--soft); font-size: 14px; }
.prop .numbers strong { font-size: 20px; }
.prop .numbers span { font-size: 18px; }
.prop .note { grid-column: 1 / -1; }
.wide .prop p { margin: 0; }
@media (max-width: 560px) {
  .prop { grid-template-columns: 1fr; }
  .prop .numbers { grid-template-columns: repeat(3, 1fr); text-align: left; } }
</style>"""


@dataclass
class Prop:
    player: str
    team: str
    position: str
    market: str
    projection: float
    last8: float
    line: float | None
    books: int
    is_expanded: bool
    note: str


# --- Lines ------------------------------------------------------------------


def most_common_lines(lines):
    """Return {(game, player, market): (line, how many books have it)}.

    Only the last lines saved before kickoff count. If two are equally common, take
    the one nearer the middle of all the books.
    """
    saved = pd.to_datetime(lines["saved_at_utc"], utc=True)
    lines = lines[(saved < pd.to_datetime(lines["kickoff_utc"], utc=True)) & lines["matched"]]
    newest = lines.groupby("game_id")["saved_at_utc"].transform("max")
    lines = lines[lines["saved_at_utc"] == newest]
    result = {}
    for key, group in lines.groupby(["game_id", "player_id", "market"]):
        counts = group.groupby("line")["book"].nunique()
        middle = group["line"].median()
        best = min(counts.index, key=lambda line: (-counts[line], abs(line - middle), line))
        result[key] = (float(best), int(counts[best]))
    return result


# --- Notes ------------------------------------------------------------------


def make_note(row, opponent_nick):
    """Say in plain words what moves this projection."""
    what, gap = ALLOWS[row["market"]], row["opponent_gap"]
    if abs(gap) < CLEAR_GAP:
        parts = [f"The {opponent_nick} are about average for {what} allowed."]
    else:
        more = "more" if gap > 0 else "fewer"
        parts = [f"The {opponent_nick} usually allow {more} {what} than average."]
    if row["teammates_out"]:
        parts.append("Missing teammates leave him extra work.")
    if row["questionable"]:
        parts.append("He is Questionable.")
    if row["wind_knots"] >= WINDY and row["market"] != "rushing_yards":
        parts.append(f"Wind of about {row['wind_knots'] * MPH_PER_KNOT:.0f} mph is forecast.")
    return " ".join(parts)


def list_props(log, season, week, market, teams, lines):
    """Return {game: its props}, using the last projection before kickoff."""
    log = log[(log["season"] == season) & (log["week"] == week)]
    rows = last_rows(log, ["game_id", "player_id", "market"])
    rows = rows[(rows["status"] == ACTIVE) & (rows["market"] == market)]
    rows = rows.sort_values(["kickoff_utc", "game_id", "projection"], ascending=[True, True, False])
    result = {}
    for row in rows.to_dict("records"):
        line, books = lines.get((row["game_id"], row["player_id"], market), (None, 0))
        result.setdefault(row["game_id"], []).append(
            Prop(
                row["player"], row["team"], row["position"], market, row["projection"],
                row["last8_average"], line, books, row["group"] == EXPANDED,
                make_note(row, teams[row["opponent"]]["nick"]),
            )
        )  # fmt: skip
    return result


# --- Drawing ----------------------------------------------------------------


def show_number(value, market):
    return f"{value:.1f}" if market == "receptions" else f"{value:.0f}"


def draw_prop(prop):
    tag = '<span class="tag">Expanded role</span>' if prop.is_expanded else ""
    line = "None" if prop.line is None else f"{prop.line:g}"
    books = f'<small>{prop.books} book{"" if prop.books == 1 else "s"}</small>' if prop.books else ""
    return (
        f'<div class="prop"><p class="who"><strong>{escape(prop.player)}</strong> '
        f"<span>{escape(prop.team)} {escape(prop.position)}</span> {tag}</p>"
        f'<div class="numbers"><div><small>Ours</small>'
        f"<strong>{show_number(prop.projection, prop.market)}</strong></div>"
        f"<div><small>Last 8</small><span>{show_number(prop.last8, prop.market)}</span></div>"
        f"<div><small>Line</small><span>{line}</span>{books}</div></div>"
        f'<p class="note">{escape(prop.note)}</p></div>'
    )


def draw_game(pick, props):
    """One game's players, under its teams, time and any doubt about a QB."""
    unsure = [side.code for side in [pick.away, pick.home] if side.qb_uncertain]
    warning = (
        f'<p class="unsure">? QB unconfirmed: {escape(" and ".join(unsure))}</p>' if unsure else ""
    )
    when = f"{pick.kickoff:%A, %B} {pick.kickoff.day}, {clock(pick.kickoff)}"
    return (
        f'<div class="top"><span>{when}</span></div>'
        f'<p class="teams">{escape(pick.away.name)} at {escape(pick.home.name)}</p>{warning}'
        + "".join(draw_prop(prop) for prop in props)
    )
