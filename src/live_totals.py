"""The total we show: the stage 8 total, adjusted for weather, QB changes and missing players.

The stage 12 total (weather and QBs) and the stage 18 one (missing players too) each have an
add-only log, written after the picks, so nothing here can affect them. The stage 18 one is
shown. The others stay in the background. The margin never changes.
"""

from pathlib import Path

import pandas as pd

from src.injury_total import MISSING_DEFENSE, MISSING_OFFENSE
from src.live import format_utc
from src.scores import make_score
from src.weather_total import QB, RAIN, WIND, adjust, rain_input, wind_input

TOTAL_LOG = Path("predictions/total_log.csv")  # stage 12, now in the background
INJURY_LOG = Path("predictions/total_injury_log.csv")  # stage 18, the one shown
FORECAST, INDOORS, NOT_OUT, SNOW = "forecast", "indoors", "not out yet", "snow"
SNOWY = 50  # percent chance
GAMES_TO_JUDGE = 100  # then the higher average miss loses. Set before any result.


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


def make_injury_rows(games, totals, frozen, log, code_commit, now):
    """Return a row for each game whose injury-adjusted total or prediction changed.

    `games` needs the two missing-player inputs. `totals` maps each game to its latest stage 12
    row, which this adds to.
    """
    points = adjust(games, frozen["adjustment"])
    last = {} if log is None else totals_that_count(log)
    rows = []
    for game, moves in zip(games.to_dict("records"), points.to_dict("records")):
        previous = totals.get(game["game_id"])
        if previous is None or pd.Timestamp(previous["kickoff_utc"]) <= now:
            continue
        offense, defense = (round(moves[name], 4) + 0.0 for name in [MISSING_OFFENSE, MISSING_DEFENSE])
        total = round(previous["total"] + offense + defense, 4)
        before = last.get(game["game_id"])
        if before and (before["win_logged_at_utc"], before["total"]) == (previous["win_logged_at_utc"], total):
            continue
        rows.append(
            previous
            | {
                "logged_at_utc": format_utc(now),
                "version": frozen["version"],
                "total": total,
                "total_range": frozen["likely_range"],
                "code_commit": code_commit,
                "previous_version": previous["version"],
                "previous_total": previous["total"],
                "offense_points": offense,
                "defense_points": defense,
                "missing_offense": round(game[MISSING_OFFENSE], 4),
                "missing_defense": round(game[MISSING_DEFENSE], 4),
            }
        )
    return pd.DataFrame(rows)


def shown_totals(previous, injury):
    """One log of the totals we showed: the injury one where a game has it, or the stage 12 one."""
    if injury is None or injury.empty:
        return previous
    if previous is None:
        return injury
    return pd.concat([previous[~previous["game_id"].isin(injury["game_id"])], injury], ignore_index=True)


def compare_with_previous(injury, scores):
    """The average miss of both totals in the first 100 finished games that have both.

    `scores` maps each finished game to (away, home). The last total before kickoff counts.
    """
    rows = [] if injury is None else list(totals_that_count(injury).values())
    rows = sorted(
        (row for row in rows if row["game_id"] in scores),
        key=lambda row: (row["kickoff_utc"], row["game_id"]),
    )[:GAMES_TO_JUDGE]
    if not rows:
        return {"games": 0, "injury": None, "previous": None, "switch_back": False}
    injury_miss, previous_miss = (
        sum(abs(row[name] - sum(scores[row["game_id"]])) for row in rows) / len(rows)
        for name in ["total", "previous_total"]
    )
    return {
        "games": len(rows), "injury": injury_miss, "previous": previous_miss,
        "switch_back": len(rows) == GAMES_TO_JUDGE and injury_miss > previous_miss,
    }  # fmt: skip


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
    dry weather isn't news. A QB only shows if he is new and moves it by a point or more. Injuries
    show when both sides together move it by a point or more, naming what pushed it that way.
    """
    parts = []
    weather = details["wind_points"] + details["rain_points"]
    if weather <= -1:
        names = [name for name in ["rain", "wind"] if details[f"{name}_points"] <= -0.25]
        parts.append(f"{' and '.join(names)}: {show_points(weather)}")
    if details["new_qb"] and abs(details["qb_points"]) >= 1:
        parts.append(f"new QB: {show_points(details['qb_points'])}")
    offense, defense = injury_points(details)
    injuries = offense + defense
    if abs(injuries) >= 1:
        names = [name for name, points in name_injuries(offense, defense) if points * injuries > 0 and abs(points) >= 0.25]
        parts.append(f"{' and '.join(names)}: {show_points(injuries)}")
    text = ", ".join(parts)
    return text[:1].upper() + text[1:]


def injury_points(details):
    """The points for missing offense and defense. A total from before stage 18 has none."""
    found = [details.get(name) for name in ["offense_points", "defense_points"]]
    return [0.0 if value is None or pd.isna(value) else value for value in found]


def name_injuries(offense, defense):
    """Say what each side's points mean. Fewer players missing than average moves it too."""
    return [
        ("healthier offenses than usual" if offense > 0 else "missing offensive players", offense),
        ("missing defenders" if defense > 0 else "healthier defenses than usual", defense),
    ]


def show_points(points):
    size = round(abs(points))
    return f"{'−' if points < 0 else '+'}{size} point{'' if size == 1 else 's'}"
