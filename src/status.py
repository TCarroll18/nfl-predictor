"""Say when the data was last checked, and when the next update is due.

The update times are read from the workflow file that GitHub itself uses, so
the website can't show a different schedule.
"""

from datetime import datetime, time, timedelta
from html import escape
from typing import NamedTuple
from zoneinfo import ZoneInfo

import pandas as pd
import yaml

EASTERN = "America/New_York"
# GitHub can start a run an hour late, and it then takes a few minutes.
LATE_AFTER = pd.Timedelta(minutes=70)
LONGEST_RUN = pd.Timedelta(minutes=30)  # after this, a part that is missing has failed
STYLE = """<style>
.status { font-size: 15px; line-height: 1.45; opacity: .85; }
.status summary { cursor: pointer; }
.status p { margin: 6px 0 0; font-size: inherit; }
</style>"""


class Update(NamedTuple):
    """One scheduled time. The main run starts early, then waits for the noon injury data."""

    starts: time
    days: set  # Sunday is 0
    zone: str
    waits_until: time = None


def read_schedule(text):
    """Return the workflow's scheduled updates."""
    workflow = yaml.safe_load(text)
    triggers = workflow.get("on", workflow.get(True))  # YAML reads "on" as True
    entries = triggers.get("schedule") if isinstance(triggers, dict) else None
    waiting = workflow.get("jobs", {}).get("wait", {}).get("env", {})
    updates = []
    for entry in entries or []:
        update = read_cron(entry["cron"], entry.get("timezone", "UTC"))
        if entry["cron"] == waiting.get("WAITING_RUN"):
            update = update._replace(waits_until=time.fromisoformat(waiting["WAIT_UNTIL"]))
        updates.append(update)
    return updates


def read_cron(cron, zone):
    """Read a daily or weekly cron time, such as "7 18 * * 0,1,4,5,6"."""
    minute, hour, day, month, weekdays = cron.split()
    if (day, month) != ("*", "*"):
        raise ValueError(f"Only daily and weekly times are supported: {cron}")
    days = set()
    for part in ("0-6" if weekdays == "*" else weekdays).split(","):
        first, _, last = part.partition("-")
        days |= {number % 7 for number in range(int(first), int(last or first) + 1)}
    return Update(time(int(hour), int(minute)), days, zone)


def next_update(schedule, after):
    """Return when the first update after `after` is due, and when it counts as late.

    The main run is due once its wait is over, but late by when it should have started.
    """

    def at(day, clock, zone):
        local = datetime.combine(day, clock, ZoneInfo(zone))
        return pd.Timestamp(local).tz_convert("UTC")

    times = []
    for starts, days, zone, waits_until in schedule:
        today = after.tz_convert(zone).date()
        for ahead in range(8):
            day = today + timedelta(days=ahead)
            if day.isoweekday() % 7 not in days:
                continue
            due = at(day, waits_until or starts, zone)
            if due > after:
                times.append((due, at(day, starts, zone) + LATE_AFTER))
                break
    return min(times)


def describe_next(schedule, last_run, now):
    """Say when the next update is due, or that it is late.

    An update stays due until a run finishes with no problems after it.
    """
    if not schedule:
        return "Updates are run manually"
    due, late = next_update(schedule, now if last_run is None else last_run)
    if now > late:
        return "Update running late"
    return f"Next update: around {short_time(due, now)}"


def describe_update(last_run, props_run, newest_pick, now):
    """Say if a run has saved only some of its files, or return "".

    A run saves picks first, then last_run.json, then the projections, then
    props_run.json, which says which picks its projections go with.
    """

    def read(times, name):
        return pd.Timestamp(times[name]) if times.get(name) else None

    finished = read(last_run, "finished_at_utc")
    if finished is None or newest_pick > finished:
        since = newest_pick
    elif props_run and read(props_run, "picks_finished_at_utc") != finished:
        since = finished
    else:
        return ""
    if now - since < LONGEST_RUN:
        return "Update in progress. Some numbers are newer than others for a few minutes."
    return "The last update didn’t finish, so some numbers are older than others."


def short_time(moment, now):
    """Such as "Thu 11:30 AM ET", with the date if it is a week or more away."""
    moment = moment.tz_convert(EASTERN)
    days_apart = abs((moment.date() - now.tz_convert(EASTERN).date()).days)
    day = f"{moment:%a}" if days_apart < 7 else f"{moment:%b} {moment.day},"
    return f"{day} {clock(moment)}"


def long_time(moment):
    moment = moment.tz_convert(EASTERN)
    return f"{moment:%A, %B} {moment.day} at {clock(moment)}"


def clock(moment):
    return f"{moment.hour % 12 or 12}:{moment:%M %p} ET"


def draw_status(last_run, schedule, now):
    """Return two lines of HTML, which open to show the full times."""

    def read(name):
        return pd.Timestamp(last_run[name]) if last_run.get(name) else None

    checked, source = read("data_checked_at_utc"), read("injury_updated_at_utc")
    following = describe_next(schedule, read("finished_at_utc"), now)
    if checked is None:
        return f'{STYLE}<div class="status">{escape(following)}</div>'
    rosters = read("roster_updated_at_utc")
    details = f"<p>We last checked injuries and QBs on {escape(long_time(checked))}.</p>"
    if source is not None:
        details += (
            "<p>The injury reports we use were last updated by their source, "
            f"nflverse, on {escape(long_time(source))}.</p>"
        )
    if rosters is not None:
        details += (
            "<p>The rosters, which show who is on a reserve list, were last updated on "
            f"{escape(long_time(rosters))}.</p>"
        )
    updated = f"Injury reports updated: {escape(short_time(source, now))}<br>" if source else ""
    return (
        f'{STYLE}<details class="status"><summary>Injuries and QBs last checked: '
        f"{escape(short_time(checked, now))}<br>{updated}{escape(following)}</summary>{details}</details>"
    )
