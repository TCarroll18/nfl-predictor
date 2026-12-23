"""Draw the picks as HTML cards. Every value comes from src/picks.py."""

from html import escape

# light-dark() follows the light or dark mode that Streamlit is showing.
CSS = """
<style>
/* Keep the page title and days smaller than the picks. */
.stMainBlockContainer { padding-top: 3.5rem; }
.stMainBlockContainer h1 { font-size: 28px; padding: 0 0 8px; }
.stMainBlockContainer h3 { font-size: 22px; padding: 8px 0 10px; }
.picks { display: grid; gap: 16px; align-items: start;
  grid-template-columns: repeat(auto-fill, minmax(min(340px, 100%), 1fr)); }
.card { --soft: light-dark(#55595f, #b9bec6); --line: light-dark(#d5d8dc, #43474f);
  --alert: light-dark(#8a3b00, #ffc38a); --alert-bg: light-dark(#fff1e3, #40260f);
  color: light-dark(#16181c, #f4f5f7); background: light-dark(#ffffff, #1b1e25);
  border: 1px solid var(--line); border-radius: 12px; padding: 16px;
  font-size: 16px; line-height: 1.45; }
.card p { margin: 0; font-size: inherit; }
.card .top { display: flex; justify-content: space-between; gap: 8px;
  color: var(--soft); font-size: 15px; }
.card .next { color: light-dark(#16181c, #f4f5f7); font-weight: 700; }
.card .teams { font-weight: 600; margin-top: 4px; }
.card .pick { font-size: 40px; font-weight: 750; line-height: 1.15; margin: 6px 0 8px;
  display: flex; justify-content: space-between; gap: 12px; flex-wrap: wrap; }
.card .label { display: inline-block; border: 1.5px solid currentColor;
  border-radius: 99px; padding: 1px 11px; font-size: 15px; font-weight: 650; }
.card .names { display: flex; justify-content: space-between; margin-top: 12px;
  font-size: 15px; }
.card .bar { display: flex; gap: 3px; height: 18px; margin: 4px 0 12px; }
.card .bar span { border: 1.5px solid light-dark(#3a3d42, #d3d7dd); min-width: 6px; }
.card .bar span:first-child { border-radius: 6px 0 0 6px; }
.card .bar span:last-child { border-radius: 0 6px 6px 0; }
.card .bar .other { background-image: repeating-linear-gradient(135deg,
  transparent 0 5px, rgba(255,255,255,.6) 5px 7px); }
.card .market { padding: 7px 10px; font-size: 15px; border-radius: 8px; border: 1px solid var(--line); }
.card .market.no { color: var(--alert); background: var(--alert-bg);
  border: 2px solid currentColor; font-weight: 650; }
.card .qbs { margin-top: 10px; }
.card .note { color: var(--soft); font-size: 15px; }
.card .unsure { color: var(--alert); font-weight: 600; font-size: 15px; }
.card .result { margin: 8px 0 4px; font-weight: 700; font-size: 18px; }
.card details { margin-top: 12px; border-top: 1px solid var(--line); }
.card summary { cursor: pointer; padding: 11px 0 3px; font-weight: 600; min-height: 32px; }
.card summary:focus-visible { outline: 3px solid light-dark(#1f5fbf, #8dbbff); }
.card h4 { font-size: 16px; font-weight: 700; margin: 12px 0 4px; padding: 0; }
.card ul { margin: 0; padding-left: 20px; }
.card li { margin: 3px 0; font-size: 15px; }
.card table { width: 100%; border-collapse: collapse; font-size: 15px; }
.card td { padding: 4px 0; border: 0; border-bottom: 1px solid var(--line); }
.card td:last-child { text-align: right; font-weight: 600; }
</style>
"""

MOST_MISSING = 5  # players listed per team


def clock(time):
    return f"{time.hour % 12 or 12}:{time:%M %p} ET"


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


def draw_qb(side):
    line = f"<p>{escape(side.code)}: <strong>{escape(side.qb)}</strong></p>"
    if side.qb_uncertain:
        return line + f'<p class="unsure">? Not certain to start: {escape(side.qb_note)}</p>'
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


def draw_missing(side):
    if not side.missing:
        return f"<li><strong>{escape(side.nick)}:</strong> no regulars listed</li>"
    players = "".join(
        f"<li>{escape(player['name'])}: {escape(player['note'])}</li>"
        for player in side.missing[:MOST_MISSING]
    )
    more = len(side.missing) - MOST_MISSING
    if more > 0:
        players += f"<li>and {more} more</li>"
    return f"<li><strong>{escape(side.nick)}</strong><ul>{players}</ul></li>"


def draw_details(pick):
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
        missing = f"<ul>{draw_missing(pick.away)}{draw_missing(pick.home)}</ul>"
        if not pick.final_injuries:
            missing += (
                '<p class="note">Logged before the final injury reports, so this '
                "only covers players on reserve lists.</p>"
            )
    else:
        why = missing = '<p class="note">Not saved for this prediction.</p>'
    logged = f"{pick.logged_at:%A, %B} {pick.logged_at.day} at {clock(pick.logged_at)}"
    return (
        "<details><summary>Why this pick, injuries and more</summary>"
        f"<h4>Main reasons for the {escape(pick.pick.nick)}</h4>{why}"
        f"<h4>Key missing players</h4>{missing}"
        f"<h4>All three models</h4><table>{models}</table>"
        f'<p class="note" style="margin-top:12px">Logged {logged}</p></details>'
    )


def draw_card(pick, is_next=False, show_day=False):
    """Return the HTML for one game."""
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
        f'<span class="label">{pick.confidence}</span>'
        f'<div class="names"><span>{escape(pick.away.code)} {pick.away.chance}%</span>'
        f"<span>{escape(pick.home.code)} {pick.home.chance}%</span></div>"
        f'<div class="bar" role="img" aria-label="{escape(pick.away.nick)} '
        f'{pick.away.chance}%, {escape(pick.home.nick)} {pick.home.chance}%">{bar}</div>'
        f"{draw_market(pick)}"
        f'<div class="qbs">{draw_qb(pick.away)}{draw_qb(pick.home)}</div>'
        f"{draw_details(pick)}</article>"
    )


def draw_cards(picks, next_id=None, show_day=False):
    cards = "".join(
        draw_card(pick, is_next=pick.game_id == next_id, show_day=show_day)
        for pick in picks
    )
    return f'{CSS}<div class="picks">{cards}</div>'
