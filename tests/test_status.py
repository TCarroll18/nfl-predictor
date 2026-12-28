"""Tests for the update status on the picks page."""

import json
from datetime import time
from pathlib import Path

import pandas as pd
import pytest

from scripts import save_last_run
from scripts.predict_live import save_data_check, source_times
from src.status import describe_next, draw_status, next_update, read_cron, read_schedule

WORKFLOW = Path(".github/workflows/update.yml").read_text()
SCHEDULE = [
    read_cron("0 7 * * *", "America/New_York"),
    read_cron("3 11 * * *", "America/New_York"),
    read_cron("13 11 * * *", "America/New_York")._replace(waits_until=time(12, 8)),
    read_cron("47 14 * * 0,6", "America/New_York"),
    read_cron("7 18 * * 0,1,4,5,6", "America/New_York"),
]


def eastern(text):
    return pd.Timestamp(text, tz="America/New_York").tz_convert("UTC")


# --- The schedule ---


def test_the_real_workflow_can_be_read():
    for update in read_schedule(WORKFLOW):
        assert update.zone == "America/New_York" and update.days
    assert read_schedule(WORKFLOW) == SCHEDULE


def test_changing_the_workflow_changes_the_website():
    text = "on:\n  schedule:\n    - cron: '15 9 * * 2'\n      timezone: America/New_York\n"
    now = eastern("2026-12-23 16:00")  # a Wednesday
    assert describe_next(read_schedule(text), now, now) == "Next update: around Tue 9:15 AM ET"


@pytest.mark.parametrize(
    "text",
    ["on:\n  workflow_dispatch:\n", "on: push\n",
     "on:\n  workflow_dispatch:\n  # schedule:\n  #   - cron: '30 11 * * *'\n"],
)  # fmt: skip
def test_no_schedule_means_manual(text):
    now = eastern("2026-12-23 16:00")
    assert describe_next(read_schedule(text), now, now) == "Updates are run manually"


def test_weekdays_and_unsupported_times():
    assert read_cron("0 9 * * 4-7", "UTC").days == {4, 5, 6, 0}
    with pytest.raises(ValueError):
        read_cron("0 9 1 * *", "UTC")
    with pytest.raises(ValueError):
        read_cron("*/5 9 * * *", "UTC")


@pytest.mark.parametrize(
    "after, expected",
    [
        ("2026-12-23 06:59", "2026-12-23 07:00"),
        ("2026-12-23 07:04", "2026-12-23 11:03"),
        ("2026-12-23 11:02", "2026-12-23 11:03"),
        ("2026-12-23 11:08", "2026-12-23 12:08"),
        # The 11:03 run finishing late, or a manual one, isn't the noon update.
        ("2026-12-23 11:40", "2026-12-23 12:08"),
        ("2026-12-23 12:07", "2026-12-23 12:08"),
        ("2026-12-23 12:23", "2026-12-24 07:00"),  # no evening run on Wednesday
        ("2026-12-24 12:23", "2026-12-24 18:07"),  # Thursday
        ("2026-12-28 12:23", "2026-12-28 18:07"),  # Monday
        ("2026-12-26 12:23", "2026-12-26 14:47"),  # Saturday
        ("2026-12-27 12:23", "2026-12-27 14:47"),  # Sunday
        ("2026-12-27 14:53", "2026-12-27 18:07"),
        ("2026-12-29 12:23", "2026-12-30 07:00"),  # Tuesday
        ("2026-12-31 23:59", "2027-01-01 07:00"),
    ],
)
def test_next_update(after, expected):
    assert next_update(SCHEDULE, eastern(after))[0] == eastern(expected)


# --- Daylight saving time ---


@pytest.mark.parametrize(
    "after, expected_utc",
    [
        ("2026-10-31 15:00", "2026-10-31 22:07"),  # the evening before clocks go back
        ("2026-10-31 06:00", "2026-10-31 11:00"),  # 7 AM in summer time
        ("2026-10-31 18:15", "2026-11-01 12:00"),  # 7 AM the next day, an hour later in UTC
        ("2026-11-01 07:05", "2026-11-01 16:03"),  # 11:03 AM is now 16:03 UTC
        ("2027-03-12 18:15", "2027-03-13 12:00"),
        ("2027-03-13 18:15", "2027-03-14 11:00"),  # and in March, back to 11:00 UTC
        ("2027-03-14 07:05", "2027-03-14 15:03"),
    ],
)
def test_clock_changes(after, expected_utc):
    due, _ = next_update(SCHEDULE, eastern(after))
    assert due == pd.Timestamp(expected_utc, tz="UTC")
    text = describe_next(SCHEDULE, eastern(after), eastern(after))
    assert any(time in text for time in ["7:00 AM ET", "11:03 AM ET", "6:07 PM ET"])


def test_lateness_is_real_time_when_the_clocks_change():
    # Due at 12:30 AM. 95 minutes later the clocks have gone back, and say 1:05 AM.
    schedule = [read_cron("30 0 * * 0", "America/New_York")]
    last = eastern("2026-10-31 12:00")
    due = pd.Timestamp("2026-11-01 04:30", tz="UTC")
    assert "around" in describe_next(schedule, last, due + pd.Timedelta(minutes=70))
    assert "late" in describe_next(schedule, last, due + pd.Timedelta(minutes=95))


# --- Late runs ---


@pytest.mark.parametrize(
    "last_run, now, expected",
    [
        ("2026-12-23 18:00", "2026-12-24 06:59", "Next update: around Thu 7:00 AM ET"),
        ("2026-12-23 18:00", "2026-12-24 08:10", "Next update: around Thu 7:00 AM ET"),
        ("2026-12-23 18:00", "2026-12-24 08:11", "Update running late"),  # late or skipped
        ("2026-12-24 09:10", "2026-12-24 09:11", "Next update: around Thu 11:03 AM ET"),
        ("2026-12-24 07:06", "2026-12-24 12:13", "Next update: around Thu 11:03 AM ET"),
        ("2026-12-24 07:06", "2026-12-24 12:14", "Update running late"),
        # A skipped 7 AM run is cleared by the 11:03 one.
        ("2026-12-24 11:08", "2026-12-24 11:09", "Next update: around Thu 12:08 PM ET"),
        # The main run is late 70 minutes after its 11:13 start, not after 12:08.
        ("2026-12-24 11:08", "2026-12-24 12:23", "Next update: around Thu 12:08 PM ET"),
        ("2026-12-24 11:08", "2026-12-24 12:24", "Update running late"),
        # Still late at 12:21: the next scheduled time doesn't hide the missed one.
        ("2026-12-23 18:00", "2026-12-24 12:21", "Update running late"),
        ("2026-12-23 18:00", "2026-12-26 09:00", "Update running late"),
        # A late run that finishes clears it.
        ("2026-12-24 13:40", "2026-12-24 13:41", "Next update: around Thu 6:07 PM ET"),
    ],
)
def test_late_runs(last_run, now, expected):
    assert describe_next(SCHEDULE, eastern(last_run), eastern(now)) == expected


# --- What the page shows ---

RUN = {
    "finished_at_utc": "2026-12-23T21:15:56Z",
    "data_checked_at_utc": "2026-12-23T21:15:01Z",
    "injury_updated_at_utc": "2026-12-23T17:01:28Z",
}


def test_status_text():
    html = draw_status(RUN, SCHEDULE, eastern("2026-12-23 17:00"))
    summary, details = html.split("</summary>")
    assert "Injuries and QBs last checked: Wed 4:15 PM ET<br>" in summary
    assert "Next update: around Thu 7:00 AM ET" in summary
    assert "Injury reports updated: Wed 12:01 PM ET" in summary
    assert "nflverse, on Wednesday, December 23 at 12:01 PM ET" in details


def test_an_old_check_shows_its_date_and_missing_times_are_left_out():
    html = draw_status(RUN, [], eastern("2027-01-20 12:00"))
    assert "last checked: Dec 23, 4:15 PM ET" in html and "run manually" in html
    without_source = {k: v for k, v in RUN.items() if "injury" not in k}
    assert "nflverse" not in draw_status(without_source, SCHEDULE, eastern("2026-12-23 17:00"))
    assert "last checked" not in draw_status({}, SCHEDULE, eastern("2026-12-23 17:00"))


def test_only_a_run_that_downloads_the_data_changes_the_checked_time(tmp_path, monkeypatch):
    last_run, check = tmp_path / "last_run.json", tmp_path / "check.json"
    monkeypatch.setattr(save_last_run, "LAST_RUN", last_run)
    monkeypatch.setattr(save_last_run, "DATA_CHECK", check)
    last_run.write_text(json.dumps(RUN))
    monkeypatch.setattr(save_last_run, "utc_now", lambda: eastern("2027-03-01 11:33"))
    save_last_run.main()  # the offseason: nothing was downloaded
    saved = json.loads(last_run.read_text())
    assert saved == RUN | {"finished_at_utc": "2027-03-01T16:33:00Z"}

    times = source_times(eastern("2027-03-01 02:01"), eastern("2027-03-01 02:04"))
    save_data_check(eastern("2027-03-01 11:31"), times, check)
    save_last_run.main()
    saved = json.loads(last_run.read_text())
    assert saved["data_checked_at_utc"] == "2027-03-01T16:31:00Z"
    assert saved["injury_updated_at_utc"] == "2027-03-01T07:01:00Z"
    assert saved["roster_updated_at_utc"] == "2027-03-01T07:04:00Z"
