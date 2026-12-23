"""Save wind forecasts for outdoor games that kick off in the next day and a half.

They go in their own add-only log. The workflow runs this last, so a problem here
can't stop the predictions. Nothing is predicted or scored.

Run from the project folder:
    python -m scripts.save_forecasts
    python -m scripts.save_forecasts --dry-run    (shows everything, saves nothing)
"""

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
    download_forecast,
    find_airport,
    issue_time,
    wind_during_game,
)
from src.live import LiveDataError, add_utc_kickoff, append_to_log, format_utc

AHEAD = pd.Timedelta(hours=36)


def find_games(schedule, now):
    """Return the outdoor US games that kick off within 36 hours."""
    games = add_utc_kickoff(clean_games(schedule, keep_unplayed=True))
    details = schedule.set_index("game_id")[["roof", "stadium", "stadium_id"]]
    games = games.join(details, on="game_id")
    games = games[(games["kickoff_utc"] > now) & (games["kickoff_utc"] <= now + AHEAD)]
    return games.assign(airport=[find_airport(game) for game in games.to_dict("records")])


def get_newest(game, now):
    """Return (issue time, forecast time, knots) from the newest forecast that is out."""
    newest = min(issue_time(game["kickoff_utc"]), now.floor(ISSUED_EVERY))
    for issued in [newest, newest - ISSUED_EVERY]:
        wind = wind_during_game(download_forecast(game["airport"], issued), game["kickoff_utc"])
        if wind:
            return issued, *wind
    raise LiveDataError("no forecast is out")


def collect(games, already_saved, now):
    """Return the new rows and the problems. One bad game doesn't stop the others."""
    rows, problems = [], []
    for game in games.dropna(subset=["airport"]).to_dict("records"):
        try:
            issued, time, knots = get_newest(game, now)
        except (requests.RequestException, LiveDataError, KeyError, ValueError) as error:
            problems.append(f"No wind forecast for {game['game_id']}: {error}")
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
    return pd.DataFrame(rows), problems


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
    rows, problems = collect(games, saved, now)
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
