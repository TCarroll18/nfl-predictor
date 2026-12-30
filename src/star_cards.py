"""Show, filter and sort the star ratings on the Player props page.

A rating's chance is never shown. It only decides the order of picks with the same stars.
"""

import math
from html import escape

from src.prop_cards import MATCHUP_NAMES, MINUSES, PLUSES, Prop, show_number
from src.prop_reasons import CATCHES, NEUTRAL
from src.stars import MATCHUP_NOT_SCORED, NOT_RATED, OVER, UNDER, is_flipped

SKIP = "Skip"
LEVELS = [5, 4, 3, 2, 1, SKIP]
NOT_YET = "Not rated yet"
MANY, STRONG = 3, 4  # warn about this many picks with this many stars in one game

INPUT_NAMES = {
    "our_margin": "the expected margin",
    "our_total": "the expected total",
    "matchup": "the opponent",
    "wind": "the wind forecast",
    "depth": "how deep his targets are",
    "workload": "his expected workload",
    "varies": "how much his workload varies",
    "missing": "missing teammates",
    "questionable": "his Questionable status",
    "nobody_missing": "no teammates missing",
    "calm": "no wind expected",
    "healthy": "not being Questionable",
}
WHY_SKIP = {
    "Stepping in for a main starter": "He is stepping in for a main starter, and our numbers for players like that run low.",
    "QB unconfirmed": "His team’s quarterback is unconfirmed, and his numbers depend on him.",
    "Not enough history": "He has too few recent targets.",
    "No line": "No line has been saved yet.",
    "No price saved": "No sportsbook had a price for our side.",
    "Old line": "The saved line is more than a day old.",
    NOT_RATED: "Our ranges for QB rushing were too confident in testing, so we don’t rate it.",
    NOT_YET: "The rating comes with the next update.",
}
STAT_NOTES = {
    "passing_yards": "In testing, the strongest passing yards cases ran about 4 points too confident.",
    "rb_receptions": "In testing, the stronger cases for RB receptions may have run too confident.",
    "rb_receiving_yards": "In testing, the stronger cases for RB receiving yards may have run too confident.",
}
STYLE = """<style>
.prop .stars { display: block; width: fit-content; font-size: 15px; font-weight: 650; }
.prop .stars b { letter-spacing: 1px; font-size: 18px; color: #FFD23F; -webkit-text-stroke: 1px light-dark(#14211B, #FFD23F); }
.prop .stars i { letter-spacing: 1px; font-size: 18px; font-style: normal; color: var(--soft); }
.prop .stars.skip { color: var(--soft); font-weight: 500; font-size: 14px; }
.prop .inside .why td { font-weight: 400; }
.prop .inside .why tr:last-child td { font-weight: 700; }
</style>"""


def level(prop):
    """The whole star, or Skip. A half star goes with the whole star below."""
    return SKIP if prop.skip else math.floor(prop.stars)


def write_stars(stars):
    """Such as ★★★★½."""
    return "★" * math.floor(stars) + ("½" if stars % 1 else "")


def draw_stars(prop):
    """The stars and side on a player's row, or why there are none."""
    if prop.skip:
        text = prop.skip if prop.skip in (NOT_RATED, NOT_YET) else f"Skip: {prop.skip}"
        return f'<span class="stars skip">{escape(text)}</span>'
    count = f"{prop.stars:g} star{'' if prop.stars == 1 else 's'}"
    empty = "☆" * (5 - math.ceil(prop.stars))
    return (
        f'<span class="stars" role="img" aria-label="{count}, {prop.side}"><b>{write_stars(prop.stars)}</b><i>{empty}</i> '
        f"{prop.side.capitalize()}</span>"
    )


def write_points(points):
    sign = "+" if points > 0 else "−"
    whole, half = divmod(abs(points), 1)
    return f"{sign}{int(whole) if whole else ''}{'½' if half else ''}"


def describe_range(prop):
    unit = "catches" if prop.market in CATCHES else "yards"
    low, high = (show_number(prop.rating[key], prop.market) for key in ["low", "high"])
    return (
        f"<p><strong>Likely range:</strong> {low} to {high} {unit}. About half the time he should land inside it.</p>"
    )


def describe_lean(prop):
    """Which side his range is on, whether that differs from our projection, and why."""
    rating = prop.rating
    if is_flipped(prop.side, rating["projection"], prop.line):
        text = f"Projection is {UNDER if prop.side == OVER else OVER}, but his range leans {prop.side}."
    else:
        text = f"His range leans {prop.side} {prop.line:g}."
    reasons = [INPUT_NAMES[name] for name in rating["reasons"].split("|") if name]
    if reasons:
        text += f" Biggest reason{'s' if len(reasons) > 1 else ''}: {' and '.join(reasons)}."
    return f"<p><strong>Which way he leans:</strong> {text}</p>"


def list_changes(prop):
    """Return [(what, its points)] for everything that added or removed stars."""
    rating, rows = prop.rating, []
    if rating["matchup"]:
        what = "supports" if rating["matchup"] > 0 else "goes against"
        rows.append((f"{MATCHUP_NAMES[prop.label]} {what} the {prop.side}", rating["matchup"]))
    if rating["price_off"]:
        rows.append(("Best saved price for our side is worse than −130", rating["price_off"]))
    if rating["questionable_off"]:
        rows.append(("He is Questionable", rating["questionable_off"]))
    if rating["line_off"]:
        rows.append(("The line moved away from our side", rating["line_off"]))
    return rows


def draw_why(prop):
    """Everything behind the stars, for the open row. The chance is left out on purpose."""
    if prop.skip:
        ranged = describe_range(prop) if prop.skip == NOT_RATED and prop.rating else ""
        title = "Not rated" if prop.skip in (NOT_RATED, NOT_YET) else "Skip"
        return f"<p><strong>{title}.</strong> {WHY_SKIP.get(prop.skip, escape(prop.skip) + '.')}</p>{ranged}"
    rating, changes = prop.rating, list_changes(prop)
    rows = [("Starting stars, from how far the line is into his range", f"{rating['base']:g}")]
    rows += [(what, write_points(points)) for what, points in changes]
    added = rating["base"] + sum(points for _, points in changes)
    if added != prop.stars:
        rows.append(("Kept between 1 and 5", write_points(prop.stars - added)))
    rows.append(("Stars", f"{write_stars(prop.stars)}"))
    table = "".join(f"<tr><td>{escape(what)}</td><td>{points}</td></tr>" for what, points in rows)
    notes = []
    if rating["range_version"] == "B":
        notes.append("The matchup and any Questionable status are already part of his range, so they aren’t scored again.")
    elif prop.market in MATCHUP_NOT_SCORED and prop.label and prop.label != NEUTRAL:
        notes.append("The matchup isn’t scored for this stat.")
    if prop.market in STAT_NOTES:
        notes.append(STAT_NOTES[prop.market])
    if prop.hand is not None:
        notes.append("The stars use the model’s number, not the one set by hand.")
    notes.append(
        "Stars rank how strong the case is, 5 being the strongest. They come from how far our projections missed in "
        "the past, not from beating real lines."
    )
    tags = [tag for tag in rating["tags"].split("|") if tag]
    tagged = f"<p><strong>Tracked, not scored:</strong> {escape(', '.join(tags))}</p>" if tags else ""
    return (
        f'<h4>{write_stars(prop.stars)} {prop.side.capitalize()}</h4>{describe_range(prop)}{describe_lean(prop)}'
        f'<table class="why">{table}</table>{tagged}<p class="note">{" ".join(notes)}</p>'
    )


# --- Filters ----------------------------------------------------------------------------------


def our_side(prop: Prop):
    """The rated side. Without a rating, the side our projection is on, if there is a line."""
    if prop.side:
        return prop.side
    if prop.is_hidden or prop.line is None or prop.projection == prop.line:
        return ""
    return OVER if prop.projection > prop.line else UNDER


def keep_props(props, side=None, matchup=None):
    """Filter by over or under, and by matchup: "plus", "neutral" or "minus"."""
    labels = {"plus": PLUSES, "neutral": (NEUTRAL,), "minus": MINUSES}
    return [
        prop for prop in props
        if (side is None or our_side(prop) == side)
        and (matchup is None or (not prop.is_hidden and prop.label in labels[matchup]))
    ]  # fmt: skip


def count_levels(props):
    levels = [level(prop) for prop in props]
    return {name: levels.count(name) for name in LEVELS}


def sort_props(props):
    """Most stars first, then the stronger chance. Skip comes last, in the order given."""
    return sorted(props, key=lambda prop: (bool(prop.skip), -prop.stars, -prop.chance))


def find_crowded(props):
    """Return {game: how many strong picks it has}, for games with several."""
    counts = {}
    for prop in props:
        if not prop.skip and prop.stars >= STRONG:
            counts[prop.game_id] = counts.get(prop.game_id, 0) + 1
    return {game: count for game, count in counts.items() if count >= MANY}


def name_level(name):
    return SKIP if name == SKIP else f"{name}★"


def describe_empty(chosen, counts):
    """Return (what to say when a filter finds nobody, the next level down that has someone)."""
    stars = [name for name in LEVELS if name in chosen and name != SKIP]
    if not stars:
        return "No skipped props right now.", None
    names = [f"{name}-star" for name in stars]
    text = f"No {' or '.join(names)} props right now."
    lower = next((name for name in LEVELS if name != SKIP and name < stars[-1] and counts[name]), None)
    return text, lower
