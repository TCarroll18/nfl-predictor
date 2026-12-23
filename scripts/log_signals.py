"""Log the tracked signals for this week's games, and the final lines of past ones.

The workflow runs this after everything else, so a problem here can't stop the
predictions. It uses the QBs from the latest logged picks and the latest saved wind
forecasts. It never changes a prediction, and it scores nothing.

Run from the project folder:
    python -m scripts.log_signals
    python -m scripts.log_signals --dry-run    (shows everything, saves nothing)
"""

import json
import sys

import nflreadpy as nfl
import pandas as pd
from nflreadpy.config import update_config

from scripts.predict_live import (
    AUTO_MARGIN,
    LOG,
    check_code_is_committed,
    check_log_is_untouched,
    commit_and_push,
    git,
    load_schedule,
    show_on_github,
    utc_now,
)
from scripts.run_stage9 import FIRST_SEASON, SETTINGS, load_signal_plays
from src.forecasts import FORECAST_LOG
from src.inputs import fix_starters
from src.live import LiveDataError, NothingToLogYet, append_to_log, check_age, split_games
from src.live_signals import (
    FINAL_LINES,
    SIGNAL_LOG,
    find_live_signals,
    keep_measured_games,
    latest_winds,
    make_final_lines,
    make_signal_rows,
    pick_games,
)

SHOWN = ["game_id", "signal", "is_on", "side", "line", "value"]


def read(path):
    return pd.read_csv(path) if path.exists() else None


def save(path, rows, message, dry_run):
    """Add the rows to an add-only log, and push it."""
    if rows.empty:
        return
    if dry_run:
        print(f"Dry run: {len(rows)} rows for {path} weren't saved.")
        return
    check_log_is_untouched(path)
    append_to_log(path, rows)
    commit_and_push(message, log=path)
    print(f"Added {len(rows)} rows to {path}.")


def run(dry_run):
    if not dry_run:
        check_code_is_committed()
    update_config(cache_mode="off")
    settings = json.loads(SETTINGS.read_text())
    now = utc_now()
    games, updated = load_schedule()
    check_age("schedule", updated, now)
    totals = nfl.load_schedules(True).to_pandas().set_index("game_id")["total_line"]
    games = games.assign(total_line=games["game_id"].map(totals))
    log = read(SIGNAL_LOG)
    if log is not None:
        lines = make_final_lines(log, read(FINAL_LINES), games, now)
        save(FINAL_LINES, lines, f"Save final lines ({len(lines)} games)", dry_run)

    started, upcoming = split_games(games, now)
    upcoming = pick_games(pd.read_csv(LOG), upcoming, now + AUTO_MARGIN)
    if upcoming.empty:
        raise NothingToLogYet("This week has no logged picks for games still to come.")
    season = int(upcoming["season"].iloc[0])
    plays = load_signal_plays(range(FIRST_SEASON, season + 1))
    finished = fix_starters(keep_measured_games(started, upcoming, plays), plays)
    forecasts = read(FORECAST_LOG)
    winds = {} if forecasts is None else latest_winds(forecasts)
    signals = find_live_signals(finished, upcoming, plays, winds, settings["cutoffs"])

    commit = git("rev-parse", "HEAD").strip()
    now = utc_now()  # the downloads took a while, so check kickoff again
    upcoming = upcoming[upcoming["kickoff_utc"] > now + AUTO_MARGIN]
    signals = signals[signals["game_id"].isin(upcoming["game_id"])]
    rows = make_signal_rows(signals, upcoming, log, settings, commit, now)
    print(f"{len(signals)} tracked signals are on, and {len(rows)} rows are new or changed.")
    if len(rows):
        print(rows[SHOWN].to_string(index=False))
    save(SIGNAL_LOG, rows, f"Log tracked signals ({len(rows)} rows)", dry_run)


def main():
    options = sys.argv[1:]
    if set(options) - {"--dry-run"}:
        sys.exit("The only option is --dry-run")
    try:
        run("--dry-run" in options)
    except NothingToLogYet as error:
        print(f"Nothing to log yet: {error}")
    except (LiveDataError, ConnectionError, RuntimeError) as error:
        show_on_github(f"The tracked signals weren't logged: {error}")
        sys.exit(f"STOPPED: {error}")


if __name__ == "__main__":
    main()
