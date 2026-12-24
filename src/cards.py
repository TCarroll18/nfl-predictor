"""Draw the picks as HTML cards. Every value comes from src/picks.py."""

from html import escape

from src.status import clock
from src.style import CSS

MOST_MISSING = 8  # players listed per team


def points(count):
    return f"{count} point" if count == 1 else f"{count} points"


def draw_market(pick):
    """The betting favorite, and whether the model agrees."""
    if not pick.has_line:
        return '<p class="market">No betting line when this was logged</p>'
    if pick.favorite is None:
        return '<p class="market">Betting favorite: none, it’s even</p>'
    favorite = f"{escape(pick.favorite.nick)}&nbsp;{pick.favorite_chance}%"
    if pick.disagrees:
        return (
            f'<p class="market no">⚠ Model disagrees. Betting favorite: {favorite}</p>'
        )
    return f'<p class="market">✓ Model agrees. Betting favorite: {favorite}</p>'


def draw_score(pick):
    if pick.forecast is None:
        return ""
    return f'<p class="score">Predicted score: {escape(pick.forecast.score)}</p>'


def draw_lines(pick):
    """Our spread and total beside the market's."""
    if pick.forecast is None:
        return ""
    lines = pick.forecast
    rows = [("Spread", lines.spread, lines.market_spread),
            ("Total", lines.total, lines.market_total)]  # fmt: skip
    body = "".join(
        f'<tr><th scope="row">{name}</th><td>{escape(ours)}</td><td>{escape(market)}</td></tr>'
        for name, ours, market in rows
    )
    labels = [("spread", lines.spread_label), ("total", lines.total_label)]
    labels = ", ".join(f"{name} {escape(label)}" for name, label in labels if label)
    note = f'<p class="note">Gap from the market: {labels}</p>' if labels else ""
    return (
        '<table class="lines"><tr><td></td><th scope="col">Ours</th>'
        f'<th scope="col">Market</th></tr>{body}</table>{note}'
    )


def draw_likely_range(pick):
    if pick.forecast is None:
        return ""
    return (
        "<h4>Likely range</h4><ul>"
        f"<li>Margin: {escape(pick.forecast.margin_range)}</li>"
        f"<li>Total: {escape(pick.forecast.total_range)}</li></ul>"
        '<p class="note">About 8 in 10 games should land in each range.</p>'
        '<p class="note">Spread and total labels show how far we are from the market: '
        "Toss-up is under 2 points, Lean is 2 to 4 and Strong is more than 4. In past games, "
        "Strong ones weren’t right more often.</p>"
    )


def draw_qb(side):
    line = f"<p>{escape(side.code)}: <strong>{escape(side.qb)}</strong></p>"
    if side.qb_uncertain:
        return line + f'<p class="unsure">? QB unconfirmed: {escape(side.qb_note)}</p>'
    if side.qb_note:
        return line + f'<p class="note">Change: {escape(side.qb_note)}</p>'
    return line


def draw_result(pick):
    if pick.status == "started":
        return '<p class="result">Started. Final score not in yet.</p>'
    if pick.status != "final":
        return ""
    away, home = pick.score
    words = {"right": "✓ Pick was right", "wrong": "✗ Pick was wrong",
             "tie": "Tie, so no pick was right"}[pick.result]  # fmt: skip
    return (
        f'<p class="result">Final: {escape(pick.away.nick)} {away}, '
        f"{escape(pick.home.nick)} {home}<br>{words}</p>"
    )


def draw_effect(side):
    """How far the team's missing regulars move our spread."""
    if side.missing_points is None:
        return ""
    size = round(side.missing_points, 1)
    if abs(side.missing_points) < 0.1:
        text = "almost none. "
        if any(player["is_new"] and player["counts"] for player in side.missing):
            text += "This team was already missing players in recent games"
        else:
            text += "They are missing about as much as in recent games"
    elif size > 0:
        text = f"+{size} points. They are healthier than in recent games"
    else:
        text = f"−{-size} points. They are missing more than in recent games"
    return f'<p class="effect">Effect on their spread: {text}.</p>'


def draw_missing(side):
    change = f"<p>{escape(side.change)}</p>" if side.change else ""
    title = f"<h4>{escape(side.nick)}</h4>{change}{draw_effect(side)}"
    if not side.missing:
        return f"{title}<p>Nobody with a big role is listed.</p>"
    players = "".join(
        f"<li>{'<span class=new>New</span> ' if player['is_new'] else ''}"
        f"<strong>{escape(player['name'])}</strong>: {escape(player['note'])}. "
        f"<em>{escape(player['counted'])}.</em></li>"
        for player in side.missing[:MOST_MISSING]
    )
    more = len(side.missing) - MOST_MISSING
    if more > 0:
        players += f"<li>and {more} more</li>"
    return f"{title}<ul>{players}</ul>"


def draw_injuries(pick):
    """The injury report, which opens from its own line on the card."""
    if not pick.reasons:
        return ""  # nothing was saved for this prediction
    new = sum(player["is_new"] for side in [pick.away, pick.home] for player in side.missing)
    waiting = "" if pick.final_injuries else (
        '<p class="note">Logged before both teams’ final injury reports, so more '
        "players could still be ruled out.</p>"
    )
    times = f'<p class="note">{escape(pick.injury_times)}</p>' if pick.injury_times else ""
    return (
        f"<details><summary>Injury report{f' ({new} newly out)' if new else ''}</summary>"
        f"{draw_missing(pick.away)}{draw_missing(pick.home)}"
        '<p class="note" style="margin-top:12px">Lists anyone who usually plays at least a '
        "third of the snaps. “Counted” means our main model treats him as missing. "
        "Quarterbacks are shown above, and count separately. New means first shown as out "
        "in the last 24 hours. The changes in win chance and spread cover everything that "
        f"changed, not only injuries.</p>{waiting}{times}</details>"
    )


def draw_details(pick, matchups=""):
    models = "".join(
        f"<tr><td>{escape(name)}</td><td>{escape(team)} {chance}%</td></tr>"
        for name, team, chance in pick.models
    )
    if pick.reasons:
        why = "".join(
            f"<li>{escape(text)} (adds about {points(size)})</li>"
            for size, text in pick.reasons
        )
        why = f"<ul>{why}</ul>"
        if pick.against:
            size, text = pick.against
            why += (
                f"<h4>Biggest reason against it</h4><ul><li>{escape(text)} "
                f"(takes away about {points(-size)})</li></ul>"
            )
    else:
        why = '<p class="note">Not saved for this prediction.</p>'
    logged = f"{pick.logged_at:%A, %B} {pick.logged_at.day} at {clock(pick.logged_at)}"
    return (
        "<details><summary>Why this pick, and more</summary>"
        f"<h4>Main reasons for the {escape(pick.pick.nick)}</h4>{why}"
        f"{draw_likely_range(pick)}"
        f"{matchups}"
        f"<h4>All three models</h4><table>{models}</table>"
        f'<p class="note" style="margin-top:12px">Logged {logged}</p></details>'
    )


def draw_card(pick, is_next=False, show_day=False, matchups=""):
    """Return the HTML for one game. `matchups` is already HTML."""
    when = clock(pick.kickoff)
    if show_day:
        when = f"{pick.kickoff:%a, %b} {pick.kickoff.day}, {when}"
    tag = '<span class="next">▶ Next game</span>' if is_next else ""
    winner = pick.pick
    bar = "".join(
        f'<span class="{"picked" if side is winner else "other"}" '
        f'style="width:{side.chance}%;background-color:{side.color}"></span>'
        for side in [pick.away, pick.home]
    )
    return (
        f'<article class="card"><div class="top"><span>{when}</span>{tag}</div>'
        f'<p class="teams">{escape(pick.away.name)} at {escape(pick.home.name)}</p>'
        f"{draw_result(pick)}"
        f'<p class="pick"><span>{escape(winner.nick)}</span>'
        f"<span>{winner.chance}%</span></p>"
        f"{draw_score(pick)}"
        f'<span class="label">{pick.confidence}</span>'
        f'<div class="names"><span>{escape(pick.away.code)} {pick.away.chance}%</span>'
        f"<span>{escape(pick.home.code)} {pick.home.chance}%</span></div>"
        f'<div class="bar" role="img" aria-label="{escape(pick.away.nick)} '
        f'{pick.away.chance}%, {escape(pick.home.nick)} {pick.home.chance}%">{bar}</div>'
        f"{draw_market(pick)}"
        f"{draw_lines(pick)}"
        f'<div class="qbs">{draw_qb(pick.away)}{draw_qb(pick.home)}</div>'
        f"{draw_injuries(pick)}{draw_details(pick, matchups)}</article>"
    )


def draw_cards(picks, next_id=None, show_day=False, matchups=None):
    """Draw the games. `matchups` maps a game to its key matchups, as HTML."""
    cards = "".join(
        draw_card(
            pick, pick.game_id == next_id, show_day, (matchups or {}).get(pick.game_id, "")
        )
        for pick in picks
    )
    return f'{CSS}<div class="picks">{cards}</div>'
