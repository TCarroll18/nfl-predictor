"""Tests for saving prop lines. They use made-up lines and no internet."""

from pathlib import Path

import pandas as pd
import pytest
import requests
import yaml

from scripts import save_prop_lines
from scripts.predict_live import git
from src import prop_lines
from src.live import LiveDataError
from src.prop_lines import find_missed, is_due, list_names, make_rows, match_player, simplify
from tests.test_live import repo  # noqa: F401 (a fixture)

KEY = "secret-key-123"


def eastern(text):
    return pd.Timestamp(text, tz="America/New_York").tz_convert("UTC")


SUNDAY_1PM = eastern("2026-12-27 13:00")
SUNDAY_4PM = eastern("2026-12-27 16:25")
SUNDAY_NIGHT = eastern("2026-12-27 20:20")
LONDON = eastern("2026-10-18 09:30")


def saves(kickoff, *runs):
    """Go through the runs in order. Return the times that saved the game."""
    last, times = None, []
    for run in runs:
        if is_due(kickoff, last, eastern(run)):
            last = eastern(run)
            times.append(run[-5:])
    return times


# --- When each game is saved ---


@pytest.mark.parametrize(
    "runs, expected",
    [
        (["2026-12-27 11:30", "2026-12-27 12:20"], ["11:30"]),  # both on time
        (["2026-12-27 12:20"], ["12:20"]),  # 11:30 skipped
        (["2026-12-27 12:05", "2026-12-27 12:20"], ["12:05"]),  # 11:30 late
        (["2026-12-27 12:20", "2026-12-27 12:26"], ["12:20"]),  # 11:30 after the 12:20
        (["2026-12-27 12:50"], ["12:50"]),  # both late, but in time
        (["2026-12-27 12:56"], []),  # too close to kickoff
        (["2026-12-27 13:05"], []),  # after kickoff
        # A late Saturday evening run must not use up Sunday's one save.
        (["2026-12-26 19:30", "2026-12-26 23:50", "2026-12-27 11:30"], ["11:30"]),
        (["2026-12-27 07:00", "2026-12-27 11:30"], ["11:30"]),
    ],
)
def test_early_games_are_saved_once_on_the_day(runs, expected):
    assert saves(SUNDAY_1PM, *runs) == expected


@pytest.mark.parametrize(
    "kickoff, is_early",
    [("12:29", False), ("12:30", True), ("13:00", True), ("14:00", True), ("14:01", False)],
)
def test_which_games_are_early(kickoff, is_early):
    game = eastern(f"2026-12-27 {kickoff}")
    assert prop_lines.is_early(game) == is_early
    assert is_due(game, None, eastern("2026-12-27 11:30")) == is_early


def test_early_games_follow_eastern_time_in_summer_time_too():
    assert saves(eastern("2026-10-18 13:00"), "2026-10-18 11:30", "2026-10-18 12:20") == ["11:30"]


def test_later_games_wait_for_noon():
    day = ["2026-12-27 11:30", "2026-12-27 12:20", "2026-12-27 18:07"]
    assert saves(SUNDAY_4PM, *day) == ["12:20"]
    assert saves(SUNDAY_NIGHT, *day) == ["12:20", "18:07"]


def test_a_late_morning_run_does_not_pay_twice_for_later_games():
    assert saves(SUNDAY_4PM, "2026-12-27 12:10", "2026-12-27 12:20") == ["12:10"]


def test_morning_games_are_saved_the_evening_before():
    assert saves(LONDON, "2026-10-17 12:20", "2026-10-17 18:07", "2026-10-18 11:30") == ["18:07"]


def test_missed_games_are_reported():
    games = pd.DataFrame(
        {
            "game_id": ["old", "missed", "saved", "later"],
            "kickoff_utc": [SUNDAY_1PM - pd.Timedelta(days=3), SUNDAY_1PM, SUNDAY_1PM, SUNDAY_NIGHT],
        }
    )
    now = eastern("2026-12-27 18:07")
    before = SUNDAY_1PM - pd.Timedelta(hours=1)
    assert find_missed(games, {"saved": before}, now) == ["missed"]
    assert find_missed(games, {}, now) == []  # nothing has ever been saved


# --- Names ---

ROSTER = pd.DataFrame(
    [
        ("1", "PHI", "A.J. Brown", "Arthur", "A.J.", "Brown", "WR"),
        ("2", "PHI", "Kenneth Gainwell", "Kenneth", "Kenny", "Gainwell", "RB"),
        ("3", "HOU", "Marvin Mims Jr.", "Marvin", "Marvin", "Mims", "WR"),
        ("4", "HOU", "Josh Allen", "Joshua", "Josh", "Allen", "QB"),
        ("5", "PHI", "Josh Allen", "Joshua", "Josh", "Allen", "LB"),
        ("6", "DAL", "Dak Prescott", "Rayne", "Dak", "Prescott", "QB"),
    ],
    columns=["gsis_id", "team", "full_name", "first_name", "football_name", "last_name", "position"],
)


@pytest.mark.parametrize(
    "name, player",
    [
        ("AJ Brown", "1"),
        ("Kenny Gainwell", "2"),
        ("Kenneth Gainwell", "2"),
        ("Marvin Mims", "3"),
        ("Marvin Mims Jr", "3"),
        ("Josh Allen", ""),  # two players fit, so neither is chosen
        ("Dak Prescott", ""),  # not in this game
    ],
)
def test_matching_names(name, player):
    assert match_player(name, list_names(ROSTER, ["PHI", "HOU"]))[0] == player


def test_spellings():
    assert simplify("Amon-Ra St. Brown") == simplify("Amon Ra St Brown")
    assert simplify("Odell Beckham Jr.") == simplify("Odell Beckham")
    assert simplify("José Ramírez III") == simplify("Jose Ramirez")


# --- Rows ---

GAME = {
    "game_id": "2026_16_HOU_PHI", "season": 2026, "week": 16, "away_team": "HOU",
    "home_team": "PHI", "kickoff_utc": SUNDAY_1PM,
}  # fmt: skip


def side(name, player, point, price):
    return {"name": name, "description": player, "point": point, "price": price}


def answer():
    def market(key, *outcomes):
        return {"key": key, "last_update": "2026-12-27T16:00:00Z", "outcomes": list(outcomes)}

    brown = [side("Over", "AJ Brown", 77.5, -115), side("Under", "AJ Brown", 77.5, -105)]
    markets = [
        market("player_reception_yds", *brown),
        market("player_receptions", side("Over", "AJ Brown", 5.5, 120)),
        market("player_rush_yds", side("Over", "Kenny Gainwell", 31.5, -110)),
        market("player_pass_yds", side("Over", "Nobody Known", 201.5, -110)),
        market("player_anytime_td", side("Yes", "AJ Brown", None, 150)),
    ]
    return {"bookmakers": [{"key": "book", "markets": markets}]}


def test_rows_have_both_prices_and_mark_unknown_names():
    names = list_names(ROSTER, ["PHI", "HOU"])
    rows = pd.DataFrame(make_rows(answer(), GAME, names, SUNDAY_1PM - pd.Timedelta(hours=1)))
    assert len(rows) == 4
    first = rows.iloc[0]
    assert (first["line"], first["over_price"], first["under_price"]) == (77.5, -115, -105)
    assert rows["matched"].tolist() == [True, True, True, False]


def test_nothing_is_kept_from_after_kickoff():
    assert make_rows(answer(), GAME, {}, SUNDAY_1PM) == []


# --- Secrets ---


class Answer:
    def __init__(self, data, used=10, status=200, text=""):
        self.data, self.status_code, self.text = data, status, text
        self.headers = {} if used is None else {"x-requests-used": str(used)}

    def json(self):
        return self.data


def test_errors_never_include_the_key(monkeypatch):
    def fail(url, params, timeout):
        raise requests.ConnectionError(f"{url}?apiKey={params['apiKey']}")

    monkeypatch.setattr(prop_lines.requests, "get", fail)
    with pytest.raises(LiveDataError) as caught:
        prop_lines.ask("events", KEY)
    assert KEY not in str(caught.value)
    assert caught.value.__context__ is None and caught.value.__cause__ is None

    refused = Answer({}, status=401, text=f'{{"error_code": "INVALID_KEY", "url": "{KEY}"}}')
    monkeypatch.setattr(prop_lines.requests, "get", lambda *a, **k: refused)
    with pytest.raises(LiveDataError, match="401, INVALID_KEY") as caught:
        prop_lines.ask("events", KEY)
    assert KEY not in str(caught.value)


# --- The whole script ---


@pytest.fixture
def setup(repo, monkeypatch):  # noqa: F811
    """A private repo, one game an hour and a half away, and a made-up API."""
    games = pd.DataFrame([GAME])
    state = {"used": 10, "calls": 0}

    def get(url, params, timeout):
        assert params["apiKey"] == KEY
        if url.endswith("/events"):
            event = {"id": "e1", "commence_time": "2026-12-27T18:01:00Z",
                     "away_team": "Houston Texans", "home_team": "Philadelphia Eagles"}  # fmt: skip
            return Answer([event], state["used"])
        state["calls"] += 1
        state["used"] += 4
        return Answer(answer(), state["used"])

    monkeypatch.setattr(prop_lines.requests, "get", get)
    monkeypatch.setattr(save_prop_lines, "FOLDER", repo)
    monkeypatch.setattr(save_prop_lines, "load_games", lambda season: games)
    monkeypatch.setattr(save_prop_lines, "load_roster", lambda season: ROSTER)
    monkeypatch.setattr(save_prop_lines, "code_changed", lambda: True)
    monkeypatch.setattr(save_prop_lines, "utc_now", lambda: eastern("2026-12-27 11:30"))
    monkeypatch.setenv("ODDS_API_KEY", KEY)
    return repo, state


def test_a_run_saves_once_and_prints_no_lines_or_prices(setup, capsys):
    folder, state = setup
    save_prop_lines.run(dry_run=False)
    save_prop_lines.run(dry_run=False)  # already saved today, so this costs nothing
    assert state["calls"] == 1
    assert len(pd.read_csv(folder / "prop_lines.csv")) == 4
    assert git("log", "-1", "--format=%s", folder=folder).strip() == "Save prop lines (1 games)"
    printed = capsys.readouterr().out
    for secret in [KEY, "77.5", "-115", "31.5", "Brown", "Nobody"]:
        assert secret not in printed


def test_a_dry_run_saves_nothing(setup):
    folder, state = setup
    problems = save_prop_lines.run(dry_run=True)
    assert state["calls"] == 1 and not (folder / "prop_lines.csv").exists()
    assert problems == ["1 of 3 names didn't match"]


@pytest.mark.parametrize("changed", [False, None])
def test_a_dry_run_is_free_unless_the_code_changed(setup, monkeypatch, capsys, changed):
    folder, state = setup
    monkeypatch.setattr(save_prop_lines, "code_changed", lambda: changed)
    assert save_prop_lines.run(dry_run=True) == []
    assert state["calls"] == 0 and "Paid check skipped" in capsys.readouterr().out
    save_prop_lines.run(dry_run=False)  # a real run always asks
    assert state["calls"] == 1 and (folder / "prop_lines.csv").exists()


def test_a_free_dry_run_still_notices_an_unlisted_game(setup, monkeypatch):
    monkeypatch.setattr(save_prop_lines, "code_changed", lambda: False)
    monkeypatch.setattr(save_prop_lines, "find_events", lambda *args: {})
    assert "isn't listed" in save_prop_lines.run(dry_run=True)[0]


def test_which_changes_count_as_prop_line_code(repo):  # noqa: F811
    def commit(path):
        (repo / path).parent.mkdir(exist_ok=True)
        with (repo / path).open("a") as file:
            file.write("x\n")
        git("add", ".", folder=repo)
        git("commit", "-m", path, folder=repo)

    def merge(branch):
        git("checkout", "live", folder=repo)
        git("merge", "--no-ff", "--no-edit", branch, folder=repo)
        git("push", "origin", "live:main", folder=repo)

    changed = lambda: save_prop_lines.code_changed(repo)  # noqa: E731
    assert changed() is None  # nothing on GitHub to compare with
    git("push", "origin", "live:main", folder=repo)
    assert changed() is None  # main has no merge yet
    git("checkout", "-b", "page", folder=repo)
    commit("src/page.py")
    assert changed() is False
    git("checkout", "-b", "lines", folder=repo)
    commit("src/prop_lines.py")
    assert changed() is True
    merge("page")
    assert changed() is False
    merge("lines")
    assert changed() is True
    commit("predictions.csv")  # the workflow's own commits don't hide the last merge
    git("push", "origin", "live:main", folder=repo)
    assert changed() is True
    git("checkout", "-b", "later", folder=repo)
    commit("src/page.py")
    assert changed() is False


def test_it_stops_before_the_budget(setup):
    folder, state = setup
    state["used"] = 447
    problems = save_prop_lines.run(dry_run=False)
    assert state["calls"] == 0 and "447 credits" in problems[0]
    state["used"] = 446
    save_prop_lines.run(dry_run=False)
    assert state["calls"] == 1 and state["used"] == 450


def test_a_failed_game_is_tried_again_by_the_next_run(setup, monkeypatch):
    folder, state = setup
    works = prop_lines.requests.get
    monkeypatch.setattr(
        prop_lines.requests, "get",
        lambda url, **k: works(url, **k) if url.endswith("/events") else Answer({}, status=500),
    )  # fmt: skip
    assert "answered 500" in save_prop_lines.run(dry_run=False)[0]
    monkeypatch.setattr(prop_lines.requests, "get", works)
    monkeypatch.setattr(save_prop_lines, "utc_now", lambda: eastern("2026-12-27 12:20"))
    save_prop_lines.run(dry_run=False)
    assert len(pd.read_csv(folder / "prop_lines.csv")) == 4


def test_edited_lines_stop_the_run(setup):
    folder, state = setup
    save_prop_lines.run(dry_run=False)
    path = folder / "prop_lines.csv"
    path.write_text(path.read_text().replace("77.5", "78.5"))
    with pytest.raises(LiveDataError, match="edited"):
        save_prop_lines.run(dry_run=False)


@pytest.mark.parametrize("missing", ["key", "repo"])
def test_a_missing_key_or_repo_is_explained(setup, monkeypatch, tmp_path, missing):
    if missing == "key":
        monkeypatch.delenv("ODDS_API_KEY")
    else:
        monkeypatch.setattr(save_prop_lines, "FOLDER", tmp_path / "nothing")
    with pytest.raises(LiveDataError):
        save_prop_lines.run(dry_run=False)


def test_a_dry_run_still_checks_lines_without_the_private_repo(setup, monkeypatch, tmp_path):
    monkeypatch.setattr(save_prop_lines, "FOLDER", tmp_path / "nothing")
    assert save_prop_lines.NO_COPY in save_prop_lines.run(dry_run=True)
    assert setup[1]["calls"] == 1


def test_a_refused_copy_leaves_an_empty_repo_which_does_not_count(setup, monkeypatch, tmp_path):
    empty = tmp_path / "empty"
    empty.mkdir()
    git("init", folder=empty)
    monkeypatch.setattr(save_prop_lines, "FOLDER", empty)
    assert save_prop_lines.NO_COPY in save_prop_lines.run(dry_run=True)
    with pytest.raises(LiveDataError, match="no copy"):
        save_prop_lines.run(dry_run=False)
    assert setup[1]["calls"] == 1  # the real run spent nothing


# --- The workflow ---


def test_props_cannot_affect_the_daily_job():
    jobs = yaml.safe_load(Path(".github/workflows/update.yml").read_text())["jobs"]
    assert "needs" not in jobs["update"]
    assert "props" not in str(jobs["update"]).lower().replace("props-data", "")
    assert jobs["props"]["continue-on-error"] is True
    assert jobs["props"]["needs"] == "update" and "cancelled" in jobs["props"]["if"]
    assert jobs["props"]["timeout-minutes"] <= 15


def test_the_private_copy_is_ignored_by_git():
    assert "props-data/" in Path(".gitignore").read_text().split()
