"""Draw the picks as HTML cards. Every value comes from src/picks.py."""

from html import escape

from src.breakdown import (
    SIGNAL_NAMES,
    Extra,
    beats_break_even,
    describe_signal,
    find_gaps,
    find_record,
    strongest_lean,
)
from src.lines import name_side
from src.live_totals import NOT_OUT, SNOW
from src.picks import stand_out
from src.signals import BREAK_EVEN, UNDER
from src.status import clock
from src.style import CSS

MOST_MISSING = 8  # players listed per team
MOST_NAMES = 2  # newly out players named per team on the closed card
# Our picks against the betting favorite on 2018-2022, from outputs/stage6_2018_2022_predictions.csv.
# Ties and neutral-site games are left out.
UPSET_RIGHT, UPSET_GAMES = 76, 166
LIGHT, DARK = "#ffffff", "#13241C"  # the card's background in each mode


def percentage_points(count):
    """Never just "points", which could be read as points in the game."""
    return f"{count} percentage point{'' if count == 1 else 's'}"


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
            '<p class="market">When we’ve picked against the favorite, we’ve been right '
            f"{UPSET_RIGHT / UPSET_GAMES:.0%} of the time ({UPSET_RIGHT} of {UPSET_GAMES} games, 2018–2022).</p>"
        )
    return f'<p class="market">✓ Model agrees. Betting favorite: {favorite}</p>'


def draw_score(pick):
    if pick.forecast is None:
        return ""
    sides = [f'<span class="pair">{escape(side)}</span>' for side in pick.forecast.score.split(", ")]
    return f'<p class="score">Predicted: {", ".join(sides)}</p>'


def say_confidence(label):
    """The label rates only who wins, so the card says so. A toss-up already does."""
    return label if label == "Toss-up" else f"{label} to win"


def say_gap(ours, market):
    """How far our number is from the market's. It isn't a rating: bigger gaps weren't right more often."""
    size = abs(ours - market)
    return f"{size:.1f} points from the market" if size >= 0.05 else "under 0.1 points from the market"


def draw_sides(pick):
    """The side of each market line our number is on: the side the Track record page grades."""
    lines = pick.forecast
    numbers = [("spread", lines.margin, lines.market_margin)]
    if lines.total_used == "model":  # a total borrowed from the market has no side
        numbers.append(("total", lines.exact_total, lines.exact_market_total))
    sides = []
    for what, ours, market in numbers:
        if market is None:
            continue
        side = name_side(what, ours, market, pick.home.nick, pick.away.nick)
        if side:
            sides.append(f"<span><strong>{escape(side)}</strong> <small>({say_gap(ours, market)})</small></span>")
        else:
            sides.append(f"<span>none on the {what}</span>")
    return f'<p class="ours sides"><span>Our side:</span>{"".join(sides)}</p>' if sides else ""


def draw_lines(pick):
    """Our spread and total, with the market's after each, then our side of each line."""
    if pick.forecast is None:
        return ""
    lines = pick.forecast
    parts = []
    for name, ours, market in [("Spread", lines.spread, lines.market_spread),
                               ("Total", lines.total, lines.market_total)]:  # fmt: skip
        # Don't repeat the team if both favor the same one.
        market = market.removeprefix(f"{pick.pick.nick} ") if name == "Spread" else market
        beside = "no market line yet" if market == "None yet" else f"market {market}"
        parts.append(
            f"<span>{name}: <strong>{escape(ours)}</strong> ({escape(beside)})</span>"
        )
    moves = f'<p class="moves">{escape(lines.total_moves)}</p>' if lines.total_moves else ""
    return f'<p class="ours">{"".join(parts)}</p>{draw_sides(pick)}{moves}'


def newly_out(side):
    """Players first shown as out in the last 24 hours, as in the injury report."""
    return [player for player in side.missing if player["is_new"]]


def draw_tags(pick, extra):
    """Small labels, only for what applies to this game."""
    sides = [pick.away, pick.home]
    tags = [
        f'<span class="unsure">? QB unconfirmed: {escape(side.code)}</span>'
        for side in sides
        if side.qb_uncertain
    ]
    if extra.windy_mph:
        tags.append(f"<span>Wind {extra.windy_mph} mph</span>")
    for side in sides:
        names = [player["name"].split(" ", 1)[-1] for player in newly_out(side)]
        if names:
            more = f" +{len(names) - MOST_NAMES}" if len(names) > MOST_NAMES else ""
            text = f"Newly out, {side.code}: {', '.join(names[:MOST_NAMES])}{more}"
            tags.append(f"<span>{escape(text)}</span>")
    return f'<div class="tags">{"".join(tags)}</div>' if tags else ""


# --- The game breakdown -----------------------------------------------------


def section(title, *parts):
    return f'<section><h4>{title}</h4>{"".join(parts)}</section>'


def describe_record(record):
    """Such as "49.8% of 219 games (95% range 43% to 56%)"."""
    if record["too_early"]:
        return f"Too early to judge ({record['games']} games)"
    return (
        f"{record['rate']:.1%} of {record['games']} games "
        f"(95% range {record['low']:.0%} to {record['high']:.0%})"
    )


def draw_lean(gaps, backtest):
    """The widest gap from the market, and whether gaps like it have ever paid off."""
    if not gaps:
        return section("Strongest lean", "<p>There is no market line to compare with.</p>")
    lean = strongest_lean(gaps)
    if lean is None:
        return section(
            "Strongest lean", '<p class="headline">No clear lean</p>',
            '<p class="note">Our numbers are close to the market’s: under 2 points on the '
            "spread and total, and under 5 percentage points of win chance.</p>",
        )  # fmt: skip
    record = find_record(lean, backtest)
    proven = beats_break_even(record)
    if record is None:
        why = "We have no record against the odds for gaps like this."
    elif proven:
        why = f"In our backtest, gaps this size won {describe_record(record)}."
    else:
        why = (
            f"In our backtest, gaps this size won {describe_record(record)}. That isn’t "
            f"clearly better than the {BREAK_EVEN:.1%} needed to break even."
        )
    badge = "Beat break-even in our backtest" if proven else "No proven edge"
    return section(
        "Strongest lean", f'<p class="headline">{lean.what}: {escape(lean.lean)}</p>',
        f'<p><span class="verdict">{badge}</span></p><p class="note">{why}</p>',
    )  # fmt: skip


def draw_gaps(gaps):
    if not gaps:
        return ""
    rows = "".join(
        f'<tr><th scope="row">{gap.what}</th><td>{escape(gap.ours)}</td>'
        f"<td>{escape(gap.market)}</td><td>{gap.size:.1f}"
        f"{f' {gap.label}' if gap.label else ''}</td></tr>"
        for gap in gaps
    )
    return section(
        "Ours and the market’s",
        '<table class="gaps"><tr><td></td><th scope="col">Ours</th>'
        f'<th scope="col">Market</th><th scope="col">Gap</th></tr>{rows}</table>'
        '<p class="note">Our spread is worked out from our win chance, so those two are one '
        "opinion, not two. The card rounds to the nearest half point. Gaps are grouped before "
        "rounding: Toss-up is under 2 points, Lean is 2 to 4 and Strong is more than 4.</p>"
        '<p class="note">Our side is the side of the market’s line our number falls on. It can '
        "be the team we expect to lose, if we expect a closer game than the market does. This "
        "isn’t betting advice.</p>",
    )


def draw_why(pick):
    if pick.reasons:
        reasons = "".join(
            f"<li>{escape(text)} (adds about {percentage_points(size)} to the win chance)</li>"
            for size, text in pick.reasons
        )
        reasons = f"<ul>{reasons}</ul>"
    else:
        reasons = '<p class="note">Not saved for this prediction.</p>'
    return section(f"Why we pick the {escape(pick.pick.nick)}", reasons)


def draw_caution(pick, extra):
    """Reasons to trust the numbers less. Each line only shows if it applies."""
    has_total = pick.forecast is not None and pick.forecast.total_used == "model"
    knows_weather = has_total and pick.forecast.weather != ""  # the newer total
    lines = []
    if pick.against:
        size, text = pick.against
        lines.append(
            f"{escape(text)} (takes about {percentage_points(-size)} off the win chance)."
        )
    if pick.disagrees:
        lines.append(f"The betting market favors the {escape(pick.favorite.nick)}.")
    for side in [pick.away, pick.home]:
        if side.qb_uncertain:
            lines.append(f"<strong>QB unconfirmed</strong> for the {escape(side.nick)}.")
        elif side.qb_note:
            total = " Our total doesn’t account for that. Our win chance does." if has_total else ""
            if knows_weather:
                total = " Our win chance and total account for that."
            lines.append(
                f"<strong>Quarterback change:</strong> {escape(side.qb)} is expected to start "
                f"for the {escape(side.nick)}.{total}"
            )
    if extra.windy_mph:
        total = " Our numbers don’t account for weather."
        if knows_weather:
            total = " Our total accounts for that. Our win chance and spread don’t."
        lines.append(f"<strong>Wind</strong> of about {extra.windy_mph} mph is forecast.{total}")
    if knows_weather and pick.forecast.weather == SNOW:
        lines.append("<strong>Snow</strong> is forecast. Our total doesn’t account for snow.")
    if knows_weather and pick.forecast.weather == NOT_OUT:
        lines.append("Our total assumes average weather until the forecast is out.")
    for side in [pick.away, pick.home]:
        for player in newly_out(side):
            lines.append(
                f"<strong>{escape(player['name'])}</strong> ({escape(side.code)}) is newly out."
            )
    if not pick.final_injuries:
        lines.append("Final injury reports weren’t out for both teams when this was logged.")
    if has_total and not pick.forecast.counts_injuries and (pick.away.missing or pick.home.missing):
        lines.append("Our total doesn’t account for missing players.")
    if not lines:
        return ""
    return section("Reasons for caution", f"<ul>{''.join(f'<li>{x}</li>' for x in lines)}</ul>")


def draw_track_record(gaps, backtest):
    """How gaps of the same size did in the backtest."""
    rows = []
    for gap in gaps:
        record = find_record(gap, backtest)
        if gap.what == "Win chance":
            rows.append("<tr><td>Win chance</td><td><small>No record against the odds yet</small></td></tr>")
        elif record:
            score = f"{record['wins']}-{record['losses']}-{record['pushes']}"
            rows.append(
                f"<tr><td>{gap.what}, {gap.group[0].lower()}{gap.group[1:]}</td><td>{score}"
                f"<small>{describe_record(record)}</small></td></tr>"
            )
    if not rows:
        return ""
    return section(
        "Track record for gaps this size", f"<table>{''.join(rows)}</table>",
        '<p class="note">Win-loss-push in our 2023 to 2026 backtest. Break-even is '
        f"{BREAK_EVEN:.1%}. It used our earlier total, which didn’t account for weather or QB "
        "changes. Strong gaps weren’t right more often than small ones. Results of "
        "live picks are on the Track record page.</p>",
    )  # fmt: skip


def draw_signals(pick, extra):
    """The tracked signals that are on. They are separate from our models."""
    if not extra.signals:
        return ""
    parts = []
    for row in extra.signals:
        test = extra.signal_tests.get(row["signal"])
        against = ""
        lines = pick.forecast
        if row["side"] == UNDER and lines and lines.exact_market_total is not None:
            if lines.total_used == "model" and lines.exact_total > lines.exact_market_total:
                against = " Our total points the other way."
        record = ""
        if test:
            count = {"games": test["wins"] + test["losses"], "too_early": False}
            passed = "passed" if row["label"] == "passed" else "didn’t pass"
            record = (
                f'<p class="note">2023 to 2026: {test["wins"]}-{test["losses"]}-{test["pushes"]}, '
                f"{describe_record(test | count)}. It {passed} our test, which is stricter "
                "because we tried four ideas at once.</p>"
            )
        parts.append(
            f'<p><span class="verdict">{escape(row["label"].capitalize())}</span> '
            f"<strong>{SIGNAL_NAMES[row['signal']]}</strong> "
            f"{escape(describe_signal(row, pick))}.{against}</p>{record}"
        )
    return section(
        "Tracked signals", *parts,
        '<p class="note">Ideas we are testing. Our models don’t use them.</p>',
    )  # fmt: skip


def draw_qbs(pick):
    return section("Quarterbacks", draw_qb(pick.away), draw_qb(pick.home))


def draw_likely_range(pick):
    if pick.forecast is None:
        return ""
    return (
        "<h4>Likely range</h4><ul>"
        f"<li>Margin: {escape(pick.forecast.margin_range)}</li>"
        f"<li>Total: {escape(pick.forecast.total_range)}</li></ul>"
        '<p class="note">About 8 in 10 games should land in each range.</p>'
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
    new = sum(len(newly_out(side)) for side in [pick.away, pick.home])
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


def draw_more(pick, matchups=""):
    """Everything else, which opens from its own line in the breakdown."""
    models = "".join(
        f"<tr><td>{escape(name)}</td><td>{escape(team)} {chance}%</td></tr>"
        for name, team, chance in pick.models
    )
    return (
        "<details><summary>Likely range, key matchups and all models</summary>"
        f"{draw_likely_range(pick)}{matchups}"
        f"<h4>All three models</h4><table>{models}</table></details>"
    )


def draw_breakdown(pick, extra, matchups=""):
    gaps = find_gaps(pick)
    logged = f"{pick.logged_at:%A, %B} {pick.logged_at.day} at {clock(pick.logged_at)}"
    return (
        f'<div class="breakdown">{draw_lean(gaps, extra.backtest)}{draw_gaps(gaps)}'
        f"{draw_why(pick)}{draw_caution(pick, extra)}"
        f"{draw_track_record(gaps, extra.backtest)}{draw_signals(pick, extra)}"
        f'{draw_qbs(pick)}<div class="full">{draw_injuries(pick)}{draw_more(pick, matchups)}'
        f'<p class="note logged">For information only. Logged {logged}</p></div></div>'
    )


def draw_card(pick, is_next=False, show_day=False, matchups="", extra=None, is_open=False):
    """Return the HTML for one game, which opens to show its breakdown.

    `matchups` is already HTML. `extra` holds its saved wind, signals and past results.
    """
    extra = extra or Extra()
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
    stripe = f"light-dark({stand_out(winner.color, LIGHT)}, {stand_out(winner.color, DARK)})"
    return (
        f'<details class="card game"{" open" if is_open else ""} '
        f'style="border-left:5px solid {stripe}"><summary>'
        f'<div class="top"><span>{when}</span>{tag}</div>'
        f'<p class="teams">{escape(pick.away.name)} at {escape(pick.home.name)}</p>'
        f"{draw_result(pick)}"
        f'<p class="pick"><span>{escape(winner.nick)}</span>'
        f"<span>{winner.chance}%</span></p>"
        f'<div class="under">{draw_score(pick)}<span class="label">{say_confidence(pick.confidence)}</span></div>'
        f'<div class="bar" role="img" aria-label="{escape(pick.away.nick)} '
        f'{pick.away.chance}%, {escape(pick.home.nick)} {pick.home.chance}%">{bar}</div>'
        f'<div class="names"><span>{escape(pick.away.code)} {pick.away.chance}%</span>'
        f"<span>{escape(pick.home.code)} {pick.home.chance}%</span></div>"
        f"{draw_market(pick)}{draw_lines(pick)}{draw_tags(pick, extra)}"
        '<span class="open">Game breakdown</span></summary>'
        f"{draw_breakdown(pick, extra, matchups)}</details>"
    )


def draw_cards(picks, next_id=None, show_day=False, matchups=None, extras=None):
    """Draw the games. `matchups` and `extras` map a game to what `draw_card` needs."""
    matchups, extras = matchups or {}, extras or {}
    cards = "".join(
        draw_card(
            pick, pick.game_id == next_id, show_day,
            matchups.get(pick.game_id, ""), extras.get(pick.game_id),
        )
        for pick in picks
    )  # fmt: skip
    return f'{CSS}<div class="picks">{cards}</div>'
