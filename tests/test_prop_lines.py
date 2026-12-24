"""Tests for saving prop lines. They use made-up lines and no internet."""

import itertools
from pathlib import Path

import pandas as pd
import pytest
import requests
import yaml

from scripts import save_prop_lines
from scripts.predict_live import git
from src import prop_lines
from src.live import LiveDataError
from src.prop_lines import (
    EVENING,
    ONE,
    UPDATE,
    can_afford,
    credits_to_reserve,
    find_missed,
    find_save,
    list_names,
    make_rows,
    match_player,
    simplify,
)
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
        if find_save(kickoff, last, eastern(run)):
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
        # Saturday evening is an extra save, made once, and Sunday's still happens.
        (["2026-12-26 18:07", "2026-12-26 23:50", "2026-12-27 11:30"], ["18:07", "11:30"]),
        (["2026-12-26 18:07", "2026-12-27 11:30", "2026-12-27 12:20"], ["18:07", "11:30"]),
        (["2026-12-26 18:07", "2026-12-27 12:20"], ["18:07", "12:20"]),  # 11:30 skipped
        (["2026-12-26 12:20", "2026-12-26 16:59"], []),  # not yet evening
        (["2026-12-27 00:10", "2026-12-27 11:30"], ["11:30"]),  # evening run past midnight
        (["2026-12-27 07:00", "2026-12-27 11:30"], ["11:30"]),
    ],
)
def test_early_games_are_saved_the_evening_before_and_on_the_day(runs, expected):
    assert saves(SUNDAY_1PM, *runs) == expected


@pytest.mark.parametrize(
    "kickoff, is_early",
    [("12:29", False), ("12:30", True), ("13:00", True), ("14:00", True), ("14:01", False)],
)
def test_which_games_are_early(kickoff, is_early):
    game = eastern(f"2026-12-27 {kickoff}")
    assert prop_lines.is_early(game) == is_early
    assert (find_save(game, None, eastern("2026-12-27 11:30")) == ONE) == is_early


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


# --- The budget ---

# The rest of December 2026 and the first week of January.
SCHEDULE = {
    f"{day} {number}": eastern(f"{day} {clock}")
    for day, clocks in {
        "2026-12-24": ["20:15"], "2026-12-25": ["13:00", "16:30", "20:15"],
        "2026-12-26": ["16:30", "20:00"], "2026-12-27": ["13:00"] * 6 + ["16:05", "16:25", "20:20"],
        "2026-12-28": ["20:15"], "2026-12-31": ["20:15"],
        "2027-01-03": ["13:00"] * 11 + ["16:05", "16:25", "20:20"], "2027-01-04": ["20:15"],
        "2027-01-10": ["13:00"] * 16,
    }.items()
    for number, clock in enumerate(clocks)
}  # fmt: skip
DECEMBER = [game for game in SCHEDULE if game.startswith("2026")]


def play(used, start="2026-12-24 18:00", end="2027-01-01", resets=False, missed=()):
    """Go through every scheduled run. Return ({game: the kinds saved}, credits used)."""
    saved, found = {}, {game: [] for game in SCHEDULE}
    now, last_month = eastern(start), 12
    while now < eastern(end):
        for clock in ["11:30", "12:20", "18:07"]:
            run = eastern(f"{now.tz_convert(prop_lines.EASTERN):%Y-%m-%d} {clock}")
            is_off = clock == "18:07" and run.day_of_week in (1, 2)  # no evening run Tue and Wed
            if run < eastern(start) or is_off or f"{run:%m-%d %H}" in missed:
                continue
            if resets and run.month != last_month:
                used, last_month = 0, run.month
            due = [(find_save(k, saved.get(g), run), g) for g, k in SCHEDULE.items()]
            due = [(kind, g) for kind, g in due if kind]
            for kind, game in sorted(due, key=lambda d: (prop_lines.KINDS.index(d[0]), d[1] in saved)):
                if can_afford(kind, game, SCHEDULE, saved, used, run):
                    used += prop_lines.COST
                    saved[game] = run
                    found[game].append(kind)
        now += pd.Timedelta(days=1)
    return found, used


def count(found, kind):
    return sum(kinds.count(kind) for kinds in found.values())


def test_with_plenty_of_credits_everything_is_saved():
    found, used = play(172)
    assert all(ONE in found[game] for game in DECEMBER if "12-24" not in game)
    early = [game for game in DECEMBER if prop_lines.is_early(SCHEDULE[game])]
    assert len(early) == 7 and all(found[game] == [EVENING, ONE] for game in early)
    assert found["2026-12-27 8"] == [ONE, UPDATE]  # Sunday night
    assert used < prop_lines.MOST_CREDITS


@pytest.mark.parametrize(
    "spare, evenings, updates",
    [
        (17 * 4, 0, 0),  # exactly one save each
        (17 * 4 + 3, 0, 0),  # not enough for another
        (17 * 4 + 4, 1, 0),  # the first extra goes to an evening before
        (17 * 4 + 7 * 4, 7, 0),
        (17 * 4 + 7 * 4 + 4, 7, 1),  # only then an update
    ],
)
def test_updates_go_first_then_evenings_and_never_an_only_save(spare, evenings, updates):
    found, used = play(prop_lines.MOST_CREDITS - spare)
    assert all(ONE in found[game] for game in DECEMBER)
    assert (count(found, EVENING), count(found, UPDATE)) == (evenings, updates)
    assert used <= prop_lines.MOST_CREDITS


@pytest.mark.parametrize("left", [0, 3, 4, 11, 40])
def test_a_nearly_empty_budget_only_buys_only_saves(left):
    found, used = play(prop_lines.MOST_CREDITS - left)
    assert sum(len(kinds) for kinds in found.values()) == left // 4
    assert count(found, ONE) == left // 4 and used <= prop_lines.MOST_CREDITS


def test_a_new_month_only_counts_its_own_games():
    late = eastern("2026-12-31 18:07")
    done = {game: SCHEDULE[game] - pd.Timedelta(hours=1) for game in DECEMBER}
    assert credits_to_reserve(UPDATE, SCHEDULE, done, late) == 0  # January isn't kept for
    first = eastern("2027-01-01 11:30")
    assert credits_to_reserve(EVENING, SCHEDULE, done, first) == 4 * 31
    assert credits_to_reserve(UPDATE, SCHEDULE, done, first) == 4 * (31 + 27)


def test_a_save_that_falls_in_the_old_month_counts_there():
    game = {"g": eastern("2027-01-01 13:00")}
    now = eastern("2026-12-31 12:20")
    # Its evening-before save is in December, and its own one is in January.
    assert credits_to_reserve(UPDATE, game, {}, now) == 4
    assert credits_to_reserve(EVENING, game, {}, now) == 0
    assert can_afford(EVENING, "g", game, {}, 446, eastern("2026-12-31 18:07"))


@pytest.mark.parametrize("resets", [True, False])
def test_no_january_game_is_lost_whether_or_not_the_count_resets(resets):
    found, used = play(172, end="2027-01-11", resets=resets)
    assert all(ONE in kinds for kinds in found.values())
    assert used <= prop_lines.MOST_CREDITS


def test_a_skipped_morning_run_still_leaves_every_game_saved():
    found, _ = play(prop_lines.MOST_CREDITS - 17 * 4, missed=["12-27 16"])  # 11:30 AM is 16 UTC
    assert all(ONE in found[game] for game in DECEMBER)


def test_a_game_with_nothing_saved_beats_a_second_save():
    games = {"has one": SUNDAY_1PM, "has none": SUNDAY_4PM}
    saved = {"has one": eastern("2026-12-26 18:07")}
    now = eastern("2026-12-27 11:30")
    assert not can_afford(ONE, "has one", games, saved, 446, now)
    assert can_afford(ONE, "has one", games, saved, 442, now)
    assert can_afford(ONE, "has none", games, saved, 446, now)


def test_a_moved_game_needs_a_new_save():
    old = {"g": eastern("2026-12-20 12:20")}
    assert find_save(SUNDAY_4PM, old["g"], eastern("2026-12-27 12:20")) == ONE
    assert credits_to_reserve(EVENING, {"g": SUNDAY_4PM}, old, eastern("2026-12-26 12:20")) == 4


def test_a_morning_game_is_kept_for_the_day_before():
    game = {"g": eastern("2026-11-01 09:30")}
    now = eastern("2026-10-30 12:20")
    assert credits_to_reserve(EVENING, game, {}, now) == 4  # saved on October 31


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


def test_only_a_branch_that_changed_this_code_pays(repo):  # noqa: F811
    def commit(path):
        (repo / path).parent.mkdir(exist_ok=True)
        (repo / path).write_text("x\n")
        git("add", ".", folder=repo)
        git("commit", "-m", path, folder=repo)

    assert save_prop_lines.code_changed(repo) is None  # nothing on GitHub to compare with
    git("push", "origin", "live:main", folder=repo)
    git("checkout", "-b", "page", folder=repo)
    commit("src/page.py")
    assert save_prop_lines.code_changed(repo) is False
    git("checkout", "-b", "lines", folder=repo)
    commit("src/prop_lines.py")
    assert save_prop_lines.code_changed(repo) is True
    git("checkout", "live", folder=repo)
    git("merge", "--no-ff", "--no-edit", "lines", folder=repo)
    git("push", "origin", "live:main", folder=repo)
    assert save_prop_lines.code_changed(repo) is False  # already checked on the branch


def test_it_stops_at_the_cap_even_for_an_only_save(setup):
    folder, state = setup
    state["used"] = 447
    problems = save_prop_lines.run(dry_run=False)
    assert state["calls"] == 0 and "No credits left" in problems[0] and "447" in problems[0]
    state["used"] = 446
    assert "No credits" not in str(save_prop_lines.run(dry_run=False))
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


# --- Late runs, manual runs and the run that waits ---


@pytest.mark.parametrize("kickoff, expected", [(SUNDAY_1PM, 2), (SUNDAY_4PM, 1), (SUNDAY_NIGHT, 2)])
def test_every_game_is_saved_as_often_whatever_runs_late(kickoff, expected):
    """1 PM games: the evening before and once on the day. Night games: noon and evening."""
    lateness = [0, 20, 44, 60]
    for evening, first, main, night in itertools.product(lateness, repeat=4):
        runs = [
            eastern("2026-12-26 18:07") + pd.Timedelta(minutes=evening),
            eastern("2026-12-27 11:03") + pd.Timedelta(minutes=first),
            max(eastern("2026-12-27 11:13") + pd.Timedelta(minutes=main), eastern("2026-12-27 12:08")),
            eastern("2026-12-27 18:07") + pd.Timedelta(minutes=night),
        ]
        clocks = [f"{run.tz_convert('America/New_York'):%Y-%m-%d %H:%M}" for run in sorted(runs)]
        assert len(saves(kickoff, *clocks)) == expected


@pytest.mark.parametrize(
    "runs",
    [
        ["11:03", "11:40", "12:08"],  # a manual run during the wait
        ["11:50", "12:08"],  # the 11:03 run starts after the 11:13 one, during its wait
        ["12:08", "12:13"],  # both are ready at 12:08, so one waits for the other
        ["12:08", "12:13", "12:18"],  # and a manual run as well
    ],
)
def test_runs_that_meet_at_noon_pay_once_for_each_game(runs):
    runs = [f"2026-12-27 {clock}" for clock in runs]
    for kickoff in [SUNDAY_1PM, SUNDAY_4PM, SUNDAY_NIGHT]:
        assert len(saves(kickoff, *runs)) == 1


# --- The workflow ---


def test_props_cannot_affect_the_daily_job():
    jobs = yaml.safe_load(Path(".github/workflows/run.yml").read_text())["jobs"]
    assert "needs" not in jobs["update"]
    assert "props" not in str(jobs["update"]).lower().replace("props-data", "")
    assert jobs["props"]["continue-on-error"] is True
    assert jobs["props"]["needs"] == "update" and "cancelled" in jobs["props"]["if"]
    assert jobs["props"]["timeout-minutes"] <= 15


def test_only_the_morning_run_never_asks_for_lines():
    workflow = yaml.safe_load(Path(".github/workflows/update.yml").read_text())
    triggers = workflow.get("on", workflow.get(True))  # YAML reads "on" as True
    crons = [entry["cron"] for entry in triggers["schedule"]]
    assert crons == ["0 7 * * *", "3 11 * * *", "13 11 * * *", "7 18 * * 0,1,4,5,6"]
    workflow = yaml.safe_load(Path(".github/workflows/run.yml").read_text())
    steps = [step for job in workflow["jobs"].values() for step in job["steps"]]
    paying = [step for step in steps if "save_prop_lines" in step.get("run", "")]
    # The schedule's own text must match, or the morning run would start paying.
    assert len(paying) == 1 and f"github.event.schedule != '{crons[0]}'" in paying[0]["if"]
    others = [step for step in steps if step is not paying[0]]
    assert "github.event.schedule" not in str(others)  # it does everything else
    assert not any("ODDS_API_KEY" in str(step) for step in others)


@pytest.mark.parametrize("clock", ["07:00", "07:50", "10:59"])
def test_nothing_is_due_in_the_morning_either(clock):
    for kickoff in [SUNDAY_1PM, SUNDAY_4PM, SUNDAY_NIGHT, eastern("2026-12-27 09:30")]:
        assert find_save(kickoff, None, eastern(f"2026-12-27 {clock}")) is None


def test_the_private_copy_is_ignored_by_git():
    assert "props-data/" in Path(".gitignore").read_text().split()
