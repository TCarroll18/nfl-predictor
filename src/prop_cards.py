"""Draw the player projections for the Player props page.

Nothing here is a chance of going over, because that hasn't been tested on real lines.
"""

from dataclasses import dataclass
from html import escape

import pandas as pd

from src.live_props import ACTIVE, EXPANDED, last_rows
from src.prop_reasons import (
    MINUS,
    NEUTRAL,
    PLUS,
    STRONG_MINUS,
    STRONG_PLUS,
    decimals,
    label_matchup,
    reasons_for,
)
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
# What a matchup allows more or less of.
KINDS = {
    "rushing_yards": "rushing",
    "receiving_yards": "receiving",
    "receptions": "catches",
    "passing_yards": "passing",
}
REASON_NAMES = {
    "role": "Usual role",
    "injuries": "Injuries",
    "script": "Expected game script",
    "opponent": "Opponent",
    "wind": "Wind",
}
PLUSES, MINUSES = (STRONG_PLUS, PLUS), (STRONG_MINUS, MINUS)
MOST_SHOWN = 2  # matchups of each kind on a game card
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
.prop .numbers { display: grid; grid-template-columns: 72px 72px 120px; text-align: right;
  font-variant-numeric: tabular-nums; }
.prop .numbers small { display: block; color: var(--soft); font-size: 14px; }
.prop .numbers strong { font-size: 20px; }
.prop .numbers span { font-size: 18px; }
.prop .note, .prop details, .prop .matchup, .prop .where { grid-column: 1 / -1; }
.prop .where { color: var(--soft); font-size: 15px; }
.prop details { margin-top: 0; border-top: 0; }
.prop summary { padding: 6px 0; font-size: 15px; }
.prop details td { text-align: left; }
.prop details td:last-child { text-align: right; }
.prop details tr:last-child td { font-weight: 700; }
.badge { display: inline-block; border: 1.5px solid currentColor; border-radius: 99px;
  padding: 0 9px; font-size: 15px; font-weight: 650; }
.badge.plus { color: light-dark(#0b5c3b, #7fdcae); }
.badge.minus { color: light-dark(#8a3b00, #ffc38a); }
.badge.strong { border-width: 2.5px; font-weight: 750; }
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
    line_saved: str = ""  # such as "Thu 12:24 PM"
    game_id: str = ""
    opponent: str = ""  # the opponent's nickname
    reasons: dict | None = None  # what drives it, or None if not saved
    label: str = ""  # such as "Strong plus"

    @property
    def gap(self):
        """How far we are from the line, or None."""
        return None if self.line is None else self.projection - self.line


# --- Lines ------------------------------------------------------------------


def most_common_lines(lines):
    """Return {(game, player, market): (line, how many books have it, when it was saved)}.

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
        when = pd.Timestamp(group["saved_at_utc"].iloc[0]).tz_convert("America/New_York")
        result[key] = (float(best), int(counts[best]), f"{when:%a} {clock(when)}")
    return result


# --- Notes ------------------------------------------------------------------


def describe_matchup(label, market, opponent_nick):
    """Say what the label means. `label` already includes how much the defense allows."""
    if label == NEUTRAL:
        return f"The {opponent_nick} are about average against {KINDS[market]}."
    more = "more" if label in PLUSES else "less" if market != "receptions" else "fewer"
    return f"The {opponent_nick} usually allow {more} {KINDS[market]} than average."


def make_note(row, opponent_nick, label=""):
    """Say in plain words what moves this projection."""
    what, gap = ALLOWS[row["market"]], row["opponent_gap"]
    if label:
        parts = [describe_matchup(label, row["market"], opponent_nick)]
    elif abs(gap) < CLEAR_GAP:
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


def list_props(log, season, week, market, teams, lines, details=None, cutoffs=None):
    """Return {game: its props}, using the last projection before kickoff."""
    log = log[(log["season"] == season) & (log["week"] == week)]
    rows = last_rows(log, ["game_id", "player_id", "market"])
    rows = rows[(rows["status"] == ACTIVE) & (rows["market"] == market)]
    rows = rows.sort_values(["kickoff_utc", "game_id", "projection"], ascending=[True, True, False])
    result = {}
    for row in rows.to_dict("records"):
        nothing = (None, 0, "")
        line, books, saved = lines.get((row["game_id"], row["player_id"], market), nothing)
        reasons = reasons_for(details or {}, row)
        label = label_matchup(reasons["opponent_share"], cutoffs[market]) if reasons else ""
        nick = teams[row["opponent"]]["nick"]
        result.setdefault(row["game_id"], []).append(
            Prop(
                row["player"], row["team"], row["position"], market, row["projection"],
                row["last8_average"], line, books, row["group"] == EXPANDED,
                make_note(row, nick, label), saved, row["game_id"], nick, reasons, label,
            )
        )  # fmt: skip
    return result


def filter_props(props, view):
    """Return one list for a filter, the clearest first. `props` is {game: its props}."""
    everyone = [prop for game in props.values() for prop in game]
    if view == "gap":
        return sorted([p for p in everyone if p.line is not None], key=lambda p: -abs(p.gap))
    wanted = PLUSES if view == "plus" else MINUSES
    chosen = [prop for prop in everyone if prop.label in wanted]
    return sorted(chosen, key=lambda prop: -abs(prop.reasons["opponent_share"]))


# --- Key matchups on the game cards -----------------------------------------


def key_matchups(log, season, week, teams, details, cutoffs):
    """Return {game: {team: (whether any stand out, its key matchups)}}.

    Each market gives one player, the one whose number the opponent moves most, because
    his teammates share the matchup. Receptions are left out: they repeat receiving yards.
    """
    found = {}
    for market in cutoffs:
        if market == "receptions":
            continue
        props = list_props(log, season, week, market, teams, {}, details, cutoffs)
        for game, players in props.items():
            for prop in players:
                if prop.reasons is None:
                    continue
                best = found.setdefault(game, {}).setdefault(prop.team, {})
                if market not in best or size(prop) > size(best[market]):
                    best[market] = prop
    return {
        game: {team: pick_key(list(best.values())) for team, best in by_team.items()}
        for game, by_team in found.items()
    }


def size(prop):
    return abs(prop.reasons["opponent"])


def pick_key(props):
    """Up to two helped and two hurt, with Strong ones first. Neutral only if alone."""
    props = [p for p in props if p.label != NEUTRAL] or props
    props = sorted(props, key=lambda p: (not is_strong(p.label), -abs(p.reasons["opponent_share"])))
    helped = [p for p in props if p.reasons["opponent"] > 0][:MOST_SHOWN]
    hurt = [p for p in props if p.reasons["opponent"] < 0][:MOST_SHOWN]
    chosen = [p for p in props if p in helped or p in hurt]
    return any(is_strong(p.label) for p in chosen), chosen


def is_strong(label):
    return label in (STRONG_PLUS, STRONG_MINUS)


# --- Drawing ----------------------------------------------------------------


def show_change(value, market):
    """Such as "+1.2 yards" or "−0.05 catches"."""
    sign = "+" if value > 0 else "−" if value < 0 else ""
    unit = "catches" if market == "receptions" else "yards"
    return f"{sign}{abs(value):.{decimals(market)}f} {unit}"


def draw_badge(prop):
    """The matchup label, always with what the opponent adds or takes away."""
    kind = "plus" if prop.label in PLUSES else "minus" if prop.label in MINUSES else ""
    strong = " strong" if is_strong(prop.label) else ""
    change = show_change(prop.reasons["opponent"], prop.market)
    return f'<span class="badge {kind}{strong}">{prop.label}, {change}</span>'


def draw_reasons(prop):
    if prop.reasons is None:
        return '<p class="note">What drives it wasn’t saved for this projection.</p>'
    places = decimals(prop.market)
    rows = "".join(
        f"<tr><td>{name}</td><td>"
        + (f"{prop.reasons[key]:.{places}f}" if key == "role"
           else show_change(prop.reasons[key], prop.market).rsplit(" ", 1)[0])
        + "</td></tr>"
        for key, name in REASON_NAMES.items()
    )  # fmt: skip
    unit = "catches" if prop.market == "receptions" else "yards"
    return (
        f"<details><summary>What drives it</summary><table>{rows}"
        f"<tr><td>Our projection</td><td>{prop.reasons['total']:.{places}f} {unit}</td></tr>"
        "</table></details>"
    )


def show_number(value, market):
    return f"{value:.1f}" if market == "receptions" else f"{value:.0f}"


def draw_prop(prop, where=""):
    """One player. `where` names his game, in a list that isn't grouped by game."""
    tag = '<span class="tag">Expanded role</span>' if prop.is_expanded else ""
    line = "None" if prop.line is None else f"{prop.line:g}"
    books = f'<small>{prop.books} book{"" if prop.books == 1 else "s"}</small>' if prop.books else ""
    saved = f"<small>Saved<br>{prop.line_saved}</small>" if prop.line_saved else ""
    where = f'<p class="where">{where}</p>' if where else ""
    matchup = f'<p class="matchup">{draw_badge(prop)}</p>' if prop.reasons else ""
    return (
        f'<div class="prop">{where}<p class="who"><strong>{escape(prop.player)}</strong> '
        f"<span>{escape(prop.team)} {escape(prop.position)}</span> {tag}</p>"
        f'<div class="numbers"><div><small>Ours</small>'
        f"<strong>{show_number(prop.projection, prop.market)}</strong></div>"
        f"<div><small>Last 8</small><span>{show_number(prop.last8, prop.market)}</span></div>"
        f"<div><small>Line</small><span>{line}</span>{books}{saved}</div></div>"
        f'{matchup}<p class="note">{escape(prop.note)}</p>{draw_reasons(prop)}</div>'
    )


def unconfirmed(pick):
    """Name the teams whose QB is in doubt, or return ""."""
    unsure = [side.code for side in [pick.away, pick.home] if side.qb_uncertain]
    return f"? QB unconfirmed: {escape(' and '.join(unsure))}" if unsure else ""


def draw_list(props, picks):
    """Players from any game, each with his game's teams, day and any doubt about a QB."""
    rows = []
    for prop in props:
        pick = picks[prop.game_id]
        where = f"{pick.kickoff:%a}: {escape(pick.away.nick)} at {escape(pick.home.nick)}"
        doubt = unconfirmed(pick)
        where += f' <span class="unsure">{doubt}</span>' if doubt else ""
        rows.append(draw_prop(prop, where))
    return "".join(rows)


def draw_key_matchups(pick, matchups):
    """The key matchups for a game card, or nothing if none were saved."""
    if not matchups:
        return ""
    parts = []
    for side in [pick.away, pick.home]:
        if side.code not in matchups:
            continue
        stands_out, props = matchups[side.code]
        first = "" if stands_out else '<p class="note">No standout matchups</p>'
        rows = "".join(
            f"<li>{draw_badge(prop)} {escape(prop.player)}, {KINDS[prop.market]}</li>"
            for prop in props
        )
        parts.append(f"<p><strong>{escape(side.nick)}</strong></p>{first}<ul>{rows}</ul>")
    return (
        f"{STYLE}<h4>Key matchups</h4>{''.join(parts)}"
        '<p class="note">How much the opponent moves each player’s projection. '
        "For context only. These don’t change the pick.</p>"
    )


def draw_game(pick, props):
    """One game's players, under its teams, time and any doubt about a QB."""
    doubt = unconfirmed(pick)
    warning = f'<p class="unsure">{doubt}</p>' if doubt else ""
    when = f"{pick.kickoff:%A, %B} {pick.kickoff.day}, {clock(pick.kickoff)}"
    return (
        f'<div class="top"><span>{when}</span></div>'
        f'<p class="teams">{escape(pick.away.name)} at {escape(pick.home.name)}</p>{warning}'
        + "".join(draw_prop(prop) for prop in props)
    )
