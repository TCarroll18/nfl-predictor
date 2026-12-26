"""Set a player's status by hand, from player_status_overrides.csv, for one week.

It is for news the injury file doesn't have yet, such as the inactive lists. Everything that uses
injuries reads the statuses this changes. A row with a mistake is ignored with a warning, and
nothing here can stop an update.
"""

import csv
from collections import Counter
from pathlib import Path

PLAYER_OVERRIDES = Path("player_status_overrides.csv")
COLUMNS = ["season", "week", "team", "player", "status", "reason"]
MISSING = {"Out": 1.0, "Active": 0.0}  # how much he counts as missing
LAST_WEEK = 22  # the Super Bowl


def read_rows(path=PLAYER_OVERRIDES):
    """Return the file's rows as text, and any problem with the whole file."""
    try:
        with open(path, newline="", encoding="utf-8-sig") as file:
            reader = csv.DictReader(file)
            rows = [(reader.line_num, row) for row in reader]
            columns = reader.fieldnames
    except (OSError, UnicodeDecodeError, csv.Error) as error:
        return [], [f"{path} couldn't be read, so it was ignored: {error}"]
    if columns != COLUMNS:
        return [], [f"{path} was ignored: it must have exactly these columns: {', '.join(COLUMNS)}"]
    return rows, []


def find_player(name, team, roster):
    """Return (his ID, None), or (None, what is wrong). `roster` is this week's."""
    mine = roster[(roster["team"] == team) & roster["gsis_id"].notna()]
    found = mine[mine["full_name"].str.strip().str.lower() == name.lower()].drop_duplicates("gsis_id")
    if len(found) != 1:
        many = "more than one player" if len(found) else "nobody"
        return None, f'{many} on {team}\'s roster is named "{name}"'
    if found["position"].iloc[0] == "QB":
        return None, f"{name} is a QB, and those are set in qb_overrides.csv"
    return found["gsis_id"].iloc[0], None


def check_rows(rows, season, week, open_teams, week_teams, roster):
    """Return ({team: {player ID: (status, reason)}}, the problems).

    `open_teams` haven't kicked off. Rows for the week's other teams are finished, so they are
    left alone. Rows for other weeks are too.
    """
    this_week, problems = [], []
    for line, raw in rows:
        # Too many commas puts text under None, and too few leaves None values.
        is_whole = None not in raw and None not in raw.values()
        row = {name: str(raw[name] or "").strip() for name in COLUMNS}
        row["team"], row["status"] = row["team"].upper(), row["status"].capitalize()
        mistake = None
        if not is_whole:
            mistake = "it doesn't have exactly six values"
        elif not (row["season"].isdecimal() and row["week"].isdecimal()):
            mistake = "the season and week must be numbers"
        elif not 1 <= int(row["week"]) <= LAST_WEEK:
            mistake = f"week {row['week']} doesn't exist"
        elif (int(row["season"]), int(row["week"])) != (season, week):
            continue
        elif row["team"] not in week_teams:
            mistake = f'"{row["team"]}" isn\'t playing in week {week}'
        elif row["team"] not in open_teams:
            continue  # the game has kicked off
        elif row["status"] not in MISSING:
            mistake = "the status must be Out or Active"
        elif not row["reason"]:
            mistake = "the reason is missing"
        this_week.append((line, row, mistake))

    counts = Counter((row["team"], row["player"].lower()) for _, row, _ in this_week)
    good = {}
    for line, row, mistake in this_week:
        player = None
        if mistake is None and counts[row["team"], row["player"].lower()] > 1:
            mistake = f"{row['player']} has more than one row for week {week}"
        if mistake is None:
            player, mistake = find_player(row["player"], row["team"], roster)
        if mistake:
            problems.append(f"{PLAYER_OVERRIDES} line {line} was ignored: {mistake}.")
        else:
            good.setdefault(row["team"], {})[player] = (row["status"], row["reason"])
    return good, problems


def load_set_by_hand(season, week, upcoming, week_teams, roster, path=PLAYER_OVERRIDES):
    """Return ({team: {player ID: (status, reason)}}, the warnings). It never raises."""
    try:
        rows, problems = read_rows(path)
        open_teams = set(upcoming["home_team"]) | set(upcoming["away_team"])
        good, mistakes = check_rows(rows, season, week, open_teams, set(week_teams) | open_teams, roster)
        return good, problems + mistakes
    except Exception as error:  # a hand-edited file must never stop an update
        return {}, [f"{path} was ignored: {type(error).__name__}: {error}"]


def set_statuses(statuses, by_hand, season, week):
    """Put the statuses set by hand over the ones from the data, for this week only."""
    for team, players in by_hand.items():
        for player, (status, _) in players.items():
            statuses[season, week, team][player] = MISSING[status]
    return statuses
