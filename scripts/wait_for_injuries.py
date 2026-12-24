"""Wait until the noon injury data is out, so the main run can start early.

GitHub can start a run up to an hour late, so the main run is planned for before noon.
This waits until WAIT_UNTIL, then checks that nflverse has published today's noon injury
file. If not, it checks again every two minutes until GIVE_UP_AT, then lets the update
go ahead with the latest file and shows a notice. It never stops the update.

The workflow runs this, and sets both times: python -m scripts.wait_for_injuries
"""

import os
import time
from datetime import time as clock

import nflreadpy as nfl
import pandas as pd
from nflreadpy.config import update_config

from scripts.predict_live import show_notice, updated_at, utc_now

EASTERN = "America/New_York"
NEW_SINCE = clock(11, 45)  # the noon file comes out at about 12:01, the one before at 2 AM
CHECK_EVERY = pd.Timedelta(minutes=2)


def today_at(when, now):
    """Return this clock time today, in Eastern time."""
    day = now.tz_convert(EASTERN).date()
    return pd.Timestamp.combine(day, when).tz_localize(EASTERN)


def injury_file_time():
    """Return when the injury file was last updated, or None if we can't tell."""
    try:
        return updated_at(nfl.load_injuries([nfl.get_current_season()]))
    except Exception as error:  # such as a failed download: try again later
        print(f"The injury file couldn't be checked ({type(error).__name__}).")
        return None


def sleep_until(moment):
    while (left := (moment - utc_now()).total_seconds()) > 0:
        time.sleep(min(left, 60))


def wait(start, give_up):
    """Return whether the noon injury file is out, once it is or time runs out."""
    sleep_until(start)
    while True:
        updated = injury_file_time()
        if updated is not None and updated >= today_at(NEW_SINCE, start):
            print(f"The noon injury file is out, from {updated.tz_convert(EASTERN):%H:%M} ET.")
            return True
        if utc_now() >= give_up:
            return False
        print("The noon injury file isn't out yet.")
        sleep_until(min(utc_now() + CHECK_EVERY, give_up))


def main():
    update_config(cache_mode="off")
    now = utc_now()
    start = today_at(clock.fromisoformat(os.environ["WAIT_UNTIL"]), now)
    give_up = today_at(clock.fromisoformat(os.environ["GIVE_UP_AT"]), now)
    if not wait(start, give_up):
        show_notice(
            f"The noon injury file wasn't out by {give_up:%H:%M} ET, so this update uses the "
            "latest one available."
        )


if __name__ == "__main__":
    main()
