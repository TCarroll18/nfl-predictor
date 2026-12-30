"""What the home page shows, taken from numbers saved for the other pages.

Each part is None when something it needs is missing, and the page leaves that part out.
"""

from dataclasses import dataclass
from html import escape

from src.record import count_live


@dataclass
class NextGame:
    teams: str
    when: str
    pick: str
    chance: int
    score: str  # "" if no score was saved for this pick
    total: str
    unsure: str  # the team whose QB is in real doubt, or ""


def find_next(picks):
    """The next game to kick off, or None."""
    ahead = sorted((pick for pick in picks if pick.status == "upcoming"), key=lambda pick: pick.kickoff)
    if not ahead:
        return None
    pick, score, total = ahead[0], "", ""
    # A total borrowed from the betting market isn't our prediction, so it stays off this page.
    if pick.forecast is not None and pick.forecast.total_used == "model":
        high, low = (part.rsplit(" ", 1)[1] for part in pick.forecast.score.split(", "))
        score, total = f"{pick.pick.nick} {high}–{low}", pick.forecast.total
    return NextGame(
        teams=f"{pick.away.nick} at {pick.home.nick}",
        when=f"{pick.kickoff:%A}, {pick.kickoff:%I:%M %p} ET".replace(", 0", ", "),
        pick=pick.pick.nick,
        chance=pick.pick.chance,
        score=score,
        total=total,
        unsure=" and ".join(side.nick for side in [pick.away, pick.home] if side.qb_uncertain),
    )


def describe_last_week(weeks):
    """Such as "Week 16: 11 of 16 winners right", for the newest week that is completely finished.

    `weeks` maps (season, week) to its picks.
    """
    done = [when for when, picks in weeks.items() if picks and all(pick.status == "final" for pick in picks)]
    if not done:
        return None
    counted = count_live(weeks[max(done)])
    if not counted["games"]:
        return None
    return f"Week {max(done)[1]}: {counted['right']} of {counted['games']} winners right"


def read_test(results):
    """The final test's accuracy beside the betting favorite's, from the saved stage 6 results."""
    try:
        period, found = "2023-2026", results["periods"]["2023-2026"]
        return {
            "years": period.replace("-", " to "), "games": f"{found['games']:,}",
            "model": f"{found['model']['accuracy']:.1%}", "market": f"{found['market']['accuracy']:.1%}",
        }  # fmt: skip
    except (KeyError, TypeError):
        return None


def draw_next(game):
    """The card for the next game."""
    unsure = f'<p class="unsure">QB unconfirmed: {escape(game.unsure)}</p>' if game.unsure else ""
    score = (
        f'<p class="ends"><span>Predicted: {escape(game.score)}</span><span>Total {escape(game.total)}</span></p>'
        if game.score else ""
    )  # fmt: skip
    return (
        f'<section class="next-game" aria-label="Next game"><p class="ends soft"><span>Next game</span>'
        f'<span>{escape(game.when)}</span></p><p class="soft teams">{escape(game.teams)}</p>'
        f'<p class="ends winner"><strong>{escape(game.pick)}</strong><strong class="chance">{game.chance}%</strong></p>'
        f'<div class="chance-bar" role="img" aria-label="{game.chance}% chance the {escape(game.pick)} win">'
        f'<span style="width:{game.chance}%"></span></div>{score}{unsure}</section>'
    )


def draw_number(number, text, main=False):
    return f'<div class="big-number{" main" if main else ""}"><strong>{number}</strong><p>{escape(text)}</p></div>'
