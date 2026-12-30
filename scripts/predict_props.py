"""Project this week's players, and log it on GitHub before kickoff.

It runs after the win predictions, and uses their QBs, margins and totals. It can't
change them. Nothing is scored, and no prop line is used. The reasons behind the
projections are saved last, so a problem with them can't affect the log.

Run from the project folder:
    python -m scripts.predict_props
    python -m scripts.predict_props --dry-run    (shows counts, saves nothing)
"""

import json
import sys
from pathlib import Path

import nflreadpy as nfl
import pandas as pd
from nflreadpy.config import update_config

from scripts.compare_prop_totals import FROZEN as POINTS
from scripts.freeze_back_role import FROZEN as STAGE23
from scripts.freeze_prop_experience import FROZEN as STAGE16
from scripts.freeze_prop_role import FROZEN as STAGE17
from scripts.freeze_prop_volume import FROZEN as STAGE14
from scripts.freeze_props import FROZEN as MODELS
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
from scripts.save_forecasts import show_warning
from scripts.save_last_run import LAST_RUN, read_json
from src.adjustments import Adjustments, find_versions, multiply
from src.corners import BOOST, UNBOOSTED_LOG, find_corner_snaps, find_missing_corners
from src.forecasts import FORECAST_LOG
from src.live import (
    LiveDataError,
    NothingToLogYet,
    check_age,
    check_rosters_are_out,
    format_utc,
    keep_finished_games,
    split_games,
    standard_team_codes,
)
from src.live_props import (
    EXPANDED,
    MAIN,
    OLD_LOG,
    PROPS_LOG,
    TOTAL_LOG,
    build_live_tables,
    make_player_rows,
    make_total_rows,
    project_players,
    project_totals,
    usual_rates,
)
from src.live_scores import SCORE_LOG, scores_that_count
from src.live_signals import latest_winds, pick_games
from src.player_overrides import load_set_by_hand, set_statuses
from src.players import combine_statuses
from src.prop_back_role import add_back_scores
from src.prop_models import MARKETS, expanded_group, main_group, project
from src.prop_reasons import DETAILS, add_games, explain_players, ordinary_values
from src.prop_role import add_role_scores, combine_roles, load_injured, load_rosters
from src.prop_volume import find_snap_shares, find_young, latest_records
from src.props import (
    FIRST_HISTORY_SEASON,
    FIRST_SNAP_SEASON,
    clean_player_games,
    pick_dated_charts,
    summarize_teams,
)
from src.thin_history import HIDDEN_LOG, THIN, find_choices, make_choice_rows
from src.top_receiver import TOP_RECEIVER, UNADJUSTED_LOG, find_top_receivers_out


PROPS_RUN = Path("predictions/props_run.json")
NEWER = [STAGE14, STAGE16, STAGE17, STAGE23]  # each one replaces what came before it, for the stats it has


def load_players_and_stats(season):
    """Return (stats, snap counts, the player list)."""
    stats = nfl.load_player_stats(list(range(FIRST_HISTORY_SEASON, season + 1))).to_pandas()
    snaps = nfl.load_snap_counts(list(range(FIRST_SNAP_SEASON, season + 1))).to_pandas()
    return stats, snaps, nfl.load_players().to_pandas()


def load_statuses(season, week, upcoming, now):
    """Return who is out this week, from rosters, the injury report and the hand-set file."""
    return load_statuses_and_hand(season, week, upcoming, now)[0]


def load_statuses_and_hand(season, week, upcoming, now):
    """Return (who is out this week, {team: the players set by hand})."""
    injuries = nfl.load_injuries([season])
    check_age("injury", updated_at(injuries), now)
    injuries = standard_team_codes(injuries.to_pandas())
    if "date_modified" not in injuries:  # missing since 2025
        injuries["date_modified"] = pd.NaT
    roster = nfl.load_rosters_weekly([season])
    check_age("roster", updated_at(roster), now)
    roster = standard_team_codes(roster.to_pandas())
    roster = roster[roster["week"] == week]
    check_rosters_are_out(upcoming, upcoming, roster, now)
    statuses = combine_statuses(roster, injuries[injuries["week"] == week], upcoming)
    # The picks already warned about any mistakes in this file.
    by_hand, _ = load_set_by_hand(season, week, upcoming, set(roster["team"]), roster)
    return set_statuses(statuses, by_hand, season, week), by_hand


def find_injured_lately(season):
    """Return who play-by-play names as injured. A problem only shows a warning."""
    try:
        seasons = [season - 1, season]
        return load_injured(seasons, load_rosters(seasons))
    except Exception as error:  # the score still works. It just counts those games as usual
        show_warning(f"Players who left injured weren't found: {type(error).__name__}: {error}")
        return set()


def find_missing(snaps, players, games, upcoming, statuses):
    """Return each team's missing starting corners. A problem only leaves out the boost."""
    try:
        season = int(upcoming["season"].iloc[0])
        rosters = nfl.load_rosters_weekly([season]).to_pandas()
        corner_snaps = find_corner_snaps(snaps[snaps["season"] == season], rosters, players)
        missing = find_missing_corners(games, corner_snaps, statuses, set(upcoming["game_id"]))
        for (game, team), out in missing.items():
            print(f"{game}: {team} is missing {len(out)} starting cornerbacks.")
        return missing
    except Exception as error:  # the projections still work without it
        show_warning(f"The missing cornerbacks boost wasn't used: {type(error).__name__}: {error}")
        return {}


def find_top_out(player_games, games, upcoming, statuses):
    """Return the top receivers who have just gone out. A problem only leaves out the adjustment."""
    try:
        found = find_top_receivers_out(games, player_games, statuses, set(upcoming["game_id"]))
        for game, team in found:
            print(f"{game}: {team} has just lost its top receiver.")
        return found
    except Exception as error:  # the projections still work without it
        show_warning(f"The top receiver adjustment wasn't used: {type(error).__name__}: {error}")
        return {}


def save_background(path, projected, wanted, names, upcoming, versions, commit, now, dry_run):
    """Keep logging a number without an adjustment, for the `wanted` players. A problem only warns."""
    try:
        rows = make_player_rows(
            projected[wanted], names, read(path), upcoming, versions, commit, now
        )
        save(path, rows, "Log player projections without an adjustment, in the background", dry_run)
    except Exception as error:  # the projections in use are already logged
        show_warning(f"{path.name} wasn't updated: {type(error).__name__}: {error}")


def save_choices(tables, models, names, upcoming, commit, now, dry_run):
    """Save whose number says "Not enough history". A problem only warns, and hides nobody new."""
    try:
        settings = json.loads(THIN.read_text())
        if not settings["in_use"]:
            return
        choices = find_choices(tables, models, settings)
        rows = make_choice_rows(choices, names, read(HIDDEN_LOG), upcoming, settings, commit, now)
        print(f"{choices['hidden'].sum()} of {len(choices)} expanded role receivers don't have enough history.")
        save(HIDDEN_LOG, rows, "Log who has too little history to show", dry_run)
    except Exception as error:
        show_warning(f"{HIDDEN_LOG.name} wasn't updated: {type(error).__name__}: {error}")


def save_reasons(tables, models, player_games, finished, upcoming, dry_run, adjustments=Adjustments()):
    """Save what drives each projection, for the pages. A problem only shows a warning."""
    try:
        season, week = int(upcoming["season"].iloc[0]), int(upcoming["week"].iloc[0])
        ordinary = ordinary_values(summarize_teams(player_games), finished, season)
        found = explain_players(tables, models, ordinary, adjustments)
        found = {game: found[game] for game in upcoming["game_id"] if game in found}
        before = DETAILS.read_text() if DETAILS.exists() else "{}"
        after = add_games(json.loads(before), found)
        count = sum(len(players) for game in found.values() for players in game.values())
        print(f"Reasons found for {count} projections.")
        if dry_run or after == before:
            return
        DETAILS.write_text(after)
        commit_and_push(f"Save what drives the week {week} projections", log=DETAILS)
    except Exception as error:  # whatever went wrong, the projections are already logged
        show_warning(f"What drives the projections wasn't saved: {type(error).__name__}: {error}")


def hand_over_for_stars(tables, models, adjustments, player_games, stats, finished, names):
    """Keep what the star ratings need, for a later step. It holds no line. A problem only warns.

    The star code is only loaded here, so even a broken file in it can't stop the projections.
    """
    try:
        from src.star_ranges import STAT, describe_past
        from src.stars import hand_over, make_inputs

        past = describe_past(player_games, stats, dict(zip(finished["game_id"], finished["kickoff"])))
        parts = []
        for market in MARKETS:
            if market.name not in models:
                continue
            model = models[market.name]
            rows = tables[model["share_weight"]]
            rows = rows[main_group(rows, market) | expanded_group(rows, market)]
            is_main = main_group(rows, market)
            rows = rows.join(project(rows, market, model)).assign(group=is_main.map({True: MAIN, False: EXPANDED}))
            times = multiply(adjustments.find(rows, market.name, is_main))
            parts.append(make_inputs(rows, STAT[market.name], past, names, times))
        hand_over("main", parts, utc_now())
    except Exception as error:  # the projections are already logged
        show_warning(f"The star ratings won't be updated: {type(error).__name__}: {error}")


def pick_versions(models, newer):
    """Return the models in use, the version of each, and the same for what each one replaced.

    `newer` lists the later frozen files, oldest first. Only the last replaced one is kept.
    """
    shown = dict(models["with_lines"])
    versions = dict.fromkeys(shown, models["version"])
    old_models, old_versions = {}, {}
    for file in newer:
        for market, model in file["models"].items():
            old_models[market], old_versions[market] = shown[market], versions[market]
            shown[market], versions[market] = model, file["version"]
    return shown, versions, old_models, old_versions


def save_old_version(tables, models, usual, names, upcoming, versions, commit, now, dry_run):
    """Keep logging the version each stat used before. A problem only shows a warning."""
    try:
        projected = project_players(tables, models, usual)
        rows = make_player_rows(projected, names, read(OLD_LOG), upcoming, versions, commit, now)
        save(OLD_LOG, rows, "Log the replaced player projections in the background", dry_run)
    except Exception as error:  # the projections in use are already logged
        show_warning(f"The replaced projections weren't logged: {type(error).__name__}: {error}")


def save_props_run():
    """Record which picks these projections go with, so the website knows a run is done."""
    try:
        times = {
            "finished_at_utc": format_utc(utc_now()),
            "picks_finished_at_utc": read_json(LAST_RUN).get("finished_at_utc"),
        }
        PROPS_RUN.write_text(json.dumps(times, indent=1) + "\n")
        commit_and_push("Record the props update", log=PROPS_RUN)
    except Exception as error:  # the projections are already logged
        show_warning(f"The props update time wasn't saved: {type(error).__name__}: {error}")


def run(dry_run):
    """Log the projections. Returns the problems that didn't stop the run."""
    if not dry_run:
        check_code_is_committed()
    update_config(cache_mode="off")
    newer = [json.loads(path.read_text()) for path in NEWER]
    models, points = json.loads(MODELS.read_text()), json.loads(POINTS.read_text())
    now = utc_now()
    games, updated = load_schedule()
    check_age("schedule", updated, now)
    games = games[games["season"] >= FIRST_HISTORY_SEASON]
    started, week_games = split_games(games, now)
    upcoming = pick_games(pd.read_csv(LOG), week_games, now + AUTO_MARGIN)
    scores = scores_that_count(pd.read_csv(SCORE_LOG))
    problems = []
    without = sorted(set(week_games["game_id"]) & set(upcoming["game_id"]) - set(scores))
    if without:
        problems.append(f"No logged margin and total for {', '.join(without)}")
    upcoming = upcoming[upcoming["game_id"].isin(scores)].reset_index(drop=True)
    if upcoming.empty:
        raise NothingToLogYet("This week has no logged picks for games still to come.")
    season, week = int(upcoming["season"].iloc[0]), int(upcoming["week"].iloc[0])

    stats, snaps, players = load_players_and_stats(season)
    finished = keep_finished_games(
        started, upcoming, stats.rename(columns={"team": "posteam"}), standard_team_codes(snaps)
    )
    player_games = clean_player_games(stats, snaps, players)
    this_season = pd.concat([finished[finished["season"] == season], upcoming])
    depth = nfl.load_depth_charts([season])
    check_age("depth chart", updated_at(depth), now)
    forecasts = read(FORECAST_LOG)
    all_models = [*models["with_lines"].values(), *models["without_lines"].values()]
    statuses, by_hand = load_statuses_and_hand(season, week, upcoming, now)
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
        weights=sorted({model["share_weight"] for model in all_models}),
    )
    records = latest_records(finished, player_games, find_snap_shares(snaps, players))
    rookies = players.dropna(subset=["gsis_id"]).drop_duplicates("gsis_id")
    rookies = rookies.set_index("gsis_id")["rookie_season"]
    tables = {
        weight: table.join(records, on="player_id").assign(young=find_young(table, rookies))
        for weight, table in tables.items()
    }
    roles = combine_roles(player_games, stats, snaps, players, find_injured_lately(season))
    roles = roles[roles["game_id"].isin(finished["game_id"])]
    both = pd.concat([finished, upcoming], ignore_index=True)
    tables = add_role_scores(tables, both, roles, json.loads(STAGE17.read_text())["role_score"])
    tables = add_back_scores(tables, both, roles, json.loads(STAGE23.read_text())["back_score"])
    hand_set = {player for players in by_hand.values() for player in players}
    tables = {w: t.assign(set_by_hand=t["player_id"].isin(hand_set)) for w, t in tables.items()}
    shown, versions, replaced, old_versions = pick_versions(models, newer)
    usual = usual_rates(player_games, finished, season)
    adjustments = Adjustments(
        json.loads(BOOST.read_text()), find_missing(snaps, players, both, upcoming, statuses),
        json.loads(TOP_RECEIVER.read_text()), find_top_out(player_games, both, upcoming, statuses),
    )  # fmt: skip
    plain = project_players(tables, shown, usual)
    projected = project_players(tables, shown, usual, adjustments)
    shares = adjustments.find_all(projected, MAIN)
    projected["own_version"] = find_versions(shares)
    # The same players without the cornerbacks boost. They may still have the other adjustment.
    unboosted = project_players(tables, shown, usual, adjustments.without_corners())
    unboosted["own_version"] = find_versions(shares.assign(corners=0.0))
    has_boost, has_top_out = shares["corners"] != 0, shares["top_out"] != 0
    totals = project_totals(tables, models["without_lines"], points["points"], finished, upcoming)

    now = utc_now()  # the downloads took a while, so check kickoff again
    upcoming = upcoming[upcoming["kickoff_utc"] > now + AUTO_MARGIN]
    if upcoming.empty:
        raise NothingToLogYet("Every game has kicked off, or is about to.")
    commit = git("rev-parse", "HEAD").strip()
    names = dict(zip(players["gsis_id"], players["display_name"]))
    rows = make_player_rows(
        projected, names, read(PROPS_LOG), upcoming, versions, commit, now
    )
    total_rows = make_total_rows(
        totals, scores, read(TOTAL_LOG), upcoming, points["version"], commit, now
    )
    counts = projected.groupby(["market", "group"]).size()
    print(f"{len(projected)} projections for {projected['game_id'].nunique()} games:")
    print(counts.to_string())
    print(f"{has_boost.sum()} have the missing cornerbacks boost, and {has_top_out.sum()} the top receiver adjustment.")
    print(f"{len(rows)} projections and {len(total_rows)} totals are new or changed.")
    # First, so a number that should be hidden never shows for a moment.
    save_choices(tables, shown, names, upcoming, commit, now, dry_run)
    save(PROPS_LOG, rows, f"Log player projections for week {week} ({len(rows)} rows)", dry_run)
    save(TOTAL_LOG, total_rows, f"Log player-based totals for week {week}", dry_run)
    for path, numbers, wanted in [(UNBOOSTED_LOG, unboosted, has_boost), (UNADJUSTED_LOG, plain, has_top_out)]:
        save_background(path, numbers, wanted, names, upcoming, versions, commit, now, dry_run)
    save_reasons(tables, shown, player_games, finished, upcoming, dry_run, adjustments)
    save_old_version(
        tables, replaced, usual, names, upcoming, old_versions, commit, now, dry_run
    )
    hand_over_for_stars(tables, shown, adjustments, player_games, stats, finished, names)  # after everything is saved
    return problems


def main():
    options = sys.argv[1:]
    if set(options) - {"--dry-run"}:
        sys.exit("The only option is --dry-run")
    dry_run, problems = "--dry-run" in options, []
    try:
        problems = run(dry_run)
    except NothingToLogYet as error:
        print(f"Nothing to log yet: {error}")
    except (LiveDataError, ConnectionError, RuntimeError) as error:
        problems = [f"The player projections weren't logged: {error}"]
    for problem in problems:
        print(f"PROBLEM: {problem}")
        show_on_github(problem)
    if problems:
        sys.exit(1)
    if not dry_run:
        save_props_run()


if __name__ == "__main__":
    main()
