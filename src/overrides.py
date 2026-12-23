"""Read the QB corrections in qb_overrides.csv, and apply them to one week.

A row with a mistake is never guessed at. It is left out, its team is marked as
unconfirmed, and the problem is returned so the run can be shown as failed.
"""

import csv
from collections import Counter
from pathlib import Path

from src.live import change_qb, why_unavailable

OVERRIDES = Path("qb_overrides.csv")
COLUMNS = ["season", "week", "team", "qb", "reason"]
LAST_WEEK = 22  # the Super Bowl
MISTAKE = "a correction for this team has a mistake, so it wasn't used"


def read_rows(path=OVERRIDES):
    """Return the file's rows as text, and any problem with the whole file."""
    try:
        with open(path, newline="", encoding="utf-8-sig") as file:
            reader = csv.DictReader(file)
            rows = [(reader.line_num, row) for row in reader]
            columns = reader.fieldnames
    except (OSError, UnicodeDecodeError, csv.Error) as error:
        return [], [f"{path} couldn't be read: {error}"]
    if columns != COLUMNS:
        return [], [f"{path} must have exactly these columns: {', '.join(COLUMNS)}"]
    return rows, []


def find_mistake(row, options, names):
    """Return what is wrong with a row for a team playing this week, or None."""
    if not row["reason"]:
        return "the reason is missing"
    matches = [qb for qb in options if names.get(qb, "").lower() == row["qb"].lower()]
    if len(matches) != 1:
        known = ", ".join(names.get(qb, qb) for qb in options)
        return f"\"{row['qb']}\" isn't one of the team's QBs ({known})"
    return None


def check_rows(rows, season, week, week_teams, options, names):
    """Return {team: (QB id, reason)}, the teams with a mistake, and the problems.

    `week_teams` is every team playing this week. `options` has the QBs of the
    teams that haven't kicked off, so rows for the others are ignored.
    """
    good, bad_teams, problems = {}, set(), []
    this_week = []
    for line, raw in rows:
        # Too many commas puts text under None, and too few leaves None values.
        is_whole = None not in raw and None not in raw.values()
        row = {name: str(raw[name] or "").strip() for name in COLUMNS}
        row["team"] = row["team"].upper()
        mistake = None
        if not is_whole:
            mistake = "it doesn't have exactly five values"
        elif not (row["season"].isdecimal() and row["week"].isdecimal()):
            mistake = "the season and week must be numbers"
        elif not 1 <= int(row["week"]) <= LAST_WEEK:
            mistake = f"week {row['week']} doesn't exist"
        elif (int(row["season"]), int(row["week"])) != (season, week):
            continue  # it is for another week
        elif row["team"] not in week_teams:
            mistake = f"\"{row['team']}\" isn't playing in week {week}"
        this_week.append((line, row, mistake))

    counts = Counter(row["team"] for _, row, _ in this_week)
    for line, row, mistake in this_week:
        team = row["team"]
        if mistake is None and team not in options:
            continue  # the game has kicked off, so the correction is finished
        if mistake is None and counts[team] > 1:
            mistake = f"{team} has more than one row for week {week}"
        mistake = mistake or find_mistake(row, options[team], names)
        if mistake:
            problems.append(f"qb_overrides.csv line {line} was ignored: {mistake}.")
            bad_teams.add(team)
            continue
        qb_id = next(q for q in options[team] if names.get(q, "").lower() == row["qb"].lower())
        good[team] = (qb_id, row["reason"])
    return good, bad_teams, problems


def apply_corrections(picks, corrections, bad_teams, news, names):
    """Return the picks with the corrections made.

    A corrected QB who can't play is replaced by the first available QB on the
    depth chart, which is the usual pick, and the team is marked unconfirmed.
    """
    picks = dict(picks)
    for team, (qb_id, reason) in corrections.items():
        unavailable = why_unavailable(qb_id, news[team])
        if unavailable:
            picks[team].flags.append(
                f"correction not used because {names[qb_id]} is {unavailable}"
            )
        else:
            picks[team] = change_qb(picks[team], qb_id, reason, news[team], names)
    for team in bad_teams & set(picks):
        picks[team].flags.append(MISTAKE)
    return picks
