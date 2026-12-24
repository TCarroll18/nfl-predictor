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
from src.prop_record import RESULTS, find_results, games_to_grade, merge_results


def run(dry_run):
    update_config(cache_mode="off")
    log = games_to_grade(pd.read_csv(PROPS_LOG))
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
    before = RESULTS.read_text() if RESULTS.exists() else "{}"
    after = json.dumps(merge_results(json.loads(before), results), indent=1) + "\n"
    if dry_run or not results or after == before:
        print("Nothing was saved.")
        return
    RESULTS.write_text(after)
    commit_and_push("Update player results", log=RESULTS)
    print(f"Saved to {RESULTS}.")


def main():
    options = sys.argv[1:]
    if set(options) - {"--dry-run"}:
        sys.exit("The only option is --dry-run")
    try:
        run("--dry-run" in options)
    except Exception as error:  # the projections are already logged
        problem = f"Player results weren't saved: {type(error).__name__}: {error}"
        print(f"PROBLEM: {problem}")
        show_on_github(problem)
        sys.exit(1)


if __name__ == "__main__":
    main()
