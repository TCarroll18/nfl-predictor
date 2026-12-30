"""Rate this week's player props, and save the ratings in the private repo.

It runs after the lines and projections are saved, and uses the inputs those steps left behind. It
asks for no lines and changes no projection. This repo's output is public and a rating could give a
line away, so it only prints how many props it looked at.

GitHub Actions runs it. It needs a copy of the private repo in props-data/:
    python -m scripts.save_stars
    python -m scripts.save_stars --dry-run    (saves nothing)
"""

import json
import sys

import pandas as pd

from scripts.log_signals import read
from scripts.predict_live import (
    AUTO_MARGIN,
    LOG,
    check_log_is_untouched,
    commit_and_push,
    git,
    show_on_github,
    utc_now,
)
from scripts.predict_new_props import find_unconfirmed
from scripts.save_prop_lines import FOLDER, NO_COPY, has_private_repo
from scripts.save_prop_lines import LOG as LINES
from src.live import LiveDataError, append_to_log
from src.prop_new_live import NEW_CUTOFFS, NEW_DETAILS, merge_details
from src.prop_reasons import CUTOFFS, DETAILS, label_matchup, reasons_for
from src.stars import RANGES, STAR_LOG, keep_new, rate_all, read_handed_over
from src.thin_history import HIDDEN_LOG, find_hidden


def read_json(path):
    return json.loads(path.read_text()) if path.exists() else {}


def list_upcoming(log, now):
    """The logged games that haven't kicked off, from the newest logged kickoff times."""
    games = log.groupby("game_id").tail(1)[["game_id", "season", "week", "kickoff_utc"]]
    games = games.assign(kickoff_utc=pd.to_datetime(games["kickoff_utc"], utc=True))
    return games[games["kickoff_utc"] > now + AUTO_MARGIN]


def make_helpers(details, cutoffs):
    """Return (what drives a projection, its matchup label), as the pages work them out."""

    def find_label(row, found):
        return label_matchup(found["opponent_share"], cutoffs[row["market"]]) if found else ""

    return lambda row: reasons_for(details, row), find_label


def run(dry_run):
    now = utc_now()
    inputs = read_handed_over(now)
    if inputs is None:
        print("No projections to rate.")
        return
    if not has_private_repo():
        raise LiveDataError(NO_COPY)
    log = pd.read_csv(LOG)
    upcoming = list_upcoming(log, now)
    if upcoming.empty:
        print("Every game has kicked off.")
        return
    season, week = max(upcoming[["season", "week"]].itertuples(index=False, name=None))
    details = merge_details(read_json(DETAILS), read_json(NEW_DETAILS))
    helpers = make_helpers(details, read_json(CUTOFFS) | read_json(NEW_CUTOFFS))
    commit = git("rev-parse", "HEAD").strip()
    rows = rate_all(
        inputs, read_json(RANGES), read(FOLDER / LINES), *helpers,
        find_unconfirmed(log, season, week, now), find_hidden(read(HIDDEN_LOG)), upcoming, commit, now,
    )  # fmt: skip
    new = keep_new(rows, read(FOLDER / STAR_LOG), upcoming, commit, now)
    print(f"{len(rows)} props looked at.")
    if dry_run or new.empty:
        print("Nothing was saved.")
        return
    check_log_is_untouched(STAR_LOG, FOLDER)
    append_to_log(FOLDER / STAR_LOG, new)
    commit_and_push("Save star ratings", STAR_LOG, FOLDER)
    print("Saved to the private repo.")


def main():
    options = sys.argv[1:]
    if set(options) - {"--dry-run"}:
        sys.exit("The only option is --dry-run")
    try:
        run("--dry-run" in options)
    except Exception as error:  # everything else is already saved. The text could hold a line, so leave it out
        reason = str(error) if isinstance(error, LiveDataError) else type(error).__name__
        problem = f"The star ratings weren't updated: {reason}"
        print(f"PROBLEM: {problem}")
        show_on_github(problem)
        sys.exit(1)


if __name__ == "__main__":
    main()
