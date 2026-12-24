"""Save rain forecasts for outdoor games that kick off in the next day and a half.

They go in their own add-only log, after everything else, so a problem here can't affect the
picks, the wind forecasts or the signals. If the weather site is down this only warns,
because its archive keeps old forecasts. The total we show uses these (scripts/log_totals.py).

Run from the project folder:
    python -m scripts.save_rain
    python -m scripts.save_rain --dry-run    (shows everything, saves nothing)
"""

import sys
from pathlib import Path

import nflreadpy as nfl
import pandas as pd
import requests
from nflreadpy.config import update_config

from scripts.predict_live import check_log_is_untouched, commit_and_push, show_on_github, utc_now
from scripts.save_forecasts import find_games, show_warning
from src.forecasts import ISSUED_EVERY, WAITS, download_forecast, issue_time, rain_during_game
from src.live import LiveDataError, append_to_log, format_utc

RAIN_LOG = Path("predictions/rain_log.csv")


def get_newest(game, now, waits):
    """Return (issue time, rain) from the newest forecast that is out, or None."""
    newest = min(issue_time(game["kickoff_utc"]), now.floor(ISSUED_EVERY))
    for issued in [newest, newest - ISSUED_EVERY]:
        rain = rain_during_game(
            download_forecast(game["airport"], issued, waits), game["kickoff_utc"]
        )
        if rain:
            return issued, rain
    return None


def collect(games, already_saved, now):
    """Return a row for each new forecast. A game without one only gets a warning."""
    rows, waits = [], list(WAITS)  # all the games share the same few tries
    for game in games.dropna(subset=["airport"]).to_dict("records"):
        try:
            found = get_newest(game, now, waits)
        except requests.RequestException:
            show_warning("The weather site couldn't be reached, so some rain forecasts weren't saved.")
            break
        if found is None:
            show_warning(f"No rain forecast is out for {game['game_id']}.")
            continue
        issued, rain = found
        if (game["game_id"], format_utc(issued)) in already_saved:
            continue
        rows.append(
            {
                "saved_at_utc": format_utc(now),
                "kickoff_utc": format_utc(game["kickoff_utc"]),
                "game_id": game["game_id"],
                "season": game["season"],
                "week": game["week"],
                "airport": game["airport"],
                "issued_utc": format_utc(issued),
                **rain,
                "period_ends_utc": format_utc(rain["period_ends_utc"]),
            }
        )
    return pd.DataFrame(rows)


def run(dry_run):
    update_config(cache_mode="off")
    now = utc_now()
    games = find_games(nfl.load_schedules([nfl.get_current_season()]).to_pandas(), now)
    saved = set()
    if RAIN_LOG.exists():
        log = pd.read_csv(RAIN_LOG)
        saved = set(zip(log["game_id"], log["issued_utc"]))
    rows = collect(games, saved, now)
    if rows.empty:
        print("No new rain forecasts.")
        return
    print(rows[["game_id", "issued_utc", "chance", "least_inches", "kind"]].to_string(index=False))
    if dry_run:
        print("Dry run: nothing was saved.")
        return
    check_log_is_untouched(RAIN_LOG)
    append_to_log(RAIN_LOG, rows)
    commit_and_push(f"Save rain forecasts ({len(rows)} games)", log=RAIN_LOG)


def main():
    options = sys.argv[1:]
    if set(options) - {"--dry-run"}:
        sys.exit("The only option is --dry-run")
    try:
        run("--dry-run" in options)
    except (LiveDataError, ConnectionError, RuntimeError) as error:
        print(f"PROBLEM: Rain forecasts weren't saved: {error}")
        show_on_github(f"Rain forecasts weren't saved: {error}")
        sys.exit(1)


if __name__ == "__main__":
    main()
