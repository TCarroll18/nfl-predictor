"""Tests for loading the website's files from GitHub. Nothing is really downloaded."""

import io
import json
import tarfile
from types import SimpleNamespace

import pandas as pd
import pytest
import requests
import streamlit as st

from scripts import predict_props
from src import site_data
from src.live import LiveDataError, NothingToLogYet
from src.site_data import REFRESH, RETRY, Store, unpack
from src.status import describe_update
from tests.test_pages import page_text
from views import common

NOW = pd.Timestamp("2026-12-24 15:10", tz="UTC")
SECOND = pd.Timedelta(seconds=1)


def pack(files, commit="abc"):
    """Make a download like GitHub's: one folder, with the commit in the header."""
    data = io.BytesIO()
    headers = {"comment": commit}
    with tarfile.open(
        fileobj=data, mode="w:gz", format=tarfile.PAX_FORMAT, pax_headers=headers
    ) as archive:
        for name, text in files.items():
            member = tarfile.TarInfo(f"nfl-predictor-main/{name}")
            member.size = len(text.encode())
            archive.addfile(member, io.BytesIO(text.encode()))
    return data.getvalue()


class FakeGitHub:
    """Answers like GitHub, and remembers every request."""

    def __init__(self):
        self.files, self.tag, self.down, self.requests = {}, "", False, []

    def push(self, tag, **changes):
        self.files = self.files | {f"predictions/{k}": v for k, v in changes.items()}
        self.tag = tag

    def get(self, url, headers=None, timeout=None, **others):
        self.requests.append((url, headers, others))
        if self.down:
            raise requests.ConnectionError("no internet")
        if headers.get("If-None-Match") == self.tag:
            return SimpleNamespace(status_code=304)
        return SimpleNamespace(
            status_code=200, content=pack(self.files, self.tag), headers={"ETag": self.tag},
            raise_for_status=lambda: None,
        )  # fmt: skip


@pytest.fixture
def github(monkeypatch):
    fake = FakeGitHub()
    fake.files = {
        f"predictions/{path.name}": path.read_text()
        for path in (common.FOLDER / "predictions").iterdir()
        if path.is_file()
    }
    fake.tag = "first"
    monkeypatch.setattr(site_data.requests, "get", fake.get)
    return fake


def test_only_the_saved_data_is_kept():
    files = {"predictions/live_log.csv": "a", "src/live.py": "b", "outputs/x.json": "c",
             ".github/workflows/update.yml": "d"}  # fmt: skip
    snapshot = unpack(pack(files, "the commit"))
    assert set(snapshot.files) == {"predictions/live_log.csv", ".github/workflows/update.yml"}
    assert snapshot.commit == "the commit"
    with pytest.raises(ValueError):
        unpack(pack({"README.md": "no predictions"}))


def test_a_new_push_appears_after_five_minutes_without_a_restart(github):
    store = Store()
    assert store.get(NOW)[0].commit == "first"
    github.push("second", **{"ratings.json": "{}"})
    assert store.get(NOW + REFRESH - SECOND)[0].commit == "first"
    assert store.get(NOW + REFRESH)[0].commit == "second"
    assert len(github.requests) == 2


def test_nothing_new_keeps_the_same_files(github):
    store = Store()
    first, _ = store.get(NOW)
    assert store.get(NOW + REFRESH) == (first, False)


def test_github_down_uses_the_last_download_then_recovers(github):
    store = Store()
    store.get(NOW)
    github.down = True
    snapshot, offline = store.get(NOW + REFRESH)
    assert snapshot.commit == "first" and offline
    github.down = False
    github.push("second", **{"ratings.json": "{}"})
    assert store.get(NOW + REFRESH + RETRY - SECOND)[1]
    snapshot, offline = store.get(NOW + REFRESH + RETRY)
    assert snapshot.commit == "second" and not offline


def test_a_broken_download_counts_as_down(github, monkeypatch):
    answer = SimpleNamespace(
        status_code=200, content=b"not an archive", headers={}, raise_for_status=lambda: None
    )
    monkeypatch.setattr(site_data.requests, "get", lambda *a, **k: answer)
    assert Store().get(NOW) == (None, True)


@pytest.mark.parametrize("status", [403, 429, 500])
def test_a_refusal_keeps_the_last_download_or_the_local_copies(status, github, monkeypatch):
    refusal = requests.Response()
    refusal.status_code = status
    store = Store()
    first, _ = store.get(NOW)
    monkeypatch.setattr(site_data.requests, "get", lambda *a, **k: refusal)
    assert store.get(NOW + REFRESH) == (first, True)  # True shows the warning
    assert Store().get(NOW) == (None, True)  # no download yet: the local copies


def test_the_check_never_uses_githubs_api(github):
    """The API allows only 60 requests an hour, shared by every app at the same address."""
    store = Store()
    store.get(NOW)
    store.get(NOW + REFRESH)
    assert len(github.requests) == 2
    assert all(url.startswith("https://codeload.github.com/") for url, _, _ in github.requests)


# --- Is an update in progress? ---

RUN = {"finished_at_utc": "2026-12-24T15:00:00Z"}
PROPS = {"picks_finished_at_utc": "2026-12-24T15:00:00Z"}
OLD_PROPS = {"picks_finished_at_utc": "2026-12-23T21:15:00Z"}
BEFORE = pd.Timestamp("2026-12-24 14:59", tz="UTC")
AFTER = pd.Timestamp("2026-12-24 15:05", tz="UTC")


@pytest.mark.parametrize(
    "last_run, props_run, newest_pick, minutes, expected",
    [
        (RUN, PROPS, BEFORE, 10, ""),  # everything is from the same run
        (RUN, {}, BEFORE, 10, ""),  # no props run has been recorded yet
        (RUN, OLD_PROPS, BEFORE, 10, "in progress"),  # the projections aren't in yet
        (RUN, OLD_PROPS, BEFORE, 31, "didn’t finish"),
        (RUN, PROPS, AFTER, 10, "in progress"),  # new picks, but not the rest
        (RUN, PROPS, AFTER, 40, "didn’t finish"),
        ({}, {}, AFTER, 10, "in progress"),
    ],
)
def test_describe_update(last_run, props_run, newest_pick, minutes, expected):
    now = pd.Timestamp("2026-12-24 15:00", tz="UTC") + pd.Timedelta(minutes=minutes)
    text = describe_update(last_run, props_run, newest_pick, now)
    assert expected in text and bool(text) == bool(expected)


# --- The pages ---


@pytest.fixture
def online(github, monkeypatch):
    monkeypatch.setenv("SITE_DATA", "github")
    monkeypatch.setenv("PROPS_READ_TOKEN", "a-secret")
    monkeypatch.setattr(common, "load_prop_lines", lambda: None)
    st.cache_resource.clear()
    yield github
    st.cache_resource.clear()


def open_page(page, monkeypatch):
    from tests.test_pages import open_page

    return open_page(page, monkeypatch)


@pytest.mark.parametrize("page", ["picks", "player_props", "track_record", "ratings"])
def test_every_page_opens_with_files_from_github(page, online, monkeypatch):
    assert not open_page(page, monkeypatch).exception
    assert online.requests


def test_the_page_shows_githubs_files_and_not_the_local_ones(online, monkeypatch):
    run = json.loads(online.files["predictions/last_run.json"])
    online.push("new", **{
        "last_run.json": json.dumps(run | {"finished_at_utc": "2031-01-02T17:00:00Z"}),
        "props_run.json": json.dumps({"picks_finished_at_utc": "2031-01-02T17:00:00Z"}),
    })  # fmt: skip
    text = page_text(open_page("ratings", monkeypatch))
    assert "January 2" in text or "Jan 2" in text


def test_a_half_finished_run_says_so_on_every_page(online, monkeypatch):
    now = pd.Timestamp.now(tz="UTC").strftime("%Y-%m-%dT%H:%M:%SZ")
    online.push("half", **{
        "last_run.json": json.dumps({"finished_at_utc": now}),
        "props_run.json": json.dumps(OLD_PROPS),
    })  # fmt: skip
    for page in ["picks", "player_props", "track_record", "ratings"]:
        app = open_page(page, monkeypatch)
        assert any("Update in progress" in notice.value for notice in app.info)


def test_the_pages_use_the_local_copies_when_github_is_down(online, monkeypatch):
    online.down = True
    app = open_page("picks", monkeypatch)
    assert any("couldn't be reached" in warning.value for warning in app.warning)
    assert app.title[0].value


def test_the_download_never_carries_a_secret(online, monkeypatch):
    open_page("picks", monkeypatch)
    for url, headers, others in online.requests:
        assert url == site_data.URL and set(headers) <= {"If-None-Match"} and not others
    assert "a-secret" not in str(online.requests)


# --- The record that a run's projections are saved ---


@pytest.mark.parametrize(
    "options, error, saved",
    [([], None, True), ([], NothingToLogYet("no picks"), True),
     (["--dry-run"], None, False), ([], LiveDataError("old data"), False)],
)  # fmt: skip
def test_the_props_run_is_recorded_only_if_it_worked(
    options, error, saved, monkeypatch, tmp_path
):
    def run(dry_run):
        if error:
            raise error
        return []

    last_run, props_run = tmp_path / "last_run.json", tmp_path / "props_run.json"
    last_run.write_text(json.dumps(RUN))
    pushed = []
    monkeypatch.setattr(predict_props, "run", run)
    monkeypatch.setattr(predict_props, "LAST_RUN", last_run)
    monkeypatch.setattr(predict_props, "PROPS_RUN", props_run)
    monkeypatch.setattr(predict_props, "commit_and_push", lambda *a, log: pushed.append(log))
    monkeypatch.setattr(predict_props.sys, "argv", ["predict_props", *options])
    if isinstance(error, LiveDataError) and not saved:
        with pytest.raises(SystemExit):
            predict_props.main()
    else:
        predict_props.main()
    assert props_run.exists() == saved and pushed == ([props_run] if saved else [])
    if saved:
        assert json.loads(props_run.read_text())["picks_finished_at_utc"] == RUN["finished_at_utc"]
