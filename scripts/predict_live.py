"""Predict this week's games, then log the predictions on GitHub before kickoff.

Once they are on GitHub, it also saves the reasons behind them, then logs the
predicted margins, totals and scores in a separate file.

It downloads fresh data, applies the corrections in qb_overrides.csv, shows you
every assumed starting QB, and saves nothing until you confirm them. With --auto
it asks nothing: doubtful QBs are logged, and marked "QB unconfirmed" on the
dashboard. It never calculates or shows accuracy.

Run from the project folder:
    python -m scripts.predict_live
    python -m scripts.predict_live --dry-run    (shows everything, saves nothing)
    python -m scripts.predict_live --auto       (no questions, for GitHub Actions)
"""

import json
import os
import subprocess
import sys
from pathlib import Path

import nflreadpy as nfl
import pandas as pd
from nflreadpy.config import update_config

from src.data import clean_games
from src.details import DETAILS, build_details, read_details, save_details
from src.inputs import load_plays
from src.live import (
    FINAL_STATUSES,
    LiveDataError,
    NothingToLogYet,
    SnapsNotOut,
    add_utc_kickoff,
    append_to_log,
    change_qb,
    check_age,
    check_games_are_near,
    check_rosters_are_out,
    first_dropback_starters,
    format_utc,
    gather_qb_news,
    keep_finished_games,
    load_settings,
    make_log_rows,
    pick_qb,
    predict,
    set_qbs,
    split_games,
    standard_team_codes,
    use_play_by_play_starters,
    why_unavailable,
)
from src.live_scores import (
    SCORE_LOG,
    load_frozen,
    make_score_rows,
    predict_live_totals,
)
from src.overrides import OVERRIDES, apply_corrections, check_rows, read_rows
from src.player_overrides import load_set_by_hand, set_statuses
from src.players import FIRST_PLAYER_SEASON, combine_statuses, load_snaps
from src.qb import FIRST_HISTORY_SEASON

LOG = Path("predictions/live_log.csv")
# When this run downloaded the injury and QB data. Git ignores this file:
# save_last_run copies it into last_run.json if the whole run works.
DATA_CHECK = Path("predictions/data_check.json")
SCORE_COLUMNS = ["away_team", "away_points", "home_team", "home_points", "home_margin",
                 "market_spread_line", "total", "market_total_line"]  # fmt: skip
CODE = ["src", "scripts", "outputs", "requirements.txt", OVERRIDES.as_posix()]
# An automatic run skips games this close to kickoff, so its push is also in time.
AUTO_MARGIN = pd.Timedelta(minutes=5)


def utc_now():
    return pd.Timestamp.now(tz="UTC")


# --- Downloading ------------------------------------------------------------


def updated_at(table):
    """Return when nflverse last updated a file, in UTC, or None if unknown."""
    text = nfl.get_metadata(table).get("nflverse_timestamp", "")
    time, _, zone = text.rpartition(" ")  # such as "2026-12-23 13:36:02 EST"
    offset = {"EST": "-05:00", "EDT": "-04:00", "UTC": "+00:00"}.get(zone)
    return None if offset is None else pd.Timestamp(time + offset).tz_convert("UTC")


def load_schedule():
    """Return every game since 2006, played or not, and the file's update time."""
    schedule = nfl.load_schedules(True)
    updated = updated_at(schedule)
    schedule = schedule.to_pandas()
    schedule = schedule[schedule["season"] >= FIRST_HISTORY_SEASON]
    games = add_utc_kickoff(clean_games(schedule, keep_unplayed=True))
    spreads = schedule.set_index("game_id")["spread_line"]
    return games.assign(spread_line=games["game_id"].map(spreads)), updated


def source_times(injury_updated, roster_updated):
    """When nflverse last updated the two files that say who is out."""
    return {
        "injury_updated_at_utc": format_utc(injury_updated),
        "roster_updated_at_utc": format_utc(roster_updated),
    }


def save_data_check(checked, sources, path=DATA_CHECK):
    times = {"data_checked_at_utc": format_utc(checked), **sources}
    path.write_text(json.dumps(times) + "\n")


# --- Git --------------------------------------------------------------------


def git(*arguments, folder="."):
    """Run a Git command and return what it printed."""
    done = subprocess.run(
        ["git", *arguments], cwd=folder, capture_output=True, text=True
    )
    if done.returncode != 0:
        raise RuntimeError(f"git {arguments[0]} failed:\n{done.stderr.strip()}")
    return done.stdout


def check_code_is_committed(folder="."):
    """Each log row names a code version, so that version must be the real one."""
    changes = git("status", "--porcelain", "--", *CODE, folder=folder)
    if changes:
        raise LiveDataError(f"Commit these changes first:\n{changes.rstrip()}")
    if not git("branch", "--show-current", folder=folder).strip():
        raise LiveDataError("Switch to a branch first, so the log can be pushed.")


def check_nothing_newer_on_github(folder="."):
    """Stop if GitHub has commits this copy lacks, because the push would fail."""
    branch = git("branch", "--show-current", folder=folder).strip()
    if not git("ls-remote", "origin", f"refs/heads/{branch}", folder=folder):
        return  # the branch isn't on GitHub yet
    git("fetch", "origin", f"refs/heads/{branch}", folder=folder)
    if git("rev-list", "HEAD..FETCH_HEAD", folder=folder):
        raise LiveDataError("GitHub has newer commits. Run git pull first.")


def check_log_is_untouched(log=LOG, folder="."):
    """Stop if a logged prediction was ever edited or deleted."""
    path = log.as_posix()
    for line in git("log", "--format=", "--numstat", "--", path, folder=folder).splitlines():
        if line and line.split("\t")[1] != "0":
            raise LiveDataError("An earlier commit edited or deleted logged predictions.")

    if not git("ls-tree", "HEAD", "--", path, folder=folder):
        return  # nothing has been committed yet
    committed = git("show", f"HEAD:{path}", folder=folder)
    file = Path(folder) / log
    if not file.exists() or not file.read_text().startswith(committed):
        raise LiveDataError(f"Logged predictions in {path} were edited or deleted.")


def commit_and_push(message, log=LOG, folder="."):
    """Commit only the log, push it, and check that GitHub has it."""
    path = log.as_posix()
    git("add", "--", path, folder=folder)
    git("commit", "-m", message, "--", path, folder=folder)
    branch = git("branch", "--show-current", folder=folder).strip()
    git("push", "origin", f"HEAD:refs/heads/{branch}", folder=folder)
    commit = git("rev-parse", "HEAD", folder=folder).strip()
    remote = git("ls-remote", "origin", f"refs/heads/{branch}", folder=folder)
    if not remote.startswith(commit):
        raise RuntimeError("GitHub doesn't have the new commit.")
    return commit, branch


def save_predictions(week, rows):
    """Add the predictions to the log and push them, before anything else."""
    append_to_log(LOG, rows)
    print(f"\nSaved {len(rows)} predictions to {LOG}.")
    try:
        commit, branch = commit_and_push(f"Log week {week} predictions ({len(rows)} games)")
    except RuntimeError as error:
        sys.exit(
            f"\nNOT ON GITHUB YET. The rows are saved on this computer only.\n{error}\n"
            "Fix the problem and run this again before kickoff."
        )
    print(f"On GitHub: commit {commit[:7]} on {branch}.")


def save_reasons(week, predictions, rows, *data):
    """Save and push the reasons behind predictions that are already on GitHub.

    The dashboard shows these. A problem here never stops the run, because the
    predictions are safe by now and nothing may change them. Returns whether
    everything was saved.
    """
    try:
        details, left_out = build_details(predictions, rows, *data, earlier=read_details())
        save_details(details)
        commit_and_push(f"Save the reasons for week {week}", log=DETAILS)
        print(f"Reasons saved for {len(details)} of {len(rows)} predictions.")
        if left_out:
            print(f"WARNING: no reasons for {', '.join(left_out)}: numbers didn't match.")
        return not left_out
    except Exception as error:  # whatever went wrong, the predictions still stand
        print(
            f"\nWARNING: the reasons weren't fully saved ({type(error).__name__}: {error}).\n"
            "Your predictions are logged and on GitHub, and haven't changed.\n"
            "To try again: python -m scripts.save_live_details"
        )
        return False


def work_out_scores(rows, finished, upcoming, plays):
    """Return the margin, total and score rows for these logged predictions."""
    frozen = load_frozen()
    schedule = nfl.load_schedules(True).to_pandas().set_index("game_id")
    totals = predict_live_totals(
        finished, upcoming, schedule["stadium_id"].to_dict(), plays, frozen
    )
    commit = git("rev-parse", "HEAD").strip()
    lines = schedule["total_line"].to_dict()
    return make_score_rows(rows, totals, lines, frozen, commit, utc_now())


def save_scores(week, rows, finished, upcoming, plays):
    """Log and push the scores, after the win predictions are on GitHub.

    They have their own add-only log. As with the reasons, a problem here never
    stops the run. Returns whether everything was saved.
    """
    try:
        check_log_is_untouched(SCORE_LOG)
        scores = work_out_scores(rows, finished, upcoming, plays)
        if scores.empty:
            raise LiveDataError("every game has kicked off")
        append_to_log(SCORE_LOG, scores)
        commit_and_push(f"Log week {week} scores ({len(scores)} games)", log=SCORE_LOG)
        print(f"Scores logged for {len(scores)} of {len(rows)} predictions.")
        return len(scores) == len(rows)
    except Exception as error:  # whatever went wrong, the predictions still stand
        print(
            f"\nWARNING: the scores weren't fully logged ({type(error).__name__}: {error}).\n"
            "Your win predictions are logged and on GitHub, and haven't changed.\n"
            "To try again before kickoff: python -m scripts.save_live_scores"
        )
        return False


# --- Confirming the QBs -----------------------------------------------------


def show_qbs(picks, names):
    """List every QB, with flagged teams first."""
    print(f"\n{'Team':<5}{'QB':<24}{'Depth chart':<24}{'Schedule':<24}Notes")
    for pick in sorted(picks.values(), key=lambda pick: (not pick.flags, pick.team)):
        qbs = [pick.qb_id, pick.depth_id, pick.schedule_id]
        shown = "".join(f"{names.get(qb, qb or '(none)'):<24}" for qb in qbs)
        notes = pick.reason + "".join(f"; CHECK: {flag}" for flag in pick.flags)
        print(f"{pick.team:<5}{shown}{notes}")


def ask_for_qb(pick, news, options, names):
    """Let the user choose another QB. Returns the old pick if they don't."""
    for number, qb_id in enumerate(options, start=1):
        status = why_unavailable(qb_id, news) or news.reports.get(qb_id)
        note = f" ({status})" if isinstance(status, str) else ""
        print(f"  {number}. {names.get(qb_id, qb_id)}{note}")
    answer = input(f"Number of {pick.team}'s starter: ").strip()
    if not answer.isdigit() or not 1 <= int(answer) <= len(options):
        print("Not changed: that isn't one of the numbers.")
        return pick
    reason = input("Why? ").strip()
    if not reason:
        print("Not changed: a reason is needed for the log.")
        return pick
    return change_qb(pick, options[int(answer) - 1], reason, news, names)


def confirm_qbs(picks, news, options, names):
    """Return the confirmed QBs, or None if the user stops."""
    picks = dict(picks)
    show_qbs(picks, names)
    while True:
        answer = input(
            '\nType a team to change its QB, "yes" to save and push, or "quit" to stop: '
        )
        answer = answer.strip().upper()
        if answer == "QUIT":  # not "no", which is the Saints' team code
            return None
        if answer == "YES":
            empty = [team for team, pick in picks.items() if pick.qb_id is None]
            if not empty:
                return picks
            print(f"Choose a QB for these teams first: {', '.join(empty)}")
        elif answer in picks:
            picks[answer] = ask_for_qb(
                picks[answer], news[answer], options[answer], names
            )
            show_qbs(picks, names)
        else:
            print("Not understood. Nothing has been saved.")


# --- Putting it together ----------------------------------------------------


def run(dry_run, auto=False):
    """Predict and log. Returns the problems that didn't stop the run."""
    settings = load_settings()
    if not dry_run:
        check_code_is_committed()
        check_nothing_newer_on_github()
        check_log_is_untouched()

    print("Downloading fresh data (about a minute)...")
    update_config(cache_mode="off")
    now = utc_now()
    games, schedule_updated = load_schedule()
    check_age("schedule", schedule_updated, now)
    started, upcoming = split_games(games, now)
    check_games_are_near(upcoming, now)
    season, week = int(upcoming["season"].iloc[0]), int(upcoming["week"].iloc[0])
    week_games = games[(games["season"] == season) & (games["week"] == week)]

    # Check the small, quick files before downloading the big ones.
    injuries = nfl.load_injuries(list(range(FIRST_PLAYER_SEASON, season + 1)))
    injury_downloaded = utc_now()
    injury_updated = updated_at(injuries)
    check_age("injury", injury_updated, now)
    injuries = standard_team_codes(injuries.to_pandas())
    depth = nfl.load_depth_charts([season])
    check_age("depth chart", updated_at(depth), now)
    depth = standard_team_codes(depth.to_pandas())
    check_age("depth chart", pd.Timestamp(depth["dt"].max()), now)
    roster = nfl.load_rosters_weekly([season])
    roster_updated = updated_at(roster)
    check_age("roster", roster_updated, now)
    sources = source_times(injury_updated, roster_updated)
    roster = standard_team_codes(roster.to_pandas())
    if not dry_run:
        save_data_check(utc_now(), sources)
    week_roster = roster[roster["week"] == week]
    check_rosters_are_out(week_games, upcoming, week_roster, now)

    players = nfl.load_players().to_pandas().dropna(subset=["gsis_id"])
    names = dict(zip(roster["gsis_id"], roster["full_name"]))
    names |= dict(zip(players["gsis_id"], players["display_name"]))
    qb_ids = set(players[players["position"] == "QB"]["gsis_id"])
    qb_ids |= set(roster[roster["position"] == "QB"]["gsis_id"].dropna())

    plays = load_plays(range(FIRST_HISTORY_SEASON, season + 1))
    snaps = load_snaps(range(2015, season + 1))
    older_rosters = [
        nfl.load_rosters_weekly([year]).to_pandas()
        for year in range(FIRST_PLAYER_SEASON, season)
    ]

    finished = keep_finished_games(started, upcoming, plays, snaps, now)
    starters = first_dropback_starters(plays, qb_ids)
    finished = use_play_by_play_starters(finished, starters, names)
    print(f"Ratings use every game through {finished['game_id'].iloc[-1]}.")

    this_week = injuries[(injuries["season"] == season) & (injuries["week"] == week)]
    news = gather_qb_news(upcoming, finished, depth, this_week, week_roster)
    picks = {team: pick_qb(team, news[team], names) for team in news}
    options = {
        team: list(dict.fromkeys(team_news.depth + [
            qb_id for qb_id in team_news.roster if qb_id in qb_ids
        ]))
        for team, team_news in news.items()
    }
    rows, problems = read_rows()
    week_teams = set(week_games["home_team"]) | set(week_games["away_team"])
    corrections, bad_teams, mistakes = check_rows(
        rows, season, week, week_teams, options, names
    )
    problems += mistakes
    picks = apply_corrections(picks, corrections, bad_teams, news, names)

    has_final = this_week["report_status"].isin(FINAL_STATUSES)
    final_teams = set(this_week[has_final]["team"])
    waiting = sorted(set(news) - final_teams)
    if waiting:
        print(
            f"\nWARNING: no final injury statuses for week {week} yet: "
            f"{', '.join(waiting)}.\nRun this again once they are out. "
            "(A team with nobody hurt also shows up here.)"
        )
    no_line = upcoming[upcoming[["home_moneyline", "away_moneyline"]].isna().any(axis=1)]
    if len(no_line):
        print(f"\nWARNING: no betting line for: {', '.join(no_line['game_id'])}")

    if dry_run or auto:
        show_qbs(picks, names)
        if any(pick.qb_id is None for pick in picks.values()):
            raise LiveDataError("A team has no available QB, so nothing was predicted.")
    else:
        picks = confirm_qbs(picks, news, options, names)
        if picks is None:
            print("Stopped. Nothing was saved.")
            return problems

    upcoming = set_qbs(upcoming, picks, names)
    statuses = combine_statuses(
        pd.concat(older_rosters + [roster]), injuries, pd.concat([finished, upcoming])
    )
    by_hand, warnings = load_set_by_hand(season, week, upcoming, week_teams, week_roster)
    for warning in warnings:
        show_warning(warning)
    print(f"Player statuses set by hand: {sum(len(p) for p in by_hand.values())}")
    statuses = set_statuses(statuses, by_hand, season, week)
    predictions = predict(finished, upcoming, plays, snaps, statuses, settings)

    shown = predictions[["away_team", "home_team"]].assign(
        kickoff_ET=predictions["kickoff"].dt.strftime("%a %b %d %H:%M"),
        away_qb=predictions["away_qb_name"],
        home_qb=predictions["home_qb_name"],
        chosen=predictions["chosen_home_prob"].map("{:.1%}".format),
        default=predictions["default_home_prob"].map("{:.1%}".format),
        challenger=predictions["challenger_home_prob"].map("{:.1%}".format),
    )
    print(f"\nHome win probabilities, week {week}:")
    print(shown.to_string(index=False))
    reason_data = (finished, snaps, statuses, injuries, roster, settings, sources, by_hand)
    if dry_run:
        rows = predictions.assign(logged_at_utc=format_utc(utc_now()))
        try:
            found, _ = build_details(
                predictions, rows, *reason_data, earlier=read_details()
            )
            print(f"\nReasons worked out for {len(found)} of {len(rows)} games.")
        except Exception as error:  # the predictions don't depend on these
            problems.append(f"The reasons failed ({type(error).__name__}: {error}).")
        try:
            rows = rows.assign(kickoff_utc=rows["kickoff_utc"].map(format_utc))
            scores = work_out_scores(rows, finished, upcoming, plays)
            print(f"\nScores worked out for {len(scores)} of {len(rows)} games:")
            print(scores[SCORE_COLUMNS].to_string(index=False))
        except Exception as error:
            problems.append(f"The scores failed ({type(error).__name__}: {error}).")
        print("Dry run: nothing was saved.")
        return problems

    details = {
        "injury_downloaded_at_utc": format_utc(injury_downloaded),
        "injury_file_updated_at_utc": format_utc(injury_updated),
        "line_file_updated_at_utc": format_utc(schedule_updated),
        "code_commit": git("rev-parse", "HEAD").strip(),
    }
    rows = make_log_rows(
        predictions, picks, names, final_teams, details, settings, utc_now(),
        margin=AUTO_MARGIN if auto else pd.Timedelta(0),
    )  # fmt: skip
    if rows.empty:
        raise NothingToLogYet("Every game has kicked off, or is about to.")
    save_predictions(week, rows)
    if not save_reasons(week, predictions, rows, *reason_data):
        problems.append("Predictions were logged, but not all of their reasons.")
    if not save_scores(week, rows, finished, upcoming, plays):
        problems.append("Predictions were logged, but not all of their scores.")
    return problems


def show_on_github(message):
    """On GitHub Actions, put the message at the top of the failed run's page."""
    if os.environ.get("GITHUB_ACTIONS"):
        text = message.replace("%", "%25").replace("\n", "%0A")
        print(f"::error::{text}")


def show_warning(message):
    """Print a warning. On GitHub Actions, it also shows on the run's page. The run goes on."""
    print(f"WARNING: {message}")
    if os.environ.get("GITHUB_ACTIONS"):
        text = message.replace("%", "%25").replace("\n", "%0A")
        print(f"::warning::{text}")


def show_notice(message):
    """On GitHub Actions, put a note on the run's page. The run still counts as a success."""
    if os.environ.get("GITHUB_ACTIONS"):
        print(f"::notice::{message}")


def main():
    options = sys.argv[1:]
    unknown = set(options) - {"--dry-run", "--auto"}
    if unknown:  # a mistyped --dry-run must not turn into a real run
        sys.exit(f"Unknown option: {', '.join(sorted(unknown))}")
    auto = "--auto" in options
    try:
        problems = run("--dry-run" in options, auto)
    except (LiveDataError, ConnectionError, RuntimeError) as error:
        if auto and isinstance(error, NothingToLogYet):
            print(f"\nNothing to log yet: {error}")
            if isinstance(error, SnapsNotOut):
                show_notice(f"No new picks: {error}")
            return
        show_on_github(f"Nothing was logged: {error}")
        sys.exit(f"\nSTOPPED, nothing was saved: {error}")
    for problem in problems:
        print(f"\nPROBLEM: {problem}")
        show_on_github(problem)
    if problems:
        sys.exit("\nThis run finished, but it had the problems above.")


if __name__ == "__main__":
    main()
