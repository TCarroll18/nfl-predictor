"""Draw the player projections for the Player props page.

Nothing here is a chance of going over, because that hasn't been tested on real lines.
"""

import re
import unicodedata
from dataclasses import dataclass
from html import escape

import pandas as pd

from src.live_props import ACTIVE, EXPANDED, last_rows
from src.prop_reasons import (
    CATCHES,
    MINUS,
    NEUTRAL,
    PLUS,
    STEPPING_IN,
    STRONG_MINUS,
    STRONG_PLUS,
    decimals,
    label_matchup,
    reasons_for,
)
from src.status import clock
from src.thin_history import is_hidden

MARKET_NAMES = {
    "rushing_yards": "RB rushing yards",
    "receiving_yards": "WR/TE receiving yards",
    "receptions": "WR/TE receptions",
    "passing_yards": "QB passing yards",
    "rb_receptions": "RB receptions",
    "rb_receiving_yards": "RB receiving yards",
    "qb_rushing_yards": "QB rushing yards",
}
# What the opponent allows, in plain words.
ALLOWS = {
    "rushing_yards": "yards per run",
    "receiving_yards": "yards per throw",
    "receptions": "catches per throw",
    "passing_yards": "yards per pass",
    "rb_receptions": "catches per throw",
    "rb_receiving_yards": "yards per throw",
    "qb_rushing_yards": "QB rushing yards",
}
# What a matchup allows more or less of.
KINDS = {
    "rushing_yards": "rushing",
    "receiving_yards": "receiving",
    "receptions": "catches",
    "passing_yards": "passing",
    "rb_receptions": "catches",
    "rb_receiving_yards": "receiving",
    "qb_rushing_yards": "QB rushing",
}
REASON_NAMES = {
    "role": "Recent workload and efficiency",
    "injuries": "Injuries",
    "script": "Expected game script",
    "opponent": "Opponent",
    "wind": "Wind",
}
PLUSES, MINUSES = (STRONG_PLUS, PLUS), (STRONG_MINUS, MINUS)
# What the page calls each label. It rates the opponent, so "plus" alone was read as "over".
MATCHUP_NAMES = {
    STRONG_PLUS: "Much easier matchup",
    PLUS: "Easier matchup",
    NEUTRAL: "Average matchup",
    MINUS: "Tougher matchup",
    STRONG_MINUS: "Much tougher matchup",
}
MOST_SHOWN = 2  # matchups of each kind on a game card
CLEAR_GAP = 0.03  # under 3% from average is "about average"
WINDY = 13  # knots, or 15 mph, as in the tracked signals
MPH_PER_KNOT = 1.151

STYLE = """<style>
.prop, .props-head { border-bottom: 1px solid var(--line); }
.card .prop { margin: 0; border-top: 0; }
.prop:last-child { border-bottom: 0; }
.prop > summary, .props-head { display: grid; align-items: center; gap: 4px;
  grid-template-columns: minmax(0, 1fr) 48px 52px 48px; padding: 9px 0; font-weight: 400; }
.card .prop > summary { list-style: none; padding: 9px 0; font-size: 16px; }
.prop > summary::-webkit-details-marker { display: none; }
.props-head { color: var(--soft); font-size: 14px; }
.prop .number, .props-head span + span { text-align: right; font-variant-numeric: tabular-nums; }
.prop strong.number { font: 800 28px/1 "Barlow Condensed", sans-serif; }
.prop strong.thin { font-size: 12px; font-weight: 600; line-height: 1.2; color: var(--soft); }
.prop .who small, .prop .where { color: var(--soft); font-size: 14px; }
.prop .number .saved { display: block; color: var(--soft); font-size: 12px; }
.prop .where, .prop .who .badge { display: block; width: fit-content; }
.prop .who > strong::before { content: "▸ "; color: light-dark(#0E3B2C, #FFD23F); }
.prop[open] .who > strong::before { content: "▾ "; }
.prop .role { display: inline-block; margin-left: 5px; font-weight: 600; }
.prop .rising, .prop .left { display: block; color: light-dark(#0E3B2C, #FFD23F); font-size: 14px; font-weight: 600; }
.prop .left { color: light-dark(#8a3b00, #ffc38a); }
.prop .inside { padding: 0 0 12px 16px; }
.prop .inside td { text-align: left; }
.prop .inside td:last-child { text-align: right; }
.prop .inside tr:last-child td { font-weight: 700; }
.card .prop .corners { margin: 0; border: 0; text-align: left; }
.card .prop .corners > summary { padding: 0; font-size: inherit; font-weight: 400; }
.badge { display: inline-block; border: 1.5px solid currentColor; border-radius: 99px;
  padding: 0 9px; font-size: 14px; font-weight: 650; }
.badge.plus { color: light-dark(#0b5c3b, #7fdcae); }
.badge.minus { color: light-dark(#8a3b00, #ffc38a); }
.badge.strong { border-width: 2.5px; font-weight: 750; }
.wide .prop p { margin: 0 0 4px; }
@media (min-width: 700px) {
  .prop > summary, .props-head { grid-template-columns: minmax(0, 1fr) 90px 90px 90px; }
  .prop .inside table { max-width: 420px; } }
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
    player_id: str = ""
    opponent: str = ""  # the opponent's nickname
    reasons: dict | None = None  # what drives it, or None if not saved
    label: str = ""  # such as "Strong plus", shown as in MATCHUP_NAMES
    wind_mph: int = 0
    is_rising: bool = False  # a young receiver with a jump in targets. Information only
    left_injured: bool = False  # he left his last game injured, so it isn't in his Role Score
    set_by_hand: bool = False  # someone set him as active, in player_status_overrides.csv
    stepping_in: bool = False  # his team's main back or receiver is out, and he usually does less
    hand: float | None = None  # a number set by hand, from hand_projections.csv. Never graded
    hand_reason: str = ""
    thin: str = ""  # why the model's number isn't shown, or "" if it is
    skip: str = "Not rated yet"  # why there are no stars, or "" if there are
    stars: float = 0.0
    side: str = ""  # "over" or "under", the side the stars are for
    chance: float = 0.0  # only for the order. It is never shown
    rating: dict | None = None  # everything behind the stars
    save_note: str = ""  # such as "Early lines, saved Wed 6:31 PM."

    @property
    def is_hidden(self):
        """Whether to show "Not enough history". A number set by hand still shows."""
        return bool(self.thin) and self.hand is None

    @property
    def shown(self):
        """The number on the page: the one set by hand, or else the model's."""
        return self.projection if self.hand is None else self.hand

    @property
    def gap(self):
        """How far the model is from the line, or None."""
        return None if self.line is None else self.projection - self.line


# --- Lines ------------------------------------------------------------------


def last_saved_lines(lines):
    """Keep each game's last lines saved before kickoff, for players we could match."""
    saved = pd.to_datetime(lines["saved_at_utc"], utc=True)
    lines = lines[(saved < pd.to_datetime(lines["kickoff_utc"], utc=True)) & lines["matched"]]
    newest = lines.groupby("game_id")["saved_at_utc"].transform("max")
    return lines[lines["saved_at_utc"] == newest]


def most_common_lines(lines):
    """Return {(game, player, market): (line, how many books have it, when it was saved)}.

    Only the last lines saved before kickoff count. If two are equally common, take
    the one nearer the middle of all the books.
    """
    result = {}
    for key, group in last_saved_lines(lines).groupby(["game_id", "player_id", "market"]):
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
    more = "more" if label in PLUSES else "less" if market not in CATCHES else "fewer"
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


def list_props(log, season, week, market, teams, lines, details=None, cutoffs=None, hidden=None):
    """Return {game: its props}, using the last projection before kickoff.

    `hidden` is {(game, player): why his number isn't shown}. Those players come last.
    """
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
                make_note(row, nick, label), saved, row["game_id"], row["player_id"], nick, reasons, label,
                0 if pd.isna(row["wind_knots"]) else round(row["wind_knots"] * MPH_PER_KNOT),
                bool(reasons and reasons.get("rising")),
                bool(reasons and reasons.get("left_injured")),
                bool(reasons and reasons.get("set_by_hand")),
                bool(reasons and reasons.get("stepping_in")),
                thin=hidden[row["game_id"], row["player_id"]] if is_hidden(row, hidden or {}) else "",
            )
        )  # fmt: skip
    # So a hidden number can't be guessed from its place in the list.
    return {game: sorted(props, key=lambda prop: prop.is_hidden) for game, props in result.items()}


def filter_props(props, view):
    """Return one list for a filter, the clearest first. `props` is {game: its props}."""
    everyone = [prop for game in props.values() for prop in game if not prop.is_hidden]
    if view == "gap":
        model_only = [p for p in everyone if p.line is not None and p.hand is None]
        return sorted(model_only, key=lambda p: -abs(p.gap))
    wanted = PLUSES if view == "plus" else MINUSES
    chosen = [prop for prop in everyone if prop.label in wanted]
    return sorted(chosen, key=lambda prop: -abs(prop.reasons["opponent_share"]))


def simplify(text):
    """Ignore capitals, accents and punctuation: "TJ" finds "T.J."."""
    plain = unicodedata.normalize("NFKD", text).encode("ascii", "ignore").decode().lower()
    return re.sub(r"[^a-z0-9]", "", plain)


def search_props(by_market, name):
    """Return the matching players' projections. `by_market` is {market: {game: props}}."""
    wanted = simplify(name)
    return [
        prop
        for games in by_market.values()
        for props in games.values()
        for prop in props
        if wanted and wanted in simplify(prop.player)
    ]


# --- Key matchups on the game cards -----------------------------------------


def key_matchups(log, season, week, teams, details, cutoffs, hidden=None):
    """Return {game: {team: (whether any stand out, its key matchups)}}.

    Each market gives one player, the one whose number the opponent moves most, because
    his teammates share the matchup. Receptions are left out: they repeat receiving yards.
    """
    found = {}
    for market in cutoffs:
        if market == "receptions":
            continue
        props = list_props(log, season, week, market, teams, {}, details, cutoffs, hidden)
        for game, players in props.items():
            for prop in players:
                if prop.reasons is None or prop.is_hidden:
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
    unit = "catches" if market in CATCHES else "yards"
    return f"{sign}{abs(value):.{decimals(market)}f} {unit}"


def draw_badge(prop):
    """The matchup label, always with what the opponent adds or takes away."""
    kind = "plus" if prop.label in PLUSES else "minus" if prop.label in MINUSES else ""
    strong = " strong" if is_strong(prop.label) else ""
    change = show_change(prop.reasons["opponent"], prop.market)
    return f'<span class="badge {kind}{strong}">{MATCHUP_NAMES[prop.label]}, {change}</span>'


def compare_with_line(prop):
    """Say what the matchup does next to where that leaves our number against his line."""
    if prop.reasons is None or prop.line is None or prop.label == NEUTRAL or prop.hand is not None:
        return ""
    helps = prop.reasons["opponent"] > 0
    size = show_change(abs(prop.reasons["opponent"]), prop.market).lstrip("+")
    effect = f"The matchup adds {size}" if helps else f"The matchup takes {size} off"
    if round(prop.gap, 1) == 0:
        return f"{effect}, and our number is about the same as his line."
    above = prop.gap > 0
    where = f"{abs(prop.gap):.1f} {'above' if above else 'below'} his line."
    if helps == above:
        return f"{effect}, and our number is {where}"
    return f"{effect}, but our number is still {where}"


def draw_reasons(prop):
    if prop.thin:
        return ""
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
    for key, name in {"corners": "Opponent missing 2+ starting corners", "top_out": "Top receiver out"}.items():
        share = prop.reasons.get(f"{key}_share")
        if share:
            size = f"{'+' if share > 0 else '−'}{abs(share):.1%}"
            rows += (
                f'<tr><td colspan="2"><details class="corners"><summary>{name}: '
                f"{show_change(prop.reasons[key], prop.market)} ({size})</summary>"
                "Based on a small number of past games.</details></td></tr>"
            )
    unit = "catches" if prop.market in CATCHES else "yards"
    whose = "Our projection" if prop.hand is None else "The model’s projection"
    return (
        f"<h4>What drives it</h4><table>{rows}"
        f"<tr><td>{whose}</td><td>{prop.reasons['total']:.{places}f} {unit}</td></tr>"
        "</table>"
    )


def show_number(value, market):
    return f"{value:.1f}" if market in CATCHES else f"{value:.0f}"


def draw_hidden(prop, line, source, where, stars="", why=""):
    """A row without our number, or anything that would give it away."""
    role = '<span class="role">Expanded role</span>'
    left = '<span class="left">Left last game injured</span>' if prop.left_injured else ""
    where = f'<span class="where">{where}</span>' if where else ""
    return (
        f'<details class="prop"><summary><span class="who"><strong>{escape(prop.player)}</strong> '
        f"<small>{escape(prop.team)} {escape(prop.position)}{role}</small>{stars}{left}{where}</span>"
        '<strong class="number thin">Not enough history</strong>'
        f'<span class="number">{show_number(prop.last8, prop.market)}</span>'
        f'<span class="number">{line}</span></summary>'
        f'<div class="inside">{why}<p>{prop.thin}</p><p class="note">{source}</p></div></details>'
    )


HEAD = (
    '<div class="props-head"><span>Tap a player for the details</span><span>Ours</span>'
    "<span>Last 8</span><span>Line</span></div>"
)


def draw_prop(prop, where="", is_open=False, stars=None):
    """One row, which opens to explain it. `where` names his game, in a list of many.

    `stars` is (a function that draws the stars, one that explains them), or None to leave them out.
    """
    shown, why = (stars[0](prop), stars[1](prop)) if stars else ("", "")
    line = "None" if prop.line is None else f"{prop.line:g}"
    source = "No line has been saved yet."
    if prop.line is not None:
        books = f"{prop.books} book{'' if prop.books == 1 else 's'}"
        when = prop.save_note or f"Saved {prop.line_saved}."
        source = f"Line: {line}, at {books}. {when}"
    saved = "" if prop.line is None else f'<small class="saved">{prop.line_saved.removesuffix(" ET")}</small>'
    if prop.is_hidden:
        return draw_hidden(prop, f"{line}{saved}", source, where, shown, why)
    role = '<span class="role">Expanded role</span>' if prop.is_expanded else ""
    rising = '<span class="rising">Rising young receiver</span>' if prop.is_rising else ""
    if prop.left_injured:
        rising += '<span class="left">Left last game injured</span>'
    if prop.set_by_hand:
        rising += '<span class="left">Active (Set by hand)</span>'
    warning = ""
    if prop.stepping_in:
        rising += '<span class="left">Stepping in for a main starter</span>'
        kind = "rushing" if prop.market == "rushing_yards" else "receiving"
        warning = (
            "<p><strong>Stepping in for a main starter.</strong> Players like this beat our number "
            f"{STEPPING_IN[prop.market]}% of the time for {kind} yards (2018–2022).</p>"
        )
    by_hand = ""
    if prop.hand is not None:
        model = "not enough history" if prop.thin else show_number(prop.projection, prop.market)
        rising += f'<span class="left">Set by hand. Model: {model}</span>'
        says = prop.thin if prop.thin else f"The model says {model}, and that is the number we grade."
        by_hand = f"<p><strong>Set by hand:</strong> {escape(prop.hand_reason)}. {says}</p>"
    where = f'<span class="where">{where}</span>' if where else ""
    badge = draw_badge(prop) if prop.reasons else ""
    compared = compare_with_line(prop)
    compared = f"<p>{compared}</p>" if compared else ""
    return (
        f'<details class="prop"{" open" if is_open else ""}><summary><span class="who"><strong>{escape(prop.player)}</strong> '
        f"<small>{escape(prop.team)} {escape(prop.position)}{role}</small>{shown}{rising}{where}{badge}</span>"
        f'<strong class="number">{show_number(prop.shown, prop.market)}</strong>'
        f'<span class="number">{show_number(prop.last8, prop.market)}</span>'
        f'<span class="number">{line}{saved}</span></summary>'
        f'<div class="inside">{why}{by_hand}{warning}<p>{escape(prop.note)}</p>{compared}<p class="note">{source}</p>'
        f"{draw_reasons(prop)}</div></details>"
    )


def unconfirmed(pick):
    """Name the teams whose QB is in doubt, or return ""."""
    unsure = [side.code for side in [pick.away, pick.home] if side.qb_uncertain]
    return f"? QB unconfirmed: {escape(' and '.join(unsure))}" if unsure else ""


def draw_list(props, picks, name_market=False, stars=None):
    """Players from any game, each with his game's teams, day and any doubt about a QB.

    `name_market` adds which number it is, for a list that mixes them.
    """
    rows = []
    for prop in props:
        pick = picks[prop.game_id]
        where = f"{pick.kickoff:%a}: {escape(pick.away.nick)} at {escape(pick.home.nick)}"
        doubt = unconfirmed(pick)
        where += f' <span class="unsure">{doubt}</span>' if doubt else ""
        if name_market:
            where = f"<strong>{MARKET_NAMES[prop.market]}</strong><br>{where}"
        rows.append(draw_prop(prop, where, stars=stars))
    return HEAD + "".join(rows)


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


def draw_game(pick, props, saved=""):
    """One game's players, under its teams, time and any doubt about a QB.

    `saved` says when the game's lines were saved.
    """
    doubt = unconfirmed(pick)
    warning = f'<p class="unsure">{doubt}</p>' if doubt else ""
    when = f"{pick.kickoff:%A, %B} {pick.kickoff.day}, {clock(pick.kickoff)}"
    return (
        f'<div class="top"><span>{when}</span></div>'
        f'<p class="teams">{escape(pick.away.name)} at {escape(pick.home.name)}</p>{warning}'
        + (f'<p class="note">{escape(saved)}</p>' if saved else "")
        + HEAD
        + "".join(draw_prop(prop) for prop in props)
    )
