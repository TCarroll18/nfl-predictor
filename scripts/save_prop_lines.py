"""Save prop lines before kickoff, in a private repo.

This repo's logs are public, so this only prints counts: never a line, a price or a
key. A dry run saves nothing. It only asks for lines, which costs credits, if the code
that saves them changed on this branch, and then for one game. Otherwise it does the free
checks. Either way it shows what the budget allows.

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
    show_warning,
    utc_now,
)
from src.data import clean_games
from src.live import LiveDataError, add_utc_kickoff, append_to_log, standard_team_codes
from src.prop_lines import (
    COST,
    EARLY,
    KINDS,
    LATE,
    MARGIN,
    MARKETS,
    MOST_CREDITS,
    ask,
    can_afford,
    credits_to_reserve,
    find_events,
    find_missed,
    find_missing_late,
    find_save,
    has_save,
    last_saves,
    list_names,
    make_rows,
)

FOLDER = Path("props-data")  # the private repo. Git ignores it here.
LOG = Path("prop_lines.csv")
DRY_RUN_GAMES = 1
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
    """Return the games to save and the kind of save, most important first."""
    if dry_run:
        return games[games["kickoff_utc"] > now].head(DRY_RUN_GAMES).assign(kind=LATE)
    kinds = [find_save(game.kickoff_utc, saved.get(game.game_id), now) for game in games.itertuples()]
    due = games.assign(kind=kinds).dropna(subset=["kind"])
    # Within a kind, games with nothing saved come first.
    has_one = [has_save(game.kickoff_utc, saved.get(game.game_id)) for game in due.itertuples()]
    order = due.assign(place=due["kind"].map(KINDS.index), has_one=has_one)
    return order.sort_values(["place", "has_one", "kickoff_utc"]).drop(columns=["place", "has_one"])


def show_budget(used, games, saved, now):
    late = credits_to_reserve(EARLY, games, saved, now)
    spare = max(0, MOST_CREDITS - used - late)
    print(f"Credits used: {used} of at most {MOST_CREDITS} this month. Kept for each game's late "
          f"save: {late}. Left for early saves: {spare}.")  # fmt: skip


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


def collect(games, key, roster, team_names, kickoffs, saved, now):
    """Return (rows, problems). One bad game doesn't stop the others.

    `kickoffs` maps every game to its kickoff, and `saved` to its last save, so the budget
    can keep enough for the rest of the month.
    """
    rows, problems = [], []
    saved, skipped = dict(saved), dict.fromkeys(KINDS, 0)
    events, used = ask("events", key)  # free
    ids = find_events(events, games, team_names)
    for game in games.to_dict("records"):
        if game["game_id"] not in ids:
            problems.append(f"{game['game_id']} isn't listed by The Odds API")
            continue
        if utc_now() + MARGIN >= game["kickoff_utc"]:  # checked again, just before paying
            problems.append(f"Too close to kickoff to save {game['game_id']}")
            continue
        if not can_afford(game["kind"], game["game_id"], kickoffs, saved, used, now):
            if has_save(game["kickoff_utc"], saved.get(game["game_id"])) or game["kind"] != LATE:
                skipped[game["kind"]] += 1
            else:
                problems.append(f"No credits left for {game['game_id']}, at {used} this month")
            continue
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
        else:
            saved[game["game_id"]] = now
        rows += new
    for kind, count in skipped.items():
        if count:
            print(f"Skipped {count} {kind}{'' if count == 1 else 's'}, to keep credits for more important ones.")
    show_budget(used, kickoffs, saved, now)
    return pd.DataFrame(rows), problems


def show_check(games, saved, rows, now):
    """For one paid check on December 30: counts and times only, never a line, price or sportsbook."""
    def clock(when):
        return when.tz_convert("America/New_York").strftime("%a %-I:%M %p")

    if rows is not None:
        for market, some in rows.groupby("market"):
            print(f"CHECK {market}: {some['book'].nunique()} sportsbooks, {some['player'].nunique()} players")
        times = pd.to_datetime(rows["saved_at_utc"], utc=True)
        print(f"CHECK save time: {clock(times.min())} to {clock(times.max())}, now {clock(utc_now())}")
    week = games[(games["kickoff_utc"] > now) & (games["kickoff_utc"] < now + pd.Timedelta(days=6))]
    for late_by in [0, 45] if len(week) else []:  # minutes GitHub may start late
        then, plan = dict(saved), {game: [] for game in week["game_id"]}
        for day in range(1, 7):
            date = (now.tz_convert("America/New_York") + pd.Timedelta(days=day)).normalize()
            clocks = [(12, 8)] + ([(14, 47)] if date.dayofweek in (5, 6) else []) + ([(18, 7)] if date.dayofweek not in (1, 2) else [])
            for hour, minute in clocks:
                wait = 0 if (hour, minute) == (12, 8) else late_by
                when = (date + pd.Timedelta(hours=hour, minutes=minute + wait)).tz_convert("UTC")
                for game in choose_games(week, then, when, False).to_dict("records"):
                    plan[game["game_id"]].append(f"{game['kind']} {clock(when)}")
                    then[game["game_id"]] = when
        print(f"CHECK plan, if evening and weekend runs start {late_by} minutes late:")
        for game in week.to_dict("records"):
            print(f"CHECK   {game['game_id']} kickoff {clock(game['kickoff_utc'])}: {'; '.join(plan[game['game_id']]) or 'NO SAVE'}")


def code_changed(folder="."):
    """Return whether the code that saves lines changed, or None if Git can't tell.

    A branch is compared with main. On main the answer is always no, because the branch
    was already checked before it was merged, so paying again would find nothing new.
    """
    try:
        head = git("rev-parse", "HEAD", folder=folder).strip()
        if git("merge-base", "HEAD", "origin/main", folder=folder).strip() == head:
            return False
        changes = git("diff", "--name-only", "origin/main...HEAD", "--", *CODE, folder=folder)
        return bool(changes.strip())
    except RuntimeError:
        return None


def check_for_free(games, key, team_names, kickoffs, saved, now):
    """Check the key and that the games are listed. This costs no credits."""
    events, used = ask("events", key)
    ids = find_events(events, games, team_names)
    print("Paid check skipped.")
    show_budget(used, kickoffs, saved, now)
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
    for game in find_missing_late(games, saved, now):
        show_warning(f"The late line is missing for {game}")
    if not has_copy:
        problems.append(NO_COPY)

    kickoffs = dict(zip(games["game_id"], games["kickoff_utc"]))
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
            return problems + check_for_free(chosen, key, team_names, kickoffs, saved, now)
    show_check(games, saved, None, now)
    roster = load_roster(season)
    rows, more = collect(chosen, key, roster, team_names, kickoffs, saved, now)
    problems += more
    if rows.empty:
        return problems
    problems += check_rows(rows, roster)
    show_check(games.head(0), saved, rows, now)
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
