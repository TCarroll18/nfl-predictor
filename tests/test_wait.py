"""Tests for the main run, which starts early and waits for the noon injury data."""

from pathlib import Path

import pandas as pd
import pytest
import yaml

from scripts import wait_for_injuries

WORKFLOW = yaml.safe_load(Path(".github/workflows/update.yml").read_text())
MAIN_RUN = "13 11 * * *"


def eastern(text):
    return pd.Timestamp(text, tz="America/New_York").tz_convert("UTC")


@pytest.fixture
def run(monkeypatch, capsys):
    """Return a function that runs the wait on a pretend clock.

    `published` is when the noon file comes out, or None if it never does. It returns when
    the wait ended, the times it checked, and what it printed.
    """

    def go(start, published, broken=False, day="2026-12-27"):
        clock = {"now": eastern(f"{day} {start}")}
        checks = []

        def sleep(seconds):
            clock["now"] += pd.Timedelta(seconds=seconds)

        def file_time(seasons):
            checks.append(f"{clock['now'].tz_convert('America/New_York'):%H:%M}")
            if broken:
                raise ConnectionError("no answer")
            out = published and clock["now"] >= eastern(f"{day} {published}")
            return eastern(f"{day} {published}") if out else eastern(f"{day} 02:01")

        monkeypatch.setattr(wait_for_injuries, "utc_now", lambda: clock["now"])
        monkeypatch.setattr(wait_for_injuries.time, "sleep", sleep)
        monkeypatch.setattr(wait_for_injuries, "updated_at", lambda table: table)
        monkeypatch.setattr(wait_for_injuries.nfl, "load_injuries", file_time)
        monkeypatch.setattr(wait_for_injuries.nfl, "get_current_season", lambda: 2026)
        monkeypatch.setattr(wait_for_injuries, "update_config", lambda **options: None)
        monkeypatch.setenv("GITHUB_ACTIONS", "true")
        for name, value in WORKFLOW["jobs"]["wait"]["env"].items():
            monkeypatch.setenv(name, value)
        wait_for_injuries.main()
        ended = f"{clock['now'].tz_convert('America/New_York'):%H:%M}"
        return ended, checks, capsys.readouterr().out

    return go


# --- The wait ---


@pytest.mark.parametrize("day", ["2026-12-27", "2026-10-18", "2026-11-01", "2027-03-14"])
def test_it_waits_until_1208_in_winter_and_summer_time(run, day):
    ended, checks, printed = run("11:14", "12:01", day=day)
    assert (ended, checks) == ("12:08", ["12:08"]) and "::notice::" not in printed


def test_a_run_an_hour_late_does_not_wait(run):
    assert run("12:14", "12:01")[:2] == ("12:14", ["12:14"])


def test_a_late_file_is_checked_again_every_two_minutes(run):
    ended, checks, printed = run("11:14", "12:13")
    assert ended == "12:14" and checks == ["12:08", "12:10", "12:12", "12:14"]
    assert "::notice::" not in printed


@pytest.mark.parametrize("broken", [False, True])  # not published, or can't be reached
def test_it_gives_up_at_1220_with_a_notice(run, broken):
    ended, checks, printed = run("11:14", None, broken)
    assert ended == "12:20" and len(checks) == 7
    assert "::notice::The noon injury file wasn't out by 12:20 ET" in printed


def test_a_run_that_starts_after_1220_checks_once(run):
    ended, checks, printed = run("12:31", None)
    assert (ended, checks) == ("12:31", ["12:31"]) and "::notice::" in printed


# --- The workflow ---


def test_only_the_main_run_waits():
    wait = WORKFLOW["jobs"]["wait"]
    assert wait["env"]["WAITING_RUN"] == MAIN_RUN and f"== '{MAIN_RUN}'" in wait["if"]
    triggers = WORKFLOW.get("on", WORKFLOW.get(True))  # YAML reads "on" as True
    assert MAIN_RUN in [entry["cron"] for entry in triggers["schedule"]]
    # From 11:13 to 12:20 is 67 minutes, and installing takes about one more.
    assert wait["timeout-minutes"] >= 75


def test_other_runs_can_go_ahead_during_the_wait_and_none_is_cancelled():
    assert "concurrency" not in WORKFLOW and "concurrency" not in WORKFLOW["jobs"]["wait"]
    # One group around the whole update, so another can't start between picks and props.
    update = WORKFLOW["jobs"]["run"]
    assert update["concurrency"] == {"group": "update-predictions", "queue": "max"}
    assert update["uses"] == "./.github/workflows/run.yml"
    assert "concurrency" not in Path(".github/workflows/run.yml").read_text()


def test_the_update_runs_even_if_the_wait_was_skipped_or_failed():
    update = WORKFLOW["jobs"]["run"]
    assert update["needs"] == "wait" and update["if"] == "${{ !cancelled() }}"


def test_a_scheduled_run_is_never_a_dry_run_and_the_button_starts_as_one():
    assert WORKFLOW["jobs"]["run"]["with"]["dry_run"] == "${{ inputs.dry_run || false }}"
    triggers = WORKFLOW.get("on", WORKFLOW.get(True))
    assert triggers["workflow_dispatch"]["inputs"]["dry_run"]["default"] is True
