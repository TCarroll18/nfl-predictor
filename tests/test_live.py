"""Tests for live predictions. They use made-up data and a temporary Git repo."""

import json
from pathlib import Path

import numpy as np
import pandas as pd
import polars as pl
import pytest

from scripts import predict_live
from scripts.predict_live import (
    check_code_is_committed,
    check_log_is_untouched,
    commit_and_push,
    confirm_qbs,
    git,
)
from src import live
from src.details import DETAILS, build_details
from src.live import (
    LiveDataError,
    NothingToLogYet,
    QbNews,
    SnapsNotOut,
    add_utc_kickoff,
    append_to_log,
    change_qb,
    check_age,
    first_dropback_starters,
    gather_qb_news,
    keep_finished_games,
    make_log_rows,
    pick_qb,
    predict,
    predictions_that_count,
    split_games,
    use_play_by_play_starters,
)
from src.live_scores import SCORE_LOG, load_frozen, make_score_rows, predict_live_totals

SETTINGS = live.load_settings()
NAMES = {"a": "Al", "b": "Bo", "c": "Cy"}
LIMITED = "Limited Participation in Practice"
NOW = pd.Timestamp("2026-12-24 18:00", tz="UTC")


def make_games():
    """Two finished games, one being played now, and two later ones."""
    games = pd.DataFrame(
        {
            "game_id": ["g1", "g2", "g3", "g4", "g5"],
            "season": 2026,
            "week": [15, 15, 16, 16, 17],
            "kickoff": pd.to_datetime(
                [
                    "2026-12-20 13:00",
                    "2026-12-20 16:25",
                    "2026-12-24 12:30",
                    "2026-12-24 20:15",
                    "2027-01-03 13:00",
                ]
            ),
            "home_team": ["PHI", "NO", "DAL", "PHI", "PHI"],
            "away_team": ["HOU", "MIA", "NYG", "HOU", "DAL"],
            "home_score": [20.0, 10.0, None, None, None],
            "away_score": [17.0, 13.0, None, None, None],
            "home_qb_id": ["a", "b", "b", "a", "a"],
            "away_qb_id": ["b", "c", "c", "b", "c"],
            "home_qb_name": "x",
            "away_qb_name": "x",
            "neutral_site": False,
            "home_rest": 7,
            "away_rest": 7,
            "home_moneyline": [100, 100, 100, 294, None],
            "away_moneyline": [100, 100, 100, -368, None],
            "spread_line": [0, 0, 0, -7, None],
        }
    )
    return add_utc_kickoff(games)


def make_plays(rows):
    """Each row is (game, team with the ball, who dropped back)."""
    plays = pd.DataFrame(rows, columns=["game_id", "posteam", "passer_id"])
    opponents = {"PHI": "HOU", "HOU": "PHI", "NO": "MIA", "MIA": "NO"}
    return plays.assign(
        defteam=plays["posteam"].map(opponents), season=2026, two_point_attempt=0, sack=0, qb_hit=0, qb_scramble=0,
        rush=0, success=1, qb_epa=0.1, epa=0.1, wp=0.5, **{"pass": 1},
    )


PLAYS = make_plays(
    [("g1", "PHI", "a"), ("g1", "HOU", "b"), ("g2", "NO", "b"), ("g2", "MIA", "c")]
)
# Matchups are measured against 2015, so include a game from then.
PLAYS = pd.concat([PLAYS, make_plays([("g0", "PHI", "a")]).assign(season=2015)])
# Runs too, so every team has a run success rate.
PLAYS = pd.concat([PLAYS, PLAYS.assign(**{"pass": 0}, rush=1)], ignore_index=True)
SNAPS = pd.DataFrame(
    {
        "game_id": ["g1", "g1", "g2", "g2"],
        "team": ["PHI", "HOU", "NO", "MIA"],
        "player_id": ["p", "h", "n", "m"],
        "group": "receivers",
        "share": 0.9,
    }
)


# --- Choosing the games ---


def test_kickoff_is_converted_from_eastern_to_utc():
    kickoffs = add_utc_kickoff(
        pd.DataFrame({"kickoff": pd.to_datetime(["2026-12-24 20:15", "2026-09-13 13:00"])})
    )["kickoff_utc"]
    assert kickoffs[0] == pd.Timestamp("2026-12-25 01:15", tz="UTC")  # winter
    assert kickoffs[1] == pd.Timestamp("2026-09-13 17:00", tz="UTC")  # summer time


def test_only_unstarted_games_this_week_are_predicted():
    started, upcoming = split_games(make_games(), NOW)
    assert list(started["game_id"]) == ["g1", "g2", "g3"]
    assert list(upcoming["game_id"]) == ["g4"]


def test_next_seasons_schedule_does_not_change_the_current_week():
    games = make_games()
    next_season = games.tail(1).assign(
        game_id="g6", season=2027, week=1,
        kickoff_utc=pd.Timestamp("2027-09-12 17:00", tz="UTC"),
    )
    _, upcoming = split_games(pd.concat([games, next_season]), NOW)
    assert list(upcoming["game_id"]) == ["g4"]


def test_no_games_left_stops():
    with pytest.raises(LiveDataError):
        split_games(make_games(), pd.Timestamp("2027-06-01", tz="UTC"))


def test_unneeded_unfinished_game_is_left_out():
    started, upcoming = split_games(make_games(), NOW)
    finished = keep_finished_games(started, upcoming, PLAYS, SNAPS)
    assert list(finished["game_id"]) == ["g1", "g2"]


@pytest.mark.parametrize("missing", ["score", "plays", "snap counts"])
def test_missing_data_for_a_predicted_team_stops(missing):
    started, upcoming = split_games(make_games(), NOW)
    plays, snaps = PLAYS, SNAPS
    if missing == "score":
        started = started.assign(home_score=np.nan)
    elif missing == "plays":
        plays = plays[plays["posteam"] != "PHI"]
    else:
        snaps = snaps[snaps["team"] != "PHI"]
    with pytest.raises(LiveDataError, match=f"g1 .PHI.*{missing}"):
        keep_finished_games(started, upcoming, plays, snaps)


TUESDAY_7AM = pd.Timestamp("2026-12-22 12:00", tz="UTC")


def monday_night(**changes):
    """PHI played on Monday night, and plays again this week."""
    games = make_games()
    kickoff = pd.Timestamp("2026-12-22 01:15", tz="UTC")  # Monday, 8:15 PM Eastern
    games.loc[games["game_id"] == "g1", "kickoff_utc"] = kickoff
    started, upcoming = split_games(games, NOW)
    return started.assign(**changes), upcoming


@pytest.mark.parametrize("time", ["12:00", "16:03", "17:04"])  # 7:00, 11:03, 12:04 Eastern
def test_last_nights_snap_counts_can_be_late_in_the_morning(time):
    now = pd.Timestamp(f"2026-12-22 {time}", tz="UTC")
    with pytest.raises(SnapsNotOut):
        keep_finished_games(*monday_night(), PLAYS, SNAPS[SNAPS["team"] != "PHI"], now)


def test_snap_counts_still_missing_at_the_1208_update_fail():
    now = pd.Timestamp("2026-12-22 17:08", tz="UTC")
    with pytest.raises(LiveDataError) as error:
        keep_finished_games(*monday_night(), PLAYS, SNAPS[SNAPS["team"] != "PHI"], now)
    assert not isinstance(error.value, NothingToLogYet)


@pytest.mark.parametrize("also_missing", ["score", "plays", "an older game"])
def test_other_missing_data_still_fails_in_the_morning(also_missing):
    started, upcoming = monday_night()
    plays, now = PLAYS, TUESDAY_7AM
    if also_missing == "score":
        started = started.assign(home_score=np.nan)
    elif also_missing == "plays":
        plays = plays[plays["posteam"] != "PHI"]
    else:
        now += pd.Timedelta(days=1)
    with pytest.raises(LiveDataError) as error:
        keep_finished_games(started, upcoming, plays, SNAPS[SNAPS["team"] != "PHI"], now)
    assert not isinstance(error.value, NothingToLogYet)


def test_late_snap_counts_count_as_a_success_with_a_notice(monkeypatch, capsys):
    def run(dry_run, auto):
        raise SnapsNotOut("Last night's snap counts aren't out yet.")

    monkeypatch.setattr(predict_live, "run", run)
    monkeypatch.setattr(predict_live.sys, "argv", ["predict_live", "--auto"])
    monkeypatch.setenv("GITHUB_ACTIONS", "true")
    predict_live.main()  # sys.exit would fail this test
    assert "::notice::No new picks: Last night's snap counts" in capsys.readouterr().out


def test_old_or_undated_data_stops():
    check_age("injury", NOW - pd.Timedelta(hours=35), NOW)
    with pytest.raises(LiveDataError, match="stale"):
        check_age("injury", NOW - pd.Timedelta(hours=37), NOW)
    with pytest.raises(LiveDataError):
        check_age("injury", None, NOW)


# --- Starting quarterbacks ---


def test_first_dropback_ignores_players_who_are_not_qbs():
    plays = make_plays([("g1", "PHI", "rb"), ("g1", "PHI", "a"), ("g1", "PHI", "b")])
    assert first_dropback_starters(plays, {"a", "b"}) == {("g1", "PHI"): "a"}


def test_play_by_play_starters_replace_the_schedule_only_from_2023():
    games = make_games().head(2).assign(season=[2022, 2026])
    starters = {("g2", "NO"): "a", ("g2", "MIA"): "c"}
    fixed = use_play_by_play_starters(games, starters, NAMES)
    assert list(fixed["home_qb_id"]) == ["a", "a"]  # g1 unchanged, g2 was "b"
    assert fixed["home_qb_name"][1] == "Al"
    with pytest.raises(LiveDataError):
        use_play_by_play_starters(games, {}, NAMES)


def news(**changes):
    values = {
        "depth": ["a", "b"],
        "schedule_id": "a",
        "last_starter": "a",
        "reports": {},
        "roster": {"a": "ACT", "b": "ACT"},
    }
    return QbNews(**(values | changes))


def test_an_ordinary_starter_has_no_flags():
    pick = pick_qb("PHI", news(), NAMES)
    assert (pick.qb_id, pick.reason, pick.flags) == ("a", "depth chart #1", [])


@pytest.mark.parametrize(
    "changes",
    [
        {"reports": {"a": "Out"}},
        {"reports": {"a": "Doubtful"}},
        {"roster": {"a": "RES", "b": "ACT"}},
    ],
)
def test_unavailable_qbs_are_skipped(changes):
    pick = pick_qb("PHI", news(**changes), NAMES)
    assert pick.qb_id == "b"
    assert "#2 (Al is" in pick.reason
    assert len(pick.flags) == 2  # the schedule disagrees, and he's a new starter


@pytest.mark.parametrize(
    "changes, flag",
    [
        ({"schedule_id": "b"}, "schedule says Bo"),
        ({"schedule_id": None}, "schedule says nobody"),
        ({"reports": {"a": "Questionable"}}, "Questionable"),
        ({"reports": {"a": np.nan}}, "no final injury status"),
        ({"reports": {"a": None}, "practice": {"a": LIMITED}}, "no final injury status"),
        ({"roster": {"b": "ACT"}}, "not on the active roster"),
        ({"last_starter": "b"}, "last game: Bo"),
    ],
)
def test_each_flag(changes, flag):
    assert pick_qb("PHI", news(**changes), NAMES).flags == [flag]


def test_a_qb_who_practiced_fully_needs_no_final_status():
    full = news(reports={"a": np.nan}, practice={"a": live.FULL_PRACTICE})
    assert pick_qb("PHI", full, NAMES).flags == []


def test_nobody_available():
    pick = pick_qb("PHI", news(reports={"a": "Out", "b": "Out"}), NAMES)
    assert pick.qb_id is None and pick.flags


def test_choosing_a_ruled_out_qb_is_flagged():
    team_news = news(reports={"a": "Out"})
    pick = change_qb(pick_qb("PHI", team_news, NAMES), "a", "He says so", team_news, NAMES)
    assert pick.changed and "he is Out" in pick.flags
    assert pick.depth_id == "b" and pick.schedule_id == "a"


def test_qb_news_uses_the_latest_depth_chart_and_the_real_last_starter():
    started, upcoming = split_games(make_games(), NOW)
    finished = started.head(2).assign(home_qb_id=["c", "b"])
    depth = pd.DataFrame(
        {
            "dt": ["2026-12-01", "2026-12-24", "2026-12-24", "2026-12-24"],
            "team": ["PHI", "PHI", "PHI", "HOU"],
            "gsis_id": ["c", "b", "a", "b"],
            "player_name": "x",
            "pos_abb": "QB",
            "pos_rank": [1, 2, 1, 1],
        }
    )
    injuries = pd.DataFrame({"team": ["PHI"], "gsis_id": ["a"], "report_status": ["Out"],
                             "practice_status": [None]})  # fmt: skip
    rosters = pd.DataFrame({"team": ["PHI", "HOU"], "gsis_id": ["a", "b"], "status": "ACT"})
    result = gather_qb_news(upcoming, finished, depth, injuries, rosters)
    assert result["PHI"].depth == ["a", "b"]
    assert result["PHI"].last_starter == "c"
    assert result["PHI"].reports == {"a": "Out"}
    for name, broken in [("depth", depth), ("rosters", rosters)]:
        tables = {"depth": depth, "injuries": injuries, "rosters": rosters}
        tables[name] = broken[broken["team"] != "HOU"]
        with pytest.raises(LiveDataError, match="HOU"):
            gather_qb_news(upcoming, finished, **tables)


def answer_with(monkeypatch, *answers):
    answers = iter(answers)
    monkeypatch.setattr("builtins.input", lambda _: next(answers))


def test_confirming(monkeypatch):
    team_news = {"PHI": news()}
    picks = {"PHI": pick_qb("PHI", team_news["PHI"], NAMES)}
    options = {"PHI": ["a", "b"]}

    answer_with(monkeypatch, "typo", "phi", "2", "Coach said so", "yes")
    confirmed = confirm_qbs(picks, team_news, options, NAMES)["PHI"]
    assert (confirmed.qb_id, confirmed.reason, confirmed.changed) == ("b", "Coach said so", True)

    answer_with(monkeypatch, "quit")
    assert confirm_qbs(picks, team_news, options, NAMES) is None

    answer_with(monkeypatch, "PHI", "9", "PHI", "2", "", "yes")  # bad number, no reason
    assert confirm_qbs(picks, team_news, options, NAMES)["PHI"].qb_id == "a"


def test_the_saints_can_be_changed(monkeypatch):
    """Their team code is NO, so "no" must not mean stop."""
    team_news = {"NO": news()}
    picks = {"NO": pick_qb("NO", team_news["NO"], NAMES)}
    answer_with(monkeypatch, "NO", "2", "Named the starter", "yes")
    confirmed = confirm_qbs(picks, team_news, {"NO": ["a", "b"]}, NAMES)
    assert confirmed["NO"].qb_id == "b"


def test_yes_is_refused_while_a_team_has_no_qb(monkeypatch):
    team_news = {"PHI": news(reports={"a": "Out", "b": "Out"})}
    picks = {"PHI": pick_qb("PHI", team_news["PHI"], NAMES)}
    answer_with(monkeypatch, "yes", "quit")
    assert confirm_qbs(picks, team_news, {"PHI": ["a", "b"]}, NAMES) is None


# --- Predicting ---


def predict_game(plays=PLAYS, statuses=None, qb="a"):
    started, upcoming = split_games(make_games(), NOW)
    finished = keep_finished_games(started, upcoming, plays, SNAPS)
    statuses = statuses or {}
    keys = {(2026, w, t): {} for w in (15, 16) for t in ("PHI", "HOU", "NO", "MIA")}
    upcoming = upcoming.assign(home_qb_id=qb)
    return predict(finished, upcoming, plays, SNAPS, keys | statuses, SETTINGS).iloc[0]


def test_made_up_results_do_not_affect_predictions(monkeypatch):
    before = predict_game()
    real = live.make_placeholders

    def changed(upcoming, kinds):
        table = real(upcoming, kinds)
        return table.assign(**{c: 5.0 for c in table if c.startswith("off_")})

    monkeypatch.setattr(live, "make_placeholders", changed)
    after = predict_game()
    for name in live.PROBABILITIES:
        assert after[name] == before[name]


def test_an_injured_regular_does_not_move_the_default():
    healthy = predict_game(statuses={(2026, 16, "PHI"): {"p": 0.0}})
    hurt = predict_game(statuses={(2026, 16, "PHI"): {"p": 1.0}})
    assert hurt["default_home_prob"] == healthy["default_home_prob"]
    assert hurt["challenger_home_prob"] < healthy["challenger_home_prob"]
    assert hurt["chosen_home_prob"] < healthy["chosen_home_prob"]


def test_a_new_qb_moves_every_model():
    usual, backup = predict_game(), predict_game(qb="unknown")
    for name in live.PROBABILITIES:
        assert backup[name] < usual[name]


# --- The log ---


def make_rows(now=NOW):
    prediction = predict_game().to_frame().T
    picks = {team: pick_qb(team, news(), NAMES) for team in ["PHI", "HOU"]}
    return make_log_rows(prediction, picks, NAMES, {"PHI"}, {"code_commit": "abc"}, SETTINGS, now)


def test_log_row():
    row = make_rows().iloc[0]
    assert row["logged_at_utc"] == "2026-12-24T18:00:00Z"
    assert row["kickoff_utc"] == "2026-12-25T01:15:00Z"
    for model in ["chosen", "default", "challenger"]:
        assert row[f"{model}_version"] == SETTINGS[model]["version"]
        assert 0 < row[f"{model}_home_prob"] < 1
    assert row["home_final_injury_statuses"] and not row["away_final_injury_statuses"]
    assert not any("score" in c or "correct" in c or "accura" in c for c in row.index)


def test_games_that_kicked_off_while_confirming_are_not_logged():
    assert make_rows(pd.Timestamp("2026-12-25 01:15", tz="UTC")).empty


def test_log_only_grows_and_the_last_row_before_kickoff_counts(tmp_path):
    path = tmp_path / "predictions" / "log.csv"
    append_to_log(path, make_rows())
    first = path.read_text()
    append_to_log(path, make_rows(NOW + pd.Timedelta(hours=2)))
    assert path.read_text().startswith(first)

    log = pd.read_csv(path)
    late = log.tail(1).assign(logged_at_utc="2026-12-25T01:15:00Z")  # at kickoff
    counted = predictions_that_count(pd.concat([log, late]))
    assert list(counted["logged_at_utc"]) == ["2026-12-24T20:00:00Z"]

    with pytest.raises(LiveDataError):
        append_to_log(path, make_rows().drop(columns="week"))


@pytest.fixture
def repo(tmp_path):
    """A repo with a second local repo standing in for GitHub."""
    folder = tmp_path / "work"
    folder.mkdir()
    git("init", "--bare", str(tmp_path / "github.git"), folder=folder)
    git("init", "-b", "live", folder=folder)
    git("config", "user.name", "Test", folder=folder)
    git("config", "user.email", "test@example.com", folder=folder)
    git("remote", "add", "origin", str(tmp_path / "github.git"), folder=folder)
    (folder / "src").mkdir()
    (folder / "src" / "code.py").write_text("x = 1\n")
    git("add", ".", folder=folder)
    git("commit", "-m", "start", folder=folder)
    return folder


LOG = Path("log.csv")


def test_only_the_log_is_committed_and_pushed(repo):
    (repo / LOG).write_text("a\n1\n")
    (repo / "other.txt").write_text("unrelated")
    git("add", "other.txt", folder=repo)
    commit, branch = commit_and_push("Log", LOG, repo)
    assert branch == "live"
    assert git("show", "--name-only", "--format=", commit, folder=repo).split() == ["log.csv"]
    assert git("ls-remote", "origin", "live", folder=repo).startswith(commit)


def test_failed_push_is_reported_and_keeps_the_rows(repo):
    git("remote", "set-url", "origin", str(repo / "nowhere"), folder=repo)
    (repo / LOG).write_text("a\n1\n")
    with pytest.raises(RuntimeError, match="push failed"):
        commit_and_push("Log", LOG, repo)
    assert (repo / LOG).read_text() == "a\n1\n"


def test_editing_or_deleting_logged_rows_stops(repo):
    check_log_is_untouched(LOG, repo)  # no log yet
    (repo / LOG).write_text("a\n1\n")
    commit_and_push("Log", LOG, repo)
    (repo / LOG).write_text("a\n1\n2\n")
    check_log_is_untouched(LOG, repo)  # adding is fine
    (repo / LOG).write_text("a\n9\n")
    with pytest.raises(LiveDataError):
        check_log_is_untouched(LOG, repo)
    commit_and_push("Sneaky edit", LOG, repo)
    with pytest.raises(LiveDataError):
        check_log_is_untouched(LOG, repo)
    (repo / LOG).unlink()
    with pytest.raises(LiveDataError):
        check_log_is_untouched(LOG, repo)


def test_uncommitted_code_stops(repo, monkeypatch):
    monkeypatch.setattr(predict_live, "CODE", ["src"])
    check_code_is_committed(repo)
    (repo / "src" / "code.py").write_text("x = 2\n")
    with pytest.raises(LiveDataError):
        check_code_is_committed(repo)


# --- Saving the reasons, after the predictions ---


def reason_data():
    """The prediction, its log row and the data the reasons need."""
    started, upcoming = split_games(make_games(), NOW)
    finished = keep_finished_games(started, upcoming, PLAYS, SNAPS)
    statuses = {(2026, 16, "PHI"): {"p": 1.0}, (2026, 16, "HOU"): {}}
    prediction = predict_game(statuses=statuses).to_frame().T
    injuries = pd.DataFrame({"season": [2026], "week": [16], "gsis_id": ["p"],
                             "report_status": ["Out"]})  # fmt: skip
    roster = pd.DataFrame({"gsis_id": ["p"], "full_name": ["Pat"], "position": ["WR"]})
    picks = {team: pick_qb(team, news(), NAMES) for team in ["PHI", "HOU"]}
    rows = make_log_rows(prediction, picks, NAMES, set(), {"code_commit": "abc"}, SETTINGS, NOW)
    return prediction, rows, (finished, SNAPS, statuses, injuries, roster, SETTINGS)


def save_everything(folder, monkeypatch):
    monkeypatch.chdir(folder)
    prediction, rows, data = reason_data()
    predict_live.save_predictions(16, rows)
    logged = predict_live.LOG.read_text()
    commit = git("rev-parse", "HEAD").strip()
    predict_live.save_reasons(16, prediction, rows, *data)
    return logged, commit


def github_log():
    git("fetch", "origin")
    return git("show", f"origin/live:{predict_live.LOG.as_posix()}")


def test_reasons_are_pushed_in_a_second_commit(repo, monkeypatch):
    logged, commit = save_everything(repo, monkeypatch)
    saved = json.loads(git("show", f"origin/live:{DETAILS.as_posix()}"))
    assert saved["g4"]["missing"]["PHI"][0]["name"] == "Pat"
    assert git("rev-parse", "origin/live~1").strip() == commit
    changed = git("show", "--name-only", "--format=", commit).split()
    assert changed == [predict_live.LOG.as_posix()]
    assert github_log() == logged


@pytest.mark.parametrize("broken", ["build_details", "save_details", "commit_and_push"])
def test_failed_reasons_only_warn(repo, monkeypatch, capsys, broken):
    real_push = predict_live.commit_and_push

    def fail(*args, **kwargs):
        # The prediction's own push must still work.
        if broken == "commit_and_push" and kwargs.get("log") != DETAILS:
            return real_push(*args, **kwargs)
        raise KeyError("something unexpected")

    monkeypatch.setattr(predict_live, broken, fail)
    logged, commit = save_everything(repo, monkeypatch)  # must not raise
    output = capsys.readouterr().out
    assert "WARNING: the reasons weren't fully saved" in output
    assert output.index("On GitHub") < output.index("WARNING")
    assert predict_live.LOG.read_text() == github_log() == logged
    assert git("rev-parse", "origin/live").strip() == commit
    check_log_is_untouched()


def test_reasons_are_not_tried_if_the_prediction_is_not_on_github(repo, monkeypatch):
    git("remote", "set-url", "origin", str(repo / "nowhere"), folder=repo)
    with pytest.raises(SystemExit, match="NOT ON GITHUB YET"):
        save_everything(repo, monkeypatch)
    assert predict_live.LOG.exists() and not (repo / DETAILS).exists()


def test_reasons_that_do_not_match_the_logged_number_are_left_out():
    prediction, rows, data = reason_data()
    changed = rows.assign(chosen_home_prob=rows["chosen_home_prob"] + 0.01)
    details, left_out = build_details(prediction, changed, *data)
    assert details == {} and left_out == ["g4"]


# --- Logging the scores, after the predictions ---

SCHEDULE = pl.DataFrame(
    {"game_id": ["g1", "g2", "g3", "g4", "g5"], "stadium_id": "DET00", "total_line": 45.5}
)


def score_inputs():
    """Finished and upcoming games, after one from 2014 to average from."""
    started, upcoming = split_games(make_games(), NOW)
    finished = keep_finished_games(started, upcoming, PLAYS, SNAPS)
    first = finished.head(1).assign(
        game_id="g0", season=2014, kickoff=pd.Timestamp("2014-09-07 13:00")
    )
    plays = PLAYS[PLAYS["game_id"] == "g1"].assign(game_id="g0", season=2014)
    finished = pd.concat([first, finished], ignore_index=True)
    return finished, upcoming, pd.concat([plays, PLAYS], ignore_index=True)


def log_everything(folder, monkeypatch):
    monkeypatch.chdir(folder)
    monkeypatch.setattr(predict_live, "load_frozen", lambda: FROZEN_SCORES)
    monkeypatch.setattr(predict_live.nfl, "load_schedules", lambda seasons: SCHEDULE)
    monkeypatch.setattr(predict_live, "utc_now", lambda: NOW)
    _, rows, _ = reason_data()
    predict_live.save_predictions(16, rows)
    logged = predict_live.LOG.read_text()
    commit = git("rev-parse", "HEAD").strip()
    predict_live.save_scores(16, rows, *score_inputs())
    return logged, commit


FROZEN_SCORES = load_frozen()


def test_scores_go_in_their_own_log_after_the_predictions(repo, monkeypatch, capsys):
    logged, commit = log_everything(repo, monkeypatch)
    assert "Scores logged for 1 of 1" in capsys.readouterr().out
    assert github_log() == logged
    assert git("rev-parse", "origin/live~1").strip() == commit
    row = pd.read_csv(SCORE_LOG).iloc[0]
    win = pd.read_csv(predict_live.LOG).iloc[0]
    assert row["chosen_home_prob"] == win["chosen_home_prob"]
    assert row["win_logged_at_utc"] == win["logged_at_utc"]
    assert (row["home_points"] > row["away_points"]) == (win["chosen_home_prob"] >= 0.5)
    assert (row["home_margin"] > 0) == (win["chosen_home_prob"] >= 0.5)
    assert row["total_used"] == "model" and row["market_total_line"] == 45.5


@pytest.mark.parametrize("broken", ["work_out_scores", "append_to_log", "commit_and_push"])
def test_failed_scores_only_warn(repo, monkeypatch, capsys, broken):
    real = getattr(predict_live, broken)

    def fail(*args, **kwargs):
        # The win prediction's own save and push must still work.
        is_score = args[0] == SCORE_LOG if broken == "append_to_log" else kwargs.get("log") == SCORE_LOG
        if broken != "work_out_scores" and not is_score:
            return real(*args, **kwargs)
        raise KeyError("something unexpected")

    monkeypatch.setattr(predict_live, broken, fail)
    logged, commit = log_everything(repo, monkeypatch)  # must not raise
    assert "WARNING: the scores weren't fully logged" in capsys.readouterr().out
    assert predict_live.LOG.read_text() == github_log() == logged
    assert git("rev-parse", "origin/live").strip() == commit
    check_log_is_untouched()


def test_an_edited_score_log_is_not_added_to(repo, monkeypatch, capsys):
    log_everything(repo, monkeypatch)
    edited = SCORE_LOG.read_text().replace("45.5", "50.5")
    SCORE_LOG.write_text(edited)
    log_everything(repo, monkeypatch)
    assert "edited or deleted" in capsys.readouterr().out
    assert SCORE_LOG.read_text() == edited


def test_no_scores_for_games_that_have_kicked_off():
    _, rows, _ = reason_data()
    late = pd.Timestamp("2026-12-25 01:15", tz="UTC")  # at kickoff
    assert make_score_rows(rows, {"g4": 45.0}, {}, FROZEN_SCORES, "abc", late).empty


def test_unplayed_games_do_not_affect_totals():
    finished, upcoming, plays = score_inputs()
    stadiums = {f"g{i}": "DET00" for i in range(1, 6)}
    alone = predict_live_totals(finished, upcoming, stadiums, plays, FROZEN_SCORES)
    # A second upcoming game a day earlier has no score yet, so nothing changes.
    other = upcoming.assign(game_id="g3", home_team="NO", away_team="MIA",
                            kickoff=upcoming["kickoff"] - pd.Timedelta(days=1))  # fmt: skip
    both = pd.concat([other, upcoming], ignore_index=True)
    assert predict_live_totals(finished, both, stadiums, plays, FROZEN_SCORES)["g4"] == alone["g4"]
