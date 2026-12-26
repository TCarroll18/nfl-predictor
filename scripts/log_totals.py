"""Log the total we show, after the picks and the forecasts are saved.

It adds the frozen stage 12 adjustment to the stage 8 total and logs that, then adds the stage 18
one for missing players and logs that too. It never changes a pick, a margin or the score log, and
no betting line is used.

Run from the project folder:
    python -m scripts.log_totals
    python -m scripts.log_totals --dry-run    (shows everything, saves nothing)
"""

import json
import sys

import nflreadpy as nfl
import pandas as pd
from nflreadpy.config import update_config

from scripts.freeze_stage12 import FROZEN
from scripts.freeze_stage18 import FROZEN as INJURY_FROZEN
from scripts.log_signals import read, save
from scripts.predict_live import (
    AUTO_MARGIN,
    LOG,
    check_code_is_committed,
    git,
    load_schedule,
    show_on_github,
    utc_now,
)
from scripts.predict_props import load_statuses
from scripts.save_rain import RAIN_LOG
from src.epa import PLAY_COLUMNS
from src.forecasts import FORECAST_LOG, find_airport
from src.injury_total import run_missing
from src.inputs import fix_starters
from src.live import LiveDataError, NothingToLogYet, check_age, split_games
from src.live_scores import SCORE_LOG, scores_that_count
from src.live_signals import keep_measured_games, latest_winds, pick_games
from src.live_totals import (
    INJURY_LOG,
    TOTAL_LOG,
    add_weather,
    make_injury_rows,
    make_total_rows,
    totals_that_count,
)
from src.players import load_snaps
from src.qb import (
    FIRST_HISTORY_SEASON,
    QB_PLAY_COLUMNS,
    QbSettings,
    run_qb_ratings,
    summarize_qb_games,
)
from src.signals import find_new_starters
from src.weather_total import QB

SHOWN = ["game_id", "stage8_total", "wind_points", "rain_points", "qb_points", "total", "new_qb", "weather"]
INJURY_SHOWN = ["game_id", "previous_total", "missing_offense", "missing_defense", "offense_points", "defense_points", "total"]


def load_qb_history(season):
    columns = list(dict.fromkeys(QB_PLAY_COLUMNS + PLAY_COLUMNS))
    return pd.concat(
        [nfl.load_pbp([year]).select(columns).to_pandas()
         for year in range(FIRST_HISTORY_SEASON, season + 1)],
        ignore_index=True,
    )  # fmt: skip


def add_qbs(finished, upcoming, plays):
    """Add both starters' changes, and whether either is new, with the frozen settings."""
    live = json.loads((FROZEN.parent / "live_settings.json").read_text())["default"]
    games = pd.concat([finished, upcoming], ignore_index=True)
    rated, _ = run_qb_ratings(
        games, summarize_qb_games(plays), live["qb_starting_value"], QbSettings(**live["qb"])
    )
    rated = rated.assign(
        **{QB: rated["home_qb_change"] + rated["away_qb_change"]}, new_qb=find_new_starters(games)
    )
    return rated.tail(len(upcoming)).reset_index(drop=True)


def add_missing_players(finished, upcoming, snaps, statuses):
    """Add how many players each upcoming game is newly missing, on offense and on defense."""
    # A game whose snap counts aren't out can't say who played, so it is skipped.
    has_snaps = finished["game_id"].isin(snaps["game_id"])
    games = pd.concat([finished[has_snaps], upcoming], ignore_index=True)
    return upcoming.join(run_missing(games, snaps, statuses), on="game_id")


def log_injury_totals(started, upcoming, new_rows, dry_run):
    """Log the stage 18 total for each game, from the stage 12 one just logged."""
    frozen = json.loads(INJURY_FROZEN.read_text())
    if not frozen["in_use"]:
        return
    season, week = (int(upcoming[name].iloc[0]) for name in ["season", "week"])
    statuses = load_statuses(season, week, upcoming, utc_now())
    # Two seasons hold more than the 16 games it looks back.
    finished = started[(started["season"] >= season - 1) & started["home_score"].notna()]
    upcoming = add_missing_players(finished, upcoming, load_snaps([season - 1, season]), statuses)

    now = utc_now()
    upcoming = upcoming[upcoming["kickoff_utc"] > now + AUTO_MARGIN]
    logs = [log for log in [read(TOTAL_LOG), new_rows] if log is not None and len(log)]
    totals = totals_that_count(pd.concat(logs, ignore_index=True)) if logs else {}
    commit = git("rev-parse", "HEAD").strip()
    rows = make_injury_rows(upcoming, totals, frozen, read(INJURY_LOG), commit, now)
    print(f"{len(rows)} injury-adjusted totals are new or changed.")
    if len(rows):
        print(rows[INJURY_SHOWN].round(1).to_string(index=False))
    save(INJURY_LOG, rows, f"Log injury-adjusted totals ({len(rows)} games)", dry_run)


def latest_rain(log):
    """Return {game: (chance, kind)} from the last forecast saved for each game."""
    if log is None:
        return {}
    last = log.groupby("game_id").tail(1)
    return dict(zip(last["game_id"], zip(last["chance"], last["kind"])))


def run(dry_run):
    if not dry_run:
        check_code_is_committed()
    update_config(cache_mode="off")
    frozen, now = json.loads(FROZEN.read_text()), utc_now()
    games, updated = load_schedule()
    check_age("schedule", updated, now)
    games = games[games["season"] >= FIRST_HISTORY_SEASON]
    started, upcoming = split_games(games, now)
    upcoming = pick_games(pd.read_csv(LOG), upcoming, now + AUTO_MARGIN)
    if upcoming.empty:
        raise NothingToLogYet("This week has no logged picks for games still to come.")
    season = int(upcoming["season"].iloc[0])
    plays = load_qb_history(season)
    finished = fix_starters(keep_measured_games(started, upcoming, plays), plays)
    upcoming = add_qbs(finished, upcoming, plays)

    details = nfl.load_schedules([season]).to_pandas().set_index("game_id")
    places = upcoming[["game_id"]].join(details[["roof", "stadium", "stadium_id"]], on="game_id")
    upcoming["airport"] = [find_airport(game) for game in places.to_dict("records")]
    winds = read(FORECAST_LOG)
    upcoming = add_weather(
        upcoming, {} if winds is None else latest_winds(winds), latest_rain(read(RAIN_LOG))
    )

    now = utc_now()  # the downloads took a while, so check kickoff again
    upcoming = upcoming[upcoming["kickoff_utc"] > now + AUTO_MARGIN]
    scores = scores_that_count(pd.read_csv(SCORE_LOG))
    commit = git("rev-parse", "HEAD").strip()
    rows = make_total_rows(upcoming, scores, frozen, read(TOTAL_LOG), commit, now)
    print(f"{len(rows)} totals are new or changed.")
    if len(rows):
        print(rows[SHOWN].round(1).to_string(index=False))
    save(TOTAL_LOG, rows, f"Log totals ({len(rows)} games)", dry_run)
    if len(upcoming):
        log_injury_totals(started, upcoming, rows if dry_run else None, dry_run)
    without = sorted(set(upcoming["game_id"]) - set(scores))
    if without:
        raise LiveDataError(f"No stage 8 total for {', '.join(without)}")


def main():
    options = sys.argv[1:]
    if set(options) - {"--dry-run"}:
        sys.exit("The only option is --dry-run")
    try:
        run("--dry-run" in options)
    except NothingToLogYet as error:
        print(f"Nothing to log yet: {error}")
    except (LiveDataError, ConnectionError, RuntimeError) as error:
        show_on_github(f"The totals weren't all logged: {error}")
        sys.exit(f"STOPPED: {error}")


if __name__ == "__main__":
    main()
