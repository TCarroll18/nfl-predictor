"""Project RB receptions, RB receiving yards and QB rushing yards, and log them before kickoff.

It runs after the main player projections, in its own step with its own files, so it can't change
or stop them. It uses the QBs, margins and totals already logged. No prop line is used.

Run from the project folder:
    python -m scripts.predict_new_props
    python -m scripts.predict_new_props --dry-run    (shows counts, saves nothing)
"""

import json
import sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import nflreadpy as nfl
import pandas as pd
from nflreadpy.config import update_config

from scripts.freeze_new_props import FROZEN
from scripts.log_signals import read, save
from scripts.predict_live import (
    AUTO_MARGIN,
    LOG,
    check_code_is_committed,
    commit_and_push,
    git,
    load_schedule,
    show_on_github,
    updated_at,
    utc_now,
)
from scripts.predict_props import load_players_and_stats, load_statuses_and_hand
from scripts.save_forecasts import show_warning
from src.forecasts import FORECAST_LOG
from src.live import (
    LiveDataError,
    NothingToLogYet,
    check_age,
    keep_finished_games,
    split_games,
    standard_team_codes,
)
from src.live_props import build_live_tables, make_player_rows, usual_rates
from src.live_scores import SCORE_LOG, scores_that_count
from src.live_signals import latest_winds, pick_games
from src.picks import picks_for_week
from src.prop_new import RUN_COLUMNS, list_starts, project_upcoming, split_runs
from src.prop_new_live import (
    NEW_DETAILS,
    NEW_LOG,
    explain_new,
    make_log_rows,
    ordinary_for_new,
)
from src.prop_reasons import add_games
from src.prop_volume import find_snap_shares
from src.props import (
    FIRST_HISTORY_SEASON,
    clean_player_games,
    find_starting_qbs,
    pick_dated_charts,
    summarize_teams,
)

PLAY_COLUMNS = list(dict.fromkeys([*RUN_COLUMNS, "pass", "passer_id"]))
DOWNLOADS = 4  # seasons of plays at once


def load_plays(seasons):
    """Every play since 2012, with only the columns for runs and starting QBs."""
    with ThreadPoolExecutor(max_workers=DOWNLOADS) as pool:
        parts = pool.map(lambda s: nfl.load_pbp([s]).select(PLAY_COLUMNS).to_pandas(), seasons)
        return pd.concat(parts, ignore_index=True)


def find_unconfirmed(log, season, week, now):
    """The (game, team) pairs whose QB is in doubt. They get no QB rushing projection."""
    teams = json.loads(Path("outputs/teams.json").read_text())
    picks = picks_for_week(log, season, week, teams, {}, {}, now)
    return {(p.game_id, side.code) for p in picks for side in [p.away, p.home] if side.qb_uncertain}


def save_reasons(found, ordinary, by_hand, upcoming, week, dry_run):
    """Save what drives each one, for the pages. A problem only shows a warning."""
    try:
        reasons = explain_new(found, ordinary, by_hand)
        reasons = {game: reasons[game] for game in upcoming["game_id"] if game in reasons}
        before = NEW_DETAILS.read_text() if NEW_DETAILS.exists() else "{}"
        after = add_games(json.loads(before), reasons)
        count = sum(len(players) for game in reasons.values() for players in game.values())
        print(f"Reasons found for {count} projections.")
        if dry_run or after == before:
            return
        NEW_DETAILS.write_text(after)
        commit_and_push(f"Save what drives the newer week {week} projections", log=NEW_DETAILS)
    except Exception as error:  # the projections are already logged
        show_warning(f"What drives the newer projections wasn't saved: {type(error).__name__}: {error}")


def hand_over_for_stars(found, week):
    """Keep what the star ratings need, for the next step. It holds no line. A problem only warns.

    The star code is only loaded here, so even a broken file in it can't stop the projections.
    """
    try:
        from src.star_ranges import STAT, describe_past
        from src.stars import hand_over, make_inputs

        past = describe_past(*week["past"])
        parts = [make_inputs(rows, STAT[stat.name], past, week["names"]) for stat, _, rows in found]
        hand_over("new", parts, utc_now())
    except Exception as error:  # the projections are already logged
        show_warning(f"The newer stats won't get star ratings: {type(error).__name__}: {error}")


def project_week(now):
    """Return ([(stat, model, rows)], and everything else needed to log and explain them)."""
    models = json.loads(FROZEN.read_text())
    log, scores = pd.read_csv(LOG), scores_that_count(pd.read_csv(SCORE_LOG))
    games, updated = load_schedule()
    check_age("schedule", updated, now)
    games = games[games["season"] >= FIRST_HISTORY_SEASON]
    started, week_games = split_games(games, now)
    upcoming = pick_games(log, week_games, now + AUTO_MARGIN)
    upcoming = upcoming[upcoming["game_id"].isin(scores)].reset_index(drop=True)
    if upcoming.empty:
        raise NothingToLogYet("This week has no logged picks for games still to come.")
    season, week = int(upcoming["season"].iloc[0]), int(upcoming["week"].iloc[0])

    stats, snaps, players = load_players_and_stats(season)
    plays = load_plays(range(FIRST_HISTORY_SEASON, season + 1))
    finished = keep_finished_games(started, upcoming, plays, standard_team_codes(snaps))
    player_games = clean_player_games(stats, snaps, players)
    depth = nfl.load_depth_charts([season])
    check_age("depth chart", updated_at(depth), now)
    statuses, by_hand = load_statuses_and_hand(season, week, upcoming, now)
    forecasts = read(FORECAST_LOG)
    this_season = pd.concat([finished[finished["season"] == season], upcoming])
    tables = build_live_tables(
        finished,
        upcoming,
        player_games,
        statuses=statuses,
        charts=pick_dated_charts(depth.to_pandas(), this_season),
        qbs={
            (game["game_id"], game[f"{side}_team"]): game[f"{side}_qb_id"]
            for game in upcoming.to_dict("records")
            for side in ["home", "away"]
        },
        lines={game: (row["home_margin"], row["total"]) for game, row in scores.items()},
        wind={} if forecasts is None else latest_winds(forecasts),
        weights=sorted({model["share_weight"] for model in models["models"].values()}),
    )
    qb_ids = set(players[players["position"] == "QB"]["gsis_id"])
    starts = list_starts(finished, find_starting_qbs(plays, qb_ids), split_runs(plays))
    found = project_upcoming(
        tables,
        models["models"],
        pd.concat([finished, upcoming], ignore_index=True),
        upcoming,
        find_snap_shares(snaps, players),
        starts,
        find_unconfirmed(log, season, week, now),
    )
    return found, {
        "ordinary": ordinary_for_new(summarize_teams(player_games), starts, finished, season),
        "usual": usual_rates(player_games, finished, season),
        "names": dict(zip(players["gsis_id"], players["display_name"])),
        "versions": dict.fromkeys(models["models"], models["version"]),
        "by_hand": {player for team in by_hand.values() for player in team},
        "upcoming": upcoming,
        "week": week,
        "past": (player_games, stats, dict(zip(finished["game_id"], finished["kickoff"]))),
    }


def run(dry_run):
    if not dry_run:
        check_code_is_committed()
    update_config(cache_mode="off")
    found, week = project_week(utc_now())
    if not found:
        raise NothingToLogYet("Nobody qualifies.")
    projected = make_log_rows(found, week["ordinary"], week["usual"])
    now = utc_now()  # the downloads took a while, so check kickoff again
    upcoming = week["upcoming"]
    upcoming = upcoming[upcoming["kickoff_utc"] > now + AUTO_MARGIN]
    if upcoming.empty:
        raise NothingToLogYet("Every game has kicked off, or is about to.")
    rows = make_player_rows(
        projected, week["names"], read(NEW_LOG), upcoming, week["versions"],
        git("rev-parse", "HEAD").strip(), now,
    )  # fmt: skip
    print(projected.groupby(["market", "group"]).size().to_string())
    print(f"{len(rows)} newer projections are new or changed.")
    message = f"Log newer player projections for week {week['week']} ({len(rows)} rows)"
    save(NEW_LOG, rows, message, dry_run)
    save_reasons(found, week["ordinary"], week["by_hand"], upcoming, week["week"], dry_run)
    hand_over_for_stars(found, week)


def main():
    options = sys.argv[1:]
    if set(options) - {"--dry-run"}:
        sys.exit("The only option is --dry-run")
    try:
        run("--dry-run" in options)
    except NothingToLogYet as error:
        print(f"Nothing to log yet: {error}")
    except (LiveDataError, ConnectionError, RuntimeError) as error:
        problem = f"The newer player projections weren't logged: {error}"
        print(f"PROBLEM: {problem}")
        show_on_github(problem)
        sys.exit(1)


if __name__ == "__main__":
    main()
