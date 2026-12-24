"""Save wind forecasts for outdoor games that kick off in the next day and a half.

They go in their own add-only log. The workflow runs this last, so a problem here
can't stop the predictions. Nothing is predicted or scored.

If the weather site is down, the forecast is left out and the run shows a warning. The run
only fails once a game has gone 24 hours without one.

Run from the project folder:
    python -m scripts.save_forecasts
    python -m scripts.save_forecasts --dry-run    (shows everything, saves nothing)
"""

import os
import sys

import nflreadpy as nfl
import pandas as pd
import requests
from nflreadpy.config import update_config

from scripts.predict_live import (
    check_log_is_untouched,
    commit_and_push,
    show_on_github,
    utc_now,
)
from src.data import clean_games
from src.forecasts import (
    FORECAST_LOG,
    ISSUED_EVERY,
    WAITS,
    download_forecast,
    find_airport,
    issue_time,
    wind_during_game,
)
from src.live import LiveDataError, add_utc_kickoff, append_to_log, format_utc

AHEAD = pd.Timedelta(hours=36)
MISSING_TOO_LONG = pd.Timedelta(hours=24)
SITE_IS_DOWN = (requests.ConnectionError, requests.Timeout)


def find_games(schedule, now):
    """Return the outdoor US games that kick off within 36 hours."""
    games = add_utc_kickoff(clean_games(schedule, keep_unplayed=True))
    details = schedule.set_index("game_id")[["roof", "stadium", "stadium_id"]]
    games = games.join(details, on="game_id")
    games = games[(games["kickoff_utc"] > now) & (games["kickoff_utc"] <= now + AHEAD)]
    return games.assign(airport=[find_airport(game) for game in games.to_dict("records")])


def get_newest(game, now, waits):
    """Return (issue time, forecast time, knots) from the newest forecast that is out."""
    newest = min(issue_time(game["kickoff_utc"]), now.floor(ISSUED_EVERY))
    for issued in [newest, newest - ISSUED_EVERY]:
        wind = wind_during_game(download_forecast(game["airport"], issued, waits), game["kickoff_utc"])
        if wind:
            return issued, *wind
    raise LiveDataError("no forecast is out")


def collect(games, already_saved, now):
    """Return the new rows, and {game: why it got no forecast}.

    One bad game doesn't stop the others. But if the site is still down after all the
    tries, skip the rest, so a long outage can't use up the step's 5 minutes.
    """
    rows, missed = [], {}
    waits = list(WAITS)  # shared by all the games
    is_down = False
    for game in games.dropna(subset=["airport"]).to_dict("records"):
        if is_down:
            missed[game["game_id"]] = "the weather site couldn't be reached"
            continue
        try:
            issued, time, knots = get_newest(game, now, waits)
        except SITE_IS_DOWN:
            is_down = True
            missed[game["game_id"]] = "the weather site couldn't be reached"
            continue
        except (requests.RequestException, LiveDataError, KeyError, ValueError) as error:
            missed[game["game_id"]] = str(error)
            continue
        if (game["game_id"], format_utc(issued)) in already_saved:
            continue
        rows.append(
            {
                "saved_at_utc": format_utc(now),
                "kickoff_utc": format_utc(game["kickoff_utc"]),
                "game_id": game["game_id"],
                "season": game["season"],
                "week": game["week"],
                "stadium_id": game["stadium_id"],
                "airport": game["airport"],
                "issued_utc": format_utc(issued),
                "forecast_for_utc": format_utc(time),
                "wind_knots": knots,
            }
        )
    return pd.DataFrame(rows), missed


def sort_missed(missed, games, already_saved, now):
    """Return (warnings, problems). Only problems make the run show as failed.

    A game's forecast is due 36 hours before kickoff. It is a problem if the game still
    has none at all 24 hours after that. An older saved forecast counts as having one.
    """
    due = games.set_index("game_id")["kickoff_utc"] - AHEAD
    have_one = {game_id for game_id, _ in already_saved}
    warnings, problems = [], []
    for game_id, reason in missed.items():
        if game_id in have_one:
            warnings.append(f"No newer wind forecast for {game_id}, so the last one stays: {reason}")
        elif now - due[game_id] < MISSING_TOO_LONG:
            warnings.append(f"No wind forecast yet for {game_id}: {reason}. The next run tries again.")
        else:
            problems.append(f"No wind forecast for {game_id} after 24 hours: {reason}")
    return warnings, problems


def show_warning(message):
    """Print a warning. On GitHub Actions, it also shows on the run's page."""
    print(f"WARNING: {message}")
    if os.environ.get("GITHUB_ACTIONS"):
        text = message.replace("%", "%25").replace("\n", "%0A")
        print(f"::warning::{text}")


def run(dry_run):
    update_config(cache_mode="off")
    now = utc_now()
    season = nfl.get_current_season()
    games = find_games(nfl.load_schedules([season]).to_pandas(), now)
    print(f"{len(games)} games in the next 36 hours, {games['airport'].notna().sum()} outdoors.")
    saved = set()
    if FORECAST_LOG.exists():
        log = pd.read_csv(FORECAST_LOG)
        saved = set(zip(log["game_id"], log["issued_utc"]))
    rows, missed = collect(games, saved, now)
    warnings, problems = sort_missed(missed, games, saved, now)
    for warning in warnings:
        show_warning(warning)
    if rows.empty:
        print("No new forecasts.")
        return problems
    print(rows[["game_id", "airport", "issued_utc", "wind_knots"]].to_string(index=False))
    if dry_run:
        print("Dry run: nothing was saved.")
        return problems
    check_log_is_untouched(FORECAST_LOG)
    append_to_log(FORECAST_LOG, rows)
    commit_and_push(f"Save wind forecasts ({len(rows)} games)", log=FORECAST_LOG)
    print(f"Saved {len(rows)} forecasts to {FORECAST_LOG}.")
    return problems


def main():
    options = sys.argv[1:]
    if set(options) - {"--dry-run"}:
        sys.exit("The only option is --dry-run")
    try:
        problems = run("--dry-run" in options)
    except (LiveDataError, ConnectionError, RuntimeError) as error:
        problems = [f"Forecasts weren't saved: {error}"]
    for problem in problems:
        print(f"PROBLEM: {problem}")
        show_on_github(problem)
    if problems:
        sys.exit(1)


if __name__ == "__main__":
    main()
