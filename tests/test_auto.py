"""Tests for automatic runs: QB corrections, waiting, and showing failures."""

import json
from pathlib import Path

import pandas as pd
import polars as pl
import pytest
import yaml

from scripts import predict_live, save_final_scores
from scripts.predict_live import check_nothing_newer_on_github, commit_and_push, git
from src.live import (
    LiveDataError,
    NothingToLogYet,
    check_games_are_near,
    check_rosters_are_out,
    make_log_rows,
    pick_qb,
    split_games,
)
from src.overrides import COLUMNS, MISTAKE, OVERRIDES, apply_corrections, check_rows, read_rows
from src.picks import explain_qb
from tests.test_live import (  # noqa: F401 (repo is a fixture)
    NAMES,
    NOW,
    SETTINGS,
    make_games,
    news,
    predict_game,
    repo,
)

HEADER = ",".join(COLUMNS)
OPTIONS = {"PHI": ["a", "b"], "NO": ["b", "c"]}
PLAYING = {"PHI", "NO", "DAL", "NYG"}  # DAL and NYG have kicked off


def check(tmp_path, *lines, header=HEADER):
    path = tmp_path / "overrides.csv"
    path.write_text("\n".join([header, *lines]) + "\n")
    rows, problems = read_rows(path)
    good, bad, mistakes = check_rows(rows, 2026, 16, PLAYING, OPTIONS, NAMES)
    return good, bad, problems + mistakes


# --- Reading the corrections ---


def test_a_good_row(tmp_path):
    assert check(tmp_path, "2026,16,phi, bo ,Al is resting") == (
        {"PHI": ("b", "Al is resting")}, set(), [],
    )  # fmt: skip


def test_other_weeks_and_started_games_are_ignored(tmp_path):
    rows = ["2026,15,PHI,Retired Guy,Old", "2025,16,PHI,Bo,Old", "2026,16,DAL,Anyone,Played"]
    assert check(tmp_path, *rows) == ({}, set(), [])


@pytest.mark.parametrize(
    "row, team, message",
    [
        ("2026,16,PHI,Boo,Typo", "PHI", "isn't one of the team's QBs"),
        ("2026,16,PHI,Cy,Wrong team", "PHI", "isn't one of the team's QBs"),
        ("2026,16,PHI,Bo,", "PHI", "reason is missing"),
        ("2026,16,PHI,Bo", "PHI", "exactly five values"),
        ("2026,16,PHI,Bo,Hurt, I think", "PHI", "exactly five values"),
        ("2026,x,PHI,Bo,Why", "PHI", "must be numbers"),
        ("2026,61,PHI,Bo,Why", "PHI", "doesn't exist"),
        ("2026,16,PHX,Bo,Why", "PHX", "isn't playing"),
    ],
)
def test_a_bad_row_is_ignored_and_the_others_still_count(tmp_path, row, team, message):
    good, bad, problems = check(tmp_path, row, "2026,16,NO,Cy,Fine")
    assert good == {"NO": ("c", "Fine")} and bad == {team}
    assert len(problems) == 1 and message in problems[0] and "line 2" in problems[0]


def test_two_rows_for_one_team_are_both_ignored(tmp_path):
    good, bad, problems = check(tmp_path, "2026,16,PHI,Al,One", "2026,16,PHI,Bo,Two")
    assert good == {} and bad == {"PHI"} and len(problems) == 2


def test_a_missing_file_or_wrong_columns_is_a_problem(tmp_path):
    assert read_rows(tmp_path / "nothing.csv")[1]
    assert check(tmp_path, "2026,16,PHI,Bo", header="season,week,team,qb")[2]


def test_the_real_file_is_readable():
    rows, problems = read_rows(OVERRIDES)
    assert problems == [] and all(None not in row for _, row in rows)


# --- Applying them ---


def correct(team_news, corrections, bad=()):
    picks = {"PHI": pick_qb("PHI", team_news, NAMES)}
    return apply_corrections(picks, corrections, set(bad), {"PHI": team_news}, NAMES)["PHI"]


def is_unconfirmed(pick):
    return explain_qb("; ".join(pick.flags), pick.reason, pick.changed)[1]


def test_a_correction_replaces_the_qb_and_confirms_him():
    pick = correct(news(), {"PHI": ("b", "Al is resting")})
    assert (pick.qb_id, pick.reason, pick.changed) == ("b", "Al is resting", True)
    assert not is_unconfirmed(pick)


def test_a_correction_can_confirm_the_usual_pick():
    doubtful = news(schedule_id="b", last_starter="b")
    assert is_unconfirmed(correct(doubtful, {}))
    pick = correct(doubtful, {"PHI": ("a", "Confirmed")})
    assert pick.qb_id == "a" and not is_unconfirmed(pick)


@pytest.mark.parametrize(
    "changes",
    [{"reports": {"b": "Out"}}, {"reports": {"b": "Doubtful"}},
     {"roster": {"a": "ACT", "b": "RES"}}],
)  # fmt: skip
def test_a_corrected_qb_who_cannot_play_is_replaced(changes):
    pick = correct(news(**changes), {"PHI": ("b", "Al is resting")})
    assert pick.qb_id == "a" and not pick.changed
    assert any("Bo is" in flag for flag in pick.flags) and is_unconfirmed(pick)


def test_a_mistake_marks_the_team_unconfirmed():
    pick = correct(news(), {}, bad=["PHI", "PHX"])
    assert pick.qb_id == "a" and pick.flags == [MISTAKE] and is_unconfirmed(pick)


# --- Waiting ---


@pytest.mark.parametrize("hours, error", [(49, NothingToLogYet), (47, LiveDataError)])
def test_missing_rosters_only_fail_close_to_the_first_game(hours, error):
    _, upcoming = split_games(make_games(), NOW)  # HOU at PHI
    now = upcoming["kickoff_utc"].min() - pd.Timedelta(hours=hours)
    check_rosters_are_out(upcoming, upcoming, pd.DataFrame({"team": ["PHI", "HOU"]}), now)
    with pytest.raises(LiveDataError, match="HOU") as caught:
        check_rosters_are_out(upcoming, upcoming, pd.DataFrame({"team": ["PHI"]}), now)
    assert caught.type is error


def test_missing_rosters_fail_once_the_week_has_started():
    games = make_games()
    week_games = games[games["week"] == 16]
    late = week_games.tail(1).assign(kickoff_utc=NOW + pd.Timedelta(days=4))
    with pytest.raises(LiveDataError) as caught:
        check_rosters_are_out(week_games, late, pd.DataFrame({"team": []}), NOW)
    assert caught.type is LiveDataError


def test_the_offseason_waits():
    _, upcoming = split_games(make_games(), NOW)
    check_games_are_near(upcoming, NOW)
    with pytest.raises(NothingToLogYet):
        check_games_are_near(upcoming, NOW - pd.Timedelta(days=8))


def test_games_about_to_kick_off_are_skipped():
    game = predict_game().to_frame().T
    picks = {team: pick_qb(team, news(), NAMES) for team in ["PHI", "HOU"]}
    for minutes, count in [(4, 0), (6, 1)]:
        now = game["kickoff_utc"].iloc[0] - pd.Timedelta(minutes=minutes)
        rows = make_log_rows(
            game, picks, NAMES, set(), {}, SETTINGS, now, predict_live.AUTO_MARGIN
        )
        assert len(rows) == count


# --- Success and failure ---


def run_main(monkeypatch, result, *options):
    def run(dry_run, auto):
        if isinstance(result, Exception):
            raise result
        return result

    monkeypatch.setattr(predict_live, "run", run)
    monkeypatch.setattr(predict_live.sys, "argv", ["predict_live", *options])
    monkeypatch.setenv("GITHUB_ACTIONS", "true")
    predict_live.main()


def test_waiting_is_a_success(monkeypatch, capsys):
    run_main(monkeypatch, NothingToLogYet("no rosters"), "--auto")
    assert "::error::" not in capsys.readouterr().out
    run_main(monkeypatch, [], "--auto")


@pytest.mark.parametrize(
    "result", [["line 2 was ignored"], LiveDataError("line 2 was ignored"), RuntimeError("line 2 was ignored")]
)
def test_problems_fail_the_run_with_a_message(monkeypatch, capsys, result):
    with pytest.raises(SystemExit) as caught:
        run_main(monkeypatch, result, "--auto")
    assert caught.value.code  # anything but 0 is a failure
    output = capsys.readouterr().out
    assert "::error::" in output and "line 2 was ignored" in output


def test_a_mistyped_option_does_not_start_a_real_run(monkeypatch):
    with pytest.raises(SystemExit, match="Unknown option"):
        run_main(monkeypatch, [], "--dryrun")


def test_a_copy_behind_github_stops(repo):  # noqa: F811
    check_nothing_newer_on_github(repo)  # the branch isn't on GitHub yet
    for number in [1, 2]:
        (repo / "log.csv").write_text("a\n" * number)
        commit_and_push("Log", Path("log.csv"), repo)
    check_nothing_newer_on_github(repo)
    git("reset", "--hard", "HEAD~1", folder=repo)
    with pytest.raises(LiveDataError, match="git pull"):
        check_nothing_newer_on_github(repo)


# --- The other files, and the workflow ---


def test_only_finished_logged_games_are_saved(tmp_path, monkeypatch):
    schedule = pd.DataFrame(
        {"game_id": ["x", "y", "z"], "away_score": [3.0, None, 7.0], "home_score": [0.0, None, 9.0],
         "spread_line": [-3.5, 1.0, 2.0], "total_line": [None, 40.0, 41.0]}
    )  # fmt: skip
    log = tmp_path / "log.csv"
    pd.DataFrame({"game_id": ["x", "y"], "season": 2026}).to_csv(log, index=False)
    monkeypatch.setattr(save_final_scores, "LOG", log)
    monkeypatch.setattr(save_final_scores, "FINAL_SCORES", tmp_path / "scores.json")
    monkeypatch.setattr(
        save_final_scores.nfl, "load_schedules", lambda seasons: pl.from_pandas(schedule)
    )
    save_final_scores.main()
    saved = json.loads((tmp_path / "scores.json").read_text())
    assert saved == {"x": {"score": [3, 0], "spread": -3.5, "total": None}}


def test_workflow_safeguards():
    workflow = yaml.safe_load(Path(".github/workflows/update.yml").read_text())
    assert workflow["concurrency"]["cancel-in-progress"] is False
    job = workflow["jobs"]["update"]
    checkout = job["steps"][0]["with"]
    assert checkout["fetch-depth"] == 0  # all history, or edits go unseen
    assert checkout["ref"] == "${{ inputs.dry_run && github.ref || 'main' }}"
    names = [step.get("name") for step in job["steps"]]
    order = ["Push ratings and scores", "Save wind forecasts", "Log tracked signals"]
    assert [name for name in names if name in order] == order
    commands = " ".join(step.get("run", "") for step in job["steps"])
    assert "--force" not in commands and "|| true" not in commands


def test_a_weather_failure_cannot_block_anything_else():
    jobs = yaml.safe_load(Path(".github/workflows/update.yml").read_text())["jobs"]
    steps = jobs["update"]["steps"]
    weather = next(n for n, step in enumerate(steps) if "save_forecasts" in step.get("run", ""))
    # Picks (with their margins and totals) and final results are pushed before it starts.
    earlier = " ".join(step.get("run", "") for step in steps[:weather])
    for command in ["predict_live", "save_final_scores", "save_last_run", "git push origin HEAD:main"]:
        assert command in earlier
    # Whatever comes after it runs even if it fails, and it can't use up the job's time.
    assert all("!cancelled()" in step["if"] for step in steps[weather + 1 :])
    assert steps[weather]["timeout-minutes"] <= 5 < jobs["update"]["timeout-minutes"]
    # Prop lines are in a second job that starts even if the first one failed.
    assert "!cancelled()" in jobs["props"]["if"]
    lines = next(s for s in jobs["props"]["steps"] if "save_prop_lines" in s.get("run", ""))
    assert "!cancelled()" in lines["if"]
