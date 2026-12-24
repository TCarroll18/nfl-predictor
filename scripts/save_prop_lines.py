"""Save prop lines before kickoff, in a private repo.

This repo's logs are public, so this only prints counts: never a line, a price or a
key. A dry run saves nothing. It only asks for lines, which costs credits, if the code
that saves them changed, and then for at most 2 games. Otherwise it does the free checks.

GitHub Actions runs it. It needs a copy of the private repo in props-data/:
    python -m scripts.save_prop_lines
    python -m scripts.save_prop_lines --dry-run
"""

import json
import os
import sys
from pathlib import Path

import nflreadpy as nfl
import pandas as pd
from nflreadpy.config import update_config

from scripts.predict_live import (
    check_log_is_untouched,
    commit_and_push,
    git,
    show_on_github,
    utc_now,
)
from src.data import clean_games
from src.live import LiveDataError, add_utc_kickoff, append_to_log, standard_team_codes
from src.prop_lines import (
    COST,
    MARKETS,
    MOST_CREDITS,
    ask,
    find_events,
    find_missed,
    is_due,
    last_saves,
    list_names,
    make_rows,
)

FOLDER = Path("props-data")  # the private repo. Git ignores it here.
LOG = Path("prop_lines.csv")
DRY_RUN_GAMES = 2
CODE = ["src/prop_lines.py", "scripts/save_prop_lines.py"]
NO_COPY = "There is no copy of the private repo in props-data/"
# Who each market is about, to check that names went to the right player.
EXPECTED_POSITIONS = {
    "rushing_yards": {"RB", "FB", "QB", "WR", "TE"},
    "receiving_yards": {"RB", "FB", "WR", "TE"},
    "receptions": {"RB", "FB", "WR", "TE"},
    "passing_yards": {"QB"},
}


def load_games(season):
    schedule = nfl.load_schedules([season]).to_pandas()
    return add_utc_kickoff(clean_games(schedule, keep_unplayed=True))


def load_roster(season):
    roster = standard_team_codes(nfl.load_rosters_weekly([season]).to_pandas())
    return roster[roster["week"] == roster["week"].max()]


def choose_games(games, saved, now, dry_run):
    if dry_run:
        return games[games["kickoff_utc"] > now].head(DRY_RUN_GAMES)
    due = [is_due(game.kickoff_utc, saved.get(game.game_id), now) for game in games.itertuples()]
    return games[due]


def check_rows(rows, roster):
    """Return problems with the markets or the names, without giving any away."""
    problems = [
        f"No lines for {market}" for market in MARKETS.values() if market not in set(rows["market"])
    ]
    players = rows.drop_duplicates(["game_id", "player"])
    if not players["matched"].all():
        problems.append(f"{(~players['matched']).sum()} of {len(players)} names didn't match")
    positions = rows["player_id"].map(roster.drop_duplicates("gsis_id").set_index("gsis_id")["position"])
    wrong = [
        matched and position not in EXPECTED_POSITIONS[market]
        for matched, position, market in zip(rows["matched"], positions, rows["market"])
    ]
    if any(wrong):
        count = rows[wrong]["player_id"].nunique()
        problems.append(f"{count} players matched to someone at an unlikely position")
    return problems


def collect(games, key, roster, team_names):
    """Return (rows, problems). One bad game doesn't stop the others."""
    rows, problems = [], []
    events, used = ask("events", key)  # free
    ids = find_events(events, games, team_names)
    for game in games.to_dict("records"):
        if game["game_id"] not in ids:
            problems.append(f"{game['game_id']} isn't listed by The Odds API")
            continue
        if used + COST > MOST_CREDITS:
            problems.append(f"Stopped at {used} credits, to stay in this month's budget")
            break
        try:
            answer, used = ask(
                f"events/{ids[game['game_id']]}/odds", key,
                regions="us", markets=",".join(MARKETS), oddsFormat="american",
            )  # fmt: skip
            names = list_names(roster, [game["away_team"], game["home_team"]])
            new = make_rows(answer, game, names, utc_now())
        except (LiveDataError, KeyError, TypeError, ValueError) as error:
            text = str(error) if isinstance(error, LiveDataError) else type(error).__name__
            problems.append(f"No lines for {game['game_id']}: {text}")
            continue
        if not new:
            problems.append(f"No lines for {game['game_id']} yet")
        rows += new
    print(f"Credits used this month: {used} of at most {MOST_CREDITS}.")
    return pd.DataFrame(rows), problems


def code_changed(folder="."):
    """Return whether the code that saves lines changed, or None if Git can't tell.

    A branch is compared with main. Main is compared with itself before its last merge.
    """
    try:
        head = git("rev-parse", "HEAD", folder=folder).strip()
        if git("merge-base", "HEAD", "origin/main", folder=folder).strip() != head:
            before = "origin/main...HEAD"
        else:
            newest = ["log", "-1", "--merges", "--first-parent", "--format=%H"]
            merge = git(*newest, folder=folder).strip()
            if not merge:
                return None
            before = f"{merge}^1..HEAD"
        return bool(git("diff", "--name-only", before, "--", *CODE, folder=folder).strip())
    except RuntimeError:
        return None


def check_for_free(games, key, team_names):
    """Check the key and that the games are listed. This costs no credits."""
    events, used = ask("events", key)
    ids = find_events(events, games, team_names)
    print(f"Paid check skipped. Credits used this month: {used} of at most {MOST_CREDITS}.")
    return [f"{game} isn't listed by The Odds API" for game in games["game_id"] if game not in ids]


def has_private_repo():
    """A refused download leaves an empty repo behind, so look for a commit."""
    if not (FOLDER / ".git").exists():
        return False
    try:
        git("rev-parse", "--verify", "HEAD", folder=FOLDER)
    except RuntimeError:
        return False
    return True


def run(dry_run):
    key = os.environ.get("ODDS_API_KEY")
    if not key:
        raise LiveDataError("ODDS_API_KEY isn't set")
    has_copy = has_private_repo()
    if not has_copy and not dry_run:  # checked first, so no credits are wasted
        raise LiveDataError(NO_COPY)
    update_config(cache_mode="off")
    now = utc_now()
    season = nfl.get_current_season()
    games = load_games(season)
    if has_copy:
        check_log_is_untouched(LOG, FOLDER)
    path = FOLDER / LOG
    saved = last_saves(pd.read_csv(path)) if path.exists() else {}
    problems = [f"No lines were saved for {game}" for game in find_missed(games, saved, now)]
    if not has_copy:
        problems.append(NO_COPY)

    chosen = choose_games(games, saved, now, dry_run)
    print(f"{len(chosen)} games to check.")
    if chosen.empty:
        return problems
    teams = json.loads(Path("outputs/teams.json").read_text())
    team_names = {code: team["name"] for code, team in teams.items()}
    if dry_run:
        changed = code_changed()
        if changed is None:
            print("Git couldn't tell whether the prop line code changed.")
        if not changed:
            return problems + check_for_free(chosen, key, team_names)
    roster = load_roster(season)
    rows, more = collect(chosen, key, roster, team_names)
    problems += more
    if rows.empty:
        return problems
    problems += check_rows(rows, roster)
    counts = rows.groupby("market")["player"].nunique()
    print("Players: " + ", ".join(f"{market} {count}" for market, count in counts.items()))
    print(f"{rows['game_id'].nunique()} games, {rows['book'].nunique()} books, {len(rows)} rows.")
    if dry_run:
        print("Dry run: nothing was saved.")
        return problems
    append_to_log(path, rows)
    commit_and_push(f"Save prop lines ({rows['game_id'].nunique()} games)", LOG, FOLDER)
    print("Saved to the private repo.")
    return problems


def main():
    options = sys.argv[1:]
    if set(options) - {"--dry-run"}:
        sys.exit("The only option is --dry-run")
    try:
        problems = run("--dry-run" in options)
    except (LiveDataError, ConnectionError, RuntimeError) as error:
        problems = [f"Prop lines weren't saved: {error}"]
    for problem in problems:
        print(f"PROBLEM: {problem}")
        show_on_github(problem)
    if problems:
        sys.exit(1)


if __name__ == "__main__":
    main()
