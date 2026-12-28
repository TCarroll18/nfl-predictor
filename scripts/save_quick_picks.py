"""Save the quick picks: two short lists made from numbers that are already logged.

It runs last in the props job, after the new lines and projections, so a problem here can't
affect them. It downloads nothing and asks for no lines. This output is public, so it only
prints counts.

Run from the project folder:
    python -m scripts.save_quick_picks
    python -m scripts.save_quick_picks --dry-run    (shows counts, saves nothing)
"""

import json
import sys
from pathlib import Path

import pandas as pd

from scripts.log_signals import read, save
from scripts.predict_live import LOG, check_code_is_committed, git, show_on_github, utc_now
from scripts.save_rain import RAIN_LOG
from src.corners import UNBOOSTED_LOG
from src.forecasts import FORECAST_LOG
from src.live_props import PROPS_LOG
from src.live_scores import SCORE_LOG, scores_that_count
from src.live_totals import INJURY_LOG, TOTAL_LOG, shown_totals, use_totals
from src.prop_reasons import DETAILS
from src.quick_picks import PROPS, QUICK_LOG, load_settings, make_lists, make_log_rows
from src.top_receiver import UNADJUSTED_LOG

PROP_LINES = Path("props-data/prop_lines.csv")  # the private repo. Git ignores it here.
PROPS_RUN = Path("predictions/props_run.json")
LIVE_DETAILS = Path("predictions/live_details.json")
TEAMS = Path("outputs/teams.json")


def read_json(path):
    return json.loads(path.read_text()) if path.exists() else {}


def load_saved():
    """Read every log a list is made from."""
    return {
        "log": pd.read_csv(LOG),
        "forecasts": use_totals(
            scores_that_count(pd.read_csv(SCORE_LOG)),
            shown_totals(read(TOTAL_LOG), read(INJURY_LOG)),
        ),
        "details": read_json(LIVE_DETAILS),
        "winds": read(FORECAST_LOG),
        "rain": read(RAIN_LOG),
        "props": read(PROPS_LOG),
        "unboosted": read(UNBOOSTED_LOG),
        "unadjusted": read(UNADJUSTED_LOG),
        "prop_details": read_json(DETAILS),
        "props_run": read_json(PROPS_RUN),
        "lines": read(PROP_LINES),
    }


def run(dry_run):
    if not dry_run:
        check_code_is_committed()
    now, settings, saved = utc_now(), load_settings(), load_saved()
    if saved["lines"] is None:
        print("There is no copy of the prop lines, so these lists have no player props.")
    lists = make_lists(saved, read_json(TEAMS), settings, now)
    if not lists:
        print("Nothing to save: no games this week are still to come.")
        return
    season, week = max(saved["log"][["season", "week"]].itertuples(index=False, name=None))
    rows = make_log_rows(
        lists, season, week, settings["version"], git("rev-parse", "HEAD").strip(), now
    )
    for scope, (winners, differences, _) in lists.items():
        props = sum(row.kind in PROPS for row in differences)
        print(f"{scope}: {len(winners)} winners, {len(differences)} differences ({props} props).")
    save(QUICK_LOG, rows, "Save the quick picks", dry_run)


def main():
    options = sys.argv[1:]
    if set(options) - {"--dry-run"}:
        sys.exit("The only option is --dry-run")
    try:
        run("--dry-run" in options)
    except Exception as error:
        # Only the kind of error: its message could quote a line, and this output is public.
        problem = f"The quick picks weren't saved: {type(error).__name__}"
        print(f"PROBLEM: {problem}")
        show_on_github(problem)
        sys.exit(1)


if __name__ == "__main__":
    main()
