"""Save what each projected player really did, for the Track record page.

These are public stats: no prop line, price or key is used, saved or printed. Every run
saves the numbers again, so late stat corrections count. It runs after the projections are
logged and can't change them.

Run from the project folder:
    python -m scripts.save_prop_results
    python -m scripts.save_prop_results --dry-run    (shows counts, saves nothing)
"""

import json
import sys

import nflreadpy as nfl
import pandas as pd
from nflreadpy.config import update_config

from scripts.predict_live import commit_and_push, show_on_github
from src.lines import find_finished
from src.live import standard_team_codes
from src.live_props import PROPS_LOG
from src.prop_new_live import NEW_FIRST_DAY, NEW_LOG, NEW_RESULTS
from src.prop_record import FIRST_DAY, RESULTS, find_results, games_to_grade, merge_results


def run(dry_run):
    save_results(PROPS_LOG, RESULTS, FIRST_DAY, dry_run)


def run_new(dry_run):
    """The same for the stage 19 stats, in their own file."""
    if NEW_LOG.exists():
        save_results(NEW_LOG, NEW_RESULTS, NEW_FIRST_DAY, dry_run)


def save_results(log_path, results_path, first_day, dry_run):
    update_config(cache_mode="off")
    log = games_to_grade(pd.read_csv(log_path), first_day)
    seasons = [int(season) for season in sorted(log["season"].unique())]
    if not seasons:
        print("No projections to check.")
        return
    schedule = nfl.load_schedules(seasons).to_pandas()
    final = set(find_finished(schedule)) & set(log["game_id"])
    if not final:
        print("No projected game has finished yet.")
        return
    results = find_results(
        log,
        final,
        standard_team_codes(nfl.load_player_stats(seasons).to_pandas()),
        standard_team_codes(nfl.load_snap_counts(seasons).to_pandas()),
        nfl.load_players().to_pandas(),
    )
    print(f"{len(final)} projected games are final, and {len(results)} have all their stats.")
    before = results_path.read_text() if results_path.exists() else "{}"
    after = json.dumps(merge_results(json.loads(before), results), indent=1) + "\n"
    if dry_run or not results or after == before:
        print("Nothing was saved.")
        return
    results_path.write_text(after)
    commit_and_push("Update player results", log=results_path)
    print(f"Saved to {results_path}.")


def main():
    options = sys.argv[1:]
    if set(options) - {"--dry-run"}:
        sys.exit("The only option is --dry-run")
    failed = False
    for save in [run, run_new]:  # a problem with one doesn't stop the other
        try:
            save("--dry-run" in options)
        except Exception as error:  # the projections are already logged
            problem = f"Player results weren't saved: {type(error).__name__}: {error}"
            print(f"PROBLEM: {problem}")
            show_on_github(problem)
            failed = True
    if failed:
        sys.exit(1)


if __name__ == "__main__":
    main()
