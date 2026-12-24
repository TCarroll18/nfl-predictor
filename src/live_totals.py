"""The total we show: the stage 8 total, adjusted for weather and QB changes.

It has its own add-only log, written after the picks, so nothing here can affect them. The
stage 8 total stays in the score log, in the background. The margin never changes.
"""

from pathlib import Path

import pandas as pd

from src.live import format_utc
from src.scores import make_score
from src.weather_total import QB, RAIN, WIND, adjust, rain_input, wind_input

TOTAL_LOG = Path("predictions/total_log.csv")
FORECAST, INDOORS, NOT_OUT, SNOW = "forecast", "indoors", "not out yet", "snow"
SNOWY = 50  # percent chance


def describe_weather(airport, knots, chance, kind):
    """What the total could know about a game's weather."""
    if pd.isna(airport):
        return INDOORS  # or abroad, or a roof that opens
    if pd.isna(knots) and pd.isna(chance):
        return NOT_OUT
    return SNOW if kind == "snow" and chance >= SNOWY else FORECAST


def add_weather(games, winds, rain):
    """Add the inputs. `winds` maps games to knots, and `rain` to (chance, kind).

    A game without a forecast stays blank, which counts as average weather.
    """
    ids = games["game_id"]
    knots = ids.map(winds).astype(float)
    chance = ids.map({game: value[0] for game, value in rain.items()}).astype(float)
    kind = ids.map({game: value[1] for game, value in rain.items()})
    weather = [describe_weather(*row) for row in zip(games["airport"], knots, chance, kind)]
    outdoors = pd.Series([name != INDOORS for name in weather], index=games.index)
    return games.assign(
        **{WIND: wind_input(knots).where(outdoors),
           RAIN: rain_input(chance, kind).where(outdoors)},
        wind_knots=knots, rain_chance=chance, weather=weather,
    )  # fmt: skip


def make_total_rows(games, scores, frozen, log, code_commit, now):
    """Return a row for each game whose prediction or total changed.

    `games` needs the three inputs and new_qb. `scores` maps each game to its latest score row.
    """
    points = adjust(games, frozen["adjustment"])
    last = {} if log is None else totals_that_count(log)
    rows = []
    for game, moves in zip(games.to_dict("records"), points.to_dict("records")):
        score = scores.get(game["game_id"])
        if score is None or pd.Timestamp(score["kickoff_utc"]) <= now:
            continue
        moves = {name: round(value, 4) + 0.0 for name, value in moves.items()}
        total = round(score["total"] + sum(moves.values()), 4)
        before = last.get(game["game_id"])
        if before and (before["win_logged_at_utc"], before["total"]) == (score["win_logged_at_utc"], total):
            continue
        rows.append(
            {
                "logged_at_utc": format_utc(now),
                "win_logged_at_utc": score["win_logged_at_utc"],
                "kickoff_utc": score["kickoff_utc"],
                "game_id": game["game_id"],
                "season": score["season"],
                "week": score["week"],
                "version": frozen["version"],
                "total": total,
                "stage8_total": score["total"],
                "wind_points": moves[WIND],
                "rain_points": moves[RAIN],
                "qb_points": moves[QB],
                "weather": game["weather"],
                "wind_knots": game["wind_knots"],
                "rain_chance": game["rain_chance"],
                "new_qb": bool(game["new_qb"]),
                "total_range": frozen["likely_range"],
                # Only a benchmark, never an input.
                "market_total_line": score["market_total_line"],
                "code_commit": code_commit,
            }
        )
    return pd.DataFrame(rows)


def totals_that_count(log):
    """Return {game: its last total logged before kickoff}."""
    logged = pd.to_datetime(log["logged_at_utc"], utc=True)
    before = log[logged < pd.to_datetime(log["kickoff_utc"], utc=True)]
    last = before.groupby("game_id", sort=False).tail(1)
    return {row["game_id"]: row for row in last.to_dict("records")}


def use_totals(scores, log):
    """Put the new total in each score row, so only one total is ever shown.

    The predicted score is worked out again from our margin and the new total. A game
    without a new total, such as one from before it took over, keeps the stage 8 one.
    """
    if log is None:
        return scores
    totals, result = totals_that_count(log), {}
    for game, score in scores.items():
        new = totals.get(game)
        if new is not None:
            home_is_pick = score["chosen_home_prob"] >= 0.5
            away, home = make_score(home_is_pick, score["home_margin"], new["total"])
            score = score | {
                "total": new["total"], "total_range": new["total_range"],
                "market_total_line": new["market_total_line"],
                "away_points": away, "home_points": home, "total_details": new,
            }  # fmt: skip
        result[game] = score
    return result


def started_on(log):
    """When the new total was first logged, Eastern time, or None."""
    if log is None or log.empty:
        return None
    return pd.to_datetime(log["logged_at_utc"], utc=True).min().tz_convert("America/New_York")


def describe_moves(details):
    """Such as "Rain and wind: −4 points", or "" if nothing worth a line moved the total.

    Weather only shows when it lowers the total by a point or more: the small rise in calm,
    dry weather isn't news. A QB only shows if he is new and moves it by a point or more.
    """
    parts = []
    weather = details["wind_points"] + details["rain_points"]
    if weather <= -1:
        names = [name for name in ["rain", "wind"] if details[f"{name}_points"] <= -0.25]
        parts.append(f"{' and '.join(names)}: {show_points(weather)}")
    if details["new_qb"] and abs(details["qb_points"]) >= 1:
        parts.append(f"new QB: {show_points(details['qb_points'])}")
    text = ", ".join(parts)
    return text[:1].upper() + text[1:]


def show_points(points):
    size = round(abs(points))
    return f"{'−' if points < 0 else '+'}{size} point{'' if size == 1 else 's'}"
