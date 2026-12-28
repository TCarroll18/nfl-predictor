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
    EARLY,
    LATE,
    can_afford,
    credits_to_reserve,
    describe_save,
    find_missed,
    find_missing_late,
    find_save,
    late_start,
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
        (["2026-12-26 18:07", "2026-12-27 11:03", "2026-12-27 12:08"], ["18:07", "12:08"]),
        (["2026-12-26 18:07", "2026-12-26 23:50", "2026-12-27 12:08"], ["18:07", "12:08"]),
        (["2026-12-26 18:07", "2026-12-27 12:03", "2026-12-27 12:08"], ["18:07", "12:03"]),  # 11:03 an hour late
        (["2026-12-26 18:07", "2026-12-27 12:08"], ["18:07", "12:08"]),  # 11:03 skipped
        (["2026-12-27 11:03", "2026-12-27 12:08"], ["12:08"]),  # no run the evening before
        (["2026-12-27 12:05", "2026-12-27 12:08"], ["12:05"]),  # 11:03 late
        (["2026-12-27 12:50"], ["12:50"]),  # both late, but in time
        (["2026-12-27 12:56"], []),  # too close to kickoff
        (["2026-12-27 13:05"], []),  # after kickoff
        (["2026-12-26 12:08", "2026-12-26 14:47", "2026-12-26 16:59"], []),  # not yet evening
        (["2026-12-27 00:10", "2026-12-27 12:08"], ["12:08"]),  # evening run past midnight
    ],
)
def test_early_games_are_saved_the_evening_before_and_late_that_morning(runs, expected):
    assert saves(SUNDAY_1PM, *runs) == expected


SATURDAY_EVENING = "2026-12-26 18:07"
SUNDAY_RUNS = [f"2026-12-27 {clock}" for clock in ["07:00", "11:03", "12:08", "14:47", "18:07"]]


@pytest.mark.parametrize(
    "kickoff, late",
    [("13:00", "12:08"), ("14:00", "12:08"), ("15:00", "12:08"), ("15:30", "12:08"),
     ("16:05", "14:47"), ("16:25", "14:47"), ("18:30", "14:47"), ("18:45", "14:47"),
     ("19:00", "18:07"), ("20:20", "18:07"), ("22:15", "18:07")],
)  # fmt: skip
def test_which_run_makes_the_late_save_on_a_sunday(kickoff, late):
    game = eastern(f"2026-12-27 {kickoff}")
    assert saves(game, SATURDAY_EVENING, *SUNDAY_RUNS) == ["18:07", late]


def test_weekday_afternoon_games_use_the_noon_run():
    friday = eastern("2026-12-25 16:30")
    assert saves(friday, "2026-12-24 18:07", "2026-12-25 11:03", "2026-12-25 12:08", "2026-12-25 18:07") == ["18:07", "12:08"]


def test_thursday_games_are_first_saved_at_noon():
    thursday = eastern("2026-12-31 20:15")
    runs = ["2026-12-30 12:08", "2026-12-31 07:00", "2026-12-31 11:03", "2026-12-31 12:08", "2026-12-31 18:07"]
    assert saves(thursday, *runs) == ["12:08", "18:07"]


def test_the_noon_run_only_saves_a_later_game_if_the_evening_one_missed_it():
    assert saves(SUNDAY_NIGHT, SATURDAY_EVENING, *SUNDAY_RUNS) == ["18:07", "18:07"]
    assert saves(SUNDAY_NIGHT, *SUNDAY_RUNS) == ["12:08", "18:07"]
    assert saves(SUNDAY_4PM, *SUNDAY_RUNS) == ["12:08", "14:47"]


def test_a_missed_afternoon_run_leaves_the_early_save():
    runs = [run for run in SUNDAY_RUNS if "14:47" not in run]
    assert saves(SUNDAY_4PM, SATURDAY_EVENING, *runs) == ["18:07"]


def test_times_follow_eastern_time_in_summer_time_too():
    game = eastern("2026-10-18 13:00")
    assert saves(game, "2026-10-18 11:59", "2026-10-18 12:00", "2026-10-18 12:08") == ["12:00"]


def test_morning_games_are_saved_once_the_day_before():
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

# The rest of December 2026, and a January like the coming one.
SCHEDULE = {
    f"{day} {number}": eastern(f"{day} {clock}")
    for day, clocks in {
        "2026-12-24": ["20:15"], "2026-12-25": ["13:00", "16:30", "20:15"],
        "2026-12-26": ["16:30", "20:00"], "2026-12-27": ["13:00"] * 6 + ["16:05", "16:25", "20:20"],
        "2026-12-28": ["20:15"], "2026-12-31": ["20:15"],
        "2027-01-03": ["13:00"] * 11 + ["16:05", "16:25", "20:20"], "2027-01-04": ["20:15"],
        "2027-01-10": ["13:00"] * 11 + ["16:05"] + ["16:25"] * 3 + ["20:20"],
        # The playoffs
        "2027-01-16": ["16:30", "20:00"], "2027-01-17": ["13:00", "16:30", "20:00"], "2027-01-18": ["20:15"],
        "2027-01-23": ["16:30", "20:00"], "2027-01-24": ["15:00", "18:30"], "2027-01-31": ["15:00", "18:30"],
    }.items()
    for number, clock in enumerate(clocks)
}  # fmt: skip
DECEMBER = [game for game in SCHEDULE if game.startswith("2026")]
JANUARY = [game for game in SCHEDULE if game.startswith("2027")]
RUNS = {"11:03": range(7), "12:08": range(7), "14:47": (5, 6), "18:07": (3, 4, 5, 6, 0)}  # Monday is 0


def play(used, start="2026-12-24 18:00", end="2027-01-01", resets=False, missed=()):
    """Go through every scheduled run. Return ({game: the kinds saved}, credits used)."""
    saved, found = {}, {game: [] for game in SCHEDULE}
    now, last_month = eastern(start), 12
    while now < eastern(end):
        for clock, days in RUNS.items():
            run = eastern(f"{now.tz_convert(prop_lines.EASTERN):%Y-%m-%d} {clock}")
            is_off = run.tz_convert(prop_lines.EASTERN).day_of_week not in days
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


def test_every_january_game_gets_both_saves_under_the_cap():
    found, used = play(0, start="2026-12-31 23:00", end="2027-02-01")
    assert len(JANUARY) == 43
    # January 1 has no game, so nothing is saved before the month's own evenings.
    assert all(found[game] == [EARLY, LATE] for game in JANUARY)
    assert used == 43 * 2 * prop_lines.COST == 344 < prop_lines.MOST_CREDITS


def test_with_plenty_of_credits_everything_is_saved():
    found, used = play(172)
    rest = [game for game in DECEMBER if "12-24" not in game]
    assert all(found[game] == [EARLY, LATE] for game in rest)
    assert used < prop_lines.MOST_CREDITS


@pytest.mark.parametrize("extra", [0, 3, 4, 40, 64])
def test_early_saves_go_first_and_never_a_late_one(extra):
    found, used = play(prop_lines.MOST_CREDITS - 17 * 4 - extra)
    assert all(found[game][-1] == LATE for game in DECEMBER)
    assert count(found, EARLY) == extra // 4 and used <= prop_lines.MOST_CREDITS


@pytest.mark.parametrize("left", [0, 3, 4, 11, 40])
def test_a_nearly_empty_budget_only_buys_late_saves(left):
    found, used = play(prop_lines.MOST_CREDITS - left)
    assert count(found, LATE) == left // 4 and count(found, EARLY) == 0
    assert used <= prop_lines.MOST_CREDITS


def test_a_new_month_only_counts_its_own_games():
    late = eastern("2026-12-31 18:07")
    done = {game: SCHEDULE[game] - pd.Timedelta(minutes=30) for game in DECEMBER}
    assert credits_to_reserve(EARLY, SCHEDULE, done, late) == 0  # January isn't kept for
    first = eastern("2027-01-01 11:03")
    assert credits_to_reserve(EARLY, SCHEDULE, done, first) == 4 * 43


def test_a_save_that_falls_in_the_old_month_counts_there():
    game = {"g": eastern("2027-01-01 13:00")}
    # Its early save is in December, and its late one is in January.
    assert credits_to_reserve(EARLY, game, {}, eastern("2026-12-31 12:08")) == 0
    assert can_afford(EARLY, "g", game, {}, 446, eastern("2026-12-31 18:07"))


@pytest.mark.parametrize("resets", [True, False])
def test_no_game_is_lost_whether_or_not_the_count_resets(resets):
    found, used = play(172, end="2027-01-11", resets=resets)
    played = [game for game in SCHEDULE if game < "2027-01-11"]
    assert all(found[game] and found[game][-1] == LATE for game in played)
    assert used <= prop_lines.MOST_CREDITS


def test_a_skipped_morning_run_still_leaves_every_game_saved():
    found, _ = play(prop_lines.MOST_CREDITS - 17 * 4, missed=["12-27 16"])  # 11:03 AM is 16 UTC
    assert all(LATE in found[game] for game in DECEMBER)


def test_a_game_with_nothing_saved_beats_a_second_save():
    games = {"has one": SUNDAY_1PM, "has none": SUNDAY_4PM}
    saved = {"has one": eastern("2026-12-26 18:07")}
    now = eastern("2026-12-27 12:08")
    assert not can_afford(LATE, "has one", games, saved, 446, now)
    assert can_afford(LATE, "has one", games, saved, 442, now)
    assert can_afford(LATE, "has none", games, saved, 446, now)


def test_a_moved_game_needs_new_saves():
    old = eastern("2026-12-20 12:20")
    assert find_save(SUNDAY_4PM, old, eastern("2026-12-26 18:07")) == EARLY
    assert find_save(SUNDAY_4PM, old, eastern("2026-12-27 14:47")) == LATE
    assert credits_to_reserve(EARLY, {"g": SUNDAY_4PM}, {"g": old}, eastern("2026-12-26 12:20")) == 4


def test_a_morning_game_is_kept_for_the_day_before():
    game = {"g": eastern("2026-11-01 09:30")}
    now = eastern("2026-10-30 12:20")
    assert credits_to_reserve(EARLY, game, {}, now) == 4  # saved on October 31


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


def test_a_game_that_was_moved_up_is_never_saved_after_it_starts():
    now = SUNDAY_1PM - pd.Timedelta(minutes=30)
    assert make_rows(answer() | {"commence_time": "2026-12-27T17:00:00Z"}, GAME, {}, now) == []
    assert make_rows(answer() | {"commence_time": "2026-12-27T18:00:00Z"}, GAME, {}, now)


# --- Missing late lines, and when lines were saved ---

NEXT_1PM, NEXT_SUNDAY = eastern("2027-01-03 13:00"), "2027-01-03"
THE_DAY_BEFORE = eastern("2027-01-02 18:11")


@pytest.mark.parametrize(
    "kickoff, last, now, expected",
    [
        (NEXT_1PM, "2027-01-02 18:11", f"{NEXT_SUNDAY} 13:30", ["g"]),
        (NEXT_1PM, "2027-01-02 18:11", f"{NEXT_SUNDAY} 12:56", ["g"]),  # too late to save it
        (NEXT_1PM, "2027-01-02 18:11", f"{NEXT_SUNDAY} 12:20", []),  # still time
        (NEXT_1PM, f"{NEXT_SUNDAY} 12:20", f"{NEXT_SUNDAY} 13:30", []),
        (NEXT_1PM, "2027-01-02 18:11", "2027-01-04 18:07", []),  # only said for a day
        (SUNDAY_1PM, "2026-12-26 18:11", "2026-12-27 13:30", []),  # saved by the old rules
    ],
)
def test_a_missing_late_line_is_marked(kickoff, last, now, expected):
    games = pd.DataFrame({"game_id": ["g"], "kickoff_utc": [kickoff]})
    assert find_missing_late(games, {"g": eastern(last)}, eastern(now)) == expected


def test_a_game_with_nothing_saved_is_reported_as_missed_instead():
    games = pd.DataFrame({"game_id": ["g"], "kickoff_utc": [NEXT_1PM]})
    assert find_missing_late(games, {}, eastern(f"{NEXT_SUNDAY} 13:30")) == []


def test_early_lines_are_never_shown_as_current():
    before, after = eastern(f"{NEXT_SUNDAY} 10:00"), eastern(f"{NEXT_SUNDAY} 15:00")
    late = eastern(f"{NEXT_SUNDAY} 12:20")
    early = describe_save(NEXT_1PM, THE_DAY_BEFORE, before)
    assert early == "Early lines, saved Sat 6:11 PM ET. They may have moved since."
    assert "missing" in describe_save(NEXT_1PM, THE_DAY_BEFORE, after)
    assert describe_save(NEXT_1PM, late, after) == "Lines saved Sun 12:20 PM ET."
    assert describe_save(NEXT_1PM, None, before) == ""
    assert "missing" not in describe_save(SUNDAY_1PM, eastern("2026-12-26 18:11"), after)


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
    monkeypatch.setattr(save_prop_lines, "utc_now", lambda: eastern("2026-12-27 12:10"))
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


def test_nothing_is_paid_for_if_kickoff_arrives_during_the_run(setup, monkeypatch):
    folder, state = setup
    times = iter([eastern("2026-12-27 12:50")])  # the run starts in time, then waits
    monkeypatch.setattr(save_prop_lines, "utc_now", lambda: next(times, eastern("2026-12-27 12:56")))
    problems = save_prop_lines.run(dry_run=False)
    assert problems == ["Too close to kickoff to save 2026_16_HOU_PHI"]
    assert state["calls"] == 0 and not (folder / "prop_lines.csv").exists()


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


@pytest.mark.parametrize("kickoff", ["13:00", "15:00", "16:05", "16:25", "18:30", "20:20"])
def test_both_saves_happen_whatever_runs_late(kickoff):
    game, lateness = eastern(f"2026-12-27 {kickoff}"), [0, 20, 44, 60]
    for evening, first, main, afternoon, night in itertools.product(lateness, repeat=5):
        runs = [
            eastern("2026-12-26 18:07") + pd.Timedelta(minutes=evening),
            eastern("2026-12-27 11:03") + pd.Timedelta(minutes=first),
            max(eastern("2026-12-27 11:13") + pd.Timedelta(minutes=main), eastern("2026-12-27 12:08")),
            eastern("2026-12-27 14:47") + pd.Timedelta(minutes=afternoon),
            eastern("2026-12-27 18:07") + pd.Timedelta(minutes=night),
        ]
        last, times = None, []
        for run in sorted(runs):
            if find_save(game, last, run):
                last = run
                times.append(run)
        assert len(times) == 2 and times[0] < late_start(game) <= times[1]
        assert times[1] - times[0] >= pd.Timedelta(hours=2)  # far enough apart to compare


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
    assert crons == ["0 7 * * *", "3 11 * * *", "13 11 * * *", "47 14 * * 0,6", "7 18 * * 0,1,4,5,6"]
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
