"""Compare our spread and total with the betting market's, for the Track record page.

It only measures predictions already made. Nothing is predicted or chosen here.

The spread is written as the home team's expected margin, so 3 means the home team
is favored by 3 points. That lets spreads and totals share the same arithmetic: each
has our number, the market's line and what actually happened.
"""

import math

import pandas as pd

from src.evaluate import win_rate_range
from src.live import predictions_that_count
from src.live_scores import scores_that_count
from src.live_totals import totals_that_count

TOO_FEW = 100  # below this many decided games, it is too early to judge
GAPS = ["Under 2 points", "2 to 4 points", "More than 4 points"]
# The names shown for each group. They describe the gap, not a proven chance of winning.
GAP_LABELS = dict(zip(GAPS, ["Toss-up", "Lean", "Strong"]))
COLUMNS = ["game_id", "what", "ours", "line", "actual", "final_line"]


# --- One game ------------------------------------------------------------------


def find_result(ours, line, actual):
    """Return "win", "loss" or "push" for the side of the line our number was on.

    It is empty if there was no line, or if our number was exactly on it.
    """
    if pd.isna(line) or ours == line:
        return ""
    if actual == line:
        return "push"
    return "win" if (actual > line) == (ours > line) else "loss"


def name_side(what, ours, line, home, away):
    """Return the side of the line our number is on, such as "Eagles +6.5" or "Under 47.5".

    It is empty if there is no line, or if our number is exactly on it, as in `find_result`.
    """
    if pd.isna(line) or ours == line:
        return ""
    if what == "total":
        return f"{'Over' if ours > line else 'Under'} {line:g}"
    # Spreads are the home team's margin, so a home favorite at 3 gives up 3 points.
    team, points = (home, -line) if ours > line else (away, line)
    return f"{team} {points:+g}".replace("-", "−") if points else f"{team} even"


def find_movement(ours, line, final_line):
    """Return whether the line later moved "toward" or "away" from our number."""
    if pd.isna(line) or pd.isna(final_line) or ours == line:
        return ""
    if final_line == line:
        return "unchanged"
    return "toward" if (final_line > line) == (ours > line) else "away"


def find_gap(ours, line):
    """Return which size group the gap is in. Exactly 2 and 4 are in the middle one."""
    if pd.isna(line):
        return ""
    gap = round(abs(ours - line), 6)  # so 2 isn't stored as 1.9999999999
    if gap < 2:
        return GAPS[0]
    return GAPS[1] if gap <= 4 else GAPS[2]


# --- Many games ----------------------------------------------------------------


def find_finished(schedule):
    """Return {game: its final score and final lines} for the games that are over.

    The score is (away, home) and includes overtime. A missing line is None.
    """
    games = schedule.dropna(subset=["home_score", "away_score"])
    return {
        game.game_id: {
            "score": [int(game.away_score), int(game.home_score)],
            "spread": None if pd.isna(game.spread_line) else float(game.spread_line),
            "total": None if pd.isna(game.total_line) else float(game.total_line),
        }
        for game in games.itertuples()
    }


def list_live_games(log, score_log, scores, final_lines, total_log=None):
    """Return a spread row and a total row for each finished game.

    Only the last prediction before kickoff counts. If its spread and total weren't
    saved, the game is left out, even if an earlier prediction had them. `scores` maps
    each game to (away, home), overtime included, and `final_lines` to (spread, total).

    A game with a newer total in `total_log` uses the last one logged before kickoff and the
    line saved with it. Each game has one total: the one the site showed.
    """
    saved = scores_that_count(score_log)
    totals = {} if total_log is None else totals_that_count(total_log)
    rows = []
    for win in predictions_that_count(log).to_dict("records"):
        game = win["game_id"]
        forecast, new = saved.get(game), totals.get(game)
        if game not in scores:
            continue
        if new is not None:
            rows.append((game, "total", new["total"], new["market_total_line"],
                         sum(scores[game]), final_lines.get(game, (None, None))[1]))  # fmt: skip
        if forecast is None:
            continue
        if forecast["win_logged_at_utc"] != win["logged_at_utc"]:
            continue  # it belongs to an earlier prediction
        away, home = scores[game]
        final_spread, final_total = final_lines.get(game, (None, None))
        rows.append((game, "spread", forecast["home_margin"],
                     forecast["market_spread_line"], home - away, final_spread))  # fmt: skip
        if new is None and forecast["total_used"] == "model":  # a borrowed total isn't our prediction
            rows.append((game, "total", forecast["total"],
                         forecast["market_total_line"], home + away, final_total))  # fmt: skip
    return add_results(pd.DataFrame(rows, columns=COLUMNS))


def add_results(games):
    """Add each row's result, line movement and gap group."""
    rows = list(games.itertuples())
    return games.assign(
        result=[find_result(row.ours, row.line, row.actual) for row in rows],
        movement=[find_movement(row.ours, row.line, row.final_line) for row in rows],
        gap=[find_gap(row.ours, row.line) for row in rows],
    )


def find_share(yes, no):
    """Return how often something happened, with its 95% range.

    With no games there is no percentage, so those values are None.
    """
    count = yes + no
    share = {"games": count, "rate": None, "low": None, "high": None}
    if count:
        low, high = win_rate_range([True] * yes + [False] * no)
        share |= {"rate": yes / count, "low": low, "high": high}
    return share | {"too_early": count < TOO_FEW}


def compare_shares(first, second):
    """Return how much higher the first share is, with a 95% range for the difference.

    This is Newcombe's method, which combines the two shares' own ranges. If the range
    excludes zero, the difference is bigger than luck alone would usually give.
    """
    if first["rate"] is None or second["rate"] is None:
        return None
    gap = first["rate"] - second["rate"]
    below = math.hypot(first["rate"] - first["low"], second["high"] - second["rate"])
    above = math.hypot(first["high"] - first["rate"], second["rate"] - second["low"])
    return {
        "gap": gap, "low": gap - below, "high": gap + above,
        "too_early": first["too_early"] or second["too_early"],
    }  # fmt: skip


def count_results(games):
    """Return the win-loss-push record. Pushes are left out of the percentage."""
    wins, losses, pushes = (
        int((games["result"] == name).sum()) for name in ["win", "loss", "push"]
    )
    return {"wins": wins, "losses": losses, "pushes": pushes} | find_share(wins, losses)


def count_movement(games):
    """Return how often the line moved toward us, out of the times it moved."""
    toward, away, unchanged = (
        int((games["movement"] == name).sum()) for name in ["toward", "away", "unchanged"]
    )
    return {"toward": toward, "away": away, "unchanged": unchanged} | find_share(toward, away)


def average_miss(games):
    """Return our average miss and the market's, on the games that had a line."""
    lined = games.dropna(subset=["line"])
    if lined.empty:
        return {"games": 0, "ours": None, "market": None}
    return {
        "games": len(lined),
        "ours": float((lined["ours"] - lined["actual"]).abs().mean()),
        "market": float((lined["line"] - lined["actual"]).abs().mean()),
    }


def summarize(games):
    """Return everything the page shows for the spread, or for the total."""
    return {
        "miss": average_miss(games),
        "record": count_results(games),
        "by_gap": {gap: count_results(games[games["gap"] == gap]) for gap in GAPS},
        "movement": count_movement(games),
    }
