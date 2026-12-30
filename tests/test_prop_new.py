"""Tests for the stage 19 props. Every player is made up. No internet."""

import json
import shutil
from pathlib import Path

import numpy as np
import pandas as pd
import pytest
import yaml

from src.prop_models import Settings
from src.prop_new import (
    MEASURED,
    PARTS,
    QB_RUSHING,
    STATS,
    add_qb_history,
    add_snaps,
    add_up_parts,
    describe_starts,
    fit_qb,
    list_starts,
    own_record,
    project_qb,
    rate_opponents,
    split_runs,
)
from src.prop_new_live import NEW_DETAILS, NEW_LOG, NEW_RESULTS, explain_stat, lines_for_new
from src.prop_reasons import REASONS
from src.prop_record import GAP_CUTOFFS, OFFICIAL, find_gap_size, grade_new_props
from src.quick_picks import PROPS
from tests.test_pages import final_scores, keep_week_16, open_page, page_text
from views import common

DAYS = pd.to_datetime(["2020-09-13", "2020-09-20", "2020-09-27", "2021-09-12"])
GAMES = pd.DataFrame(
    {"game_id": ["g1", "g2", "g3", "g4"], "season": [2020, 2020, 2020, 2021], "kickoff": DAYS,
     "home_team": ["A", "B", "A", "A"], "away_team": ["B", "A", "B", "B"]}
)  # fmt: skip
QBS = {(game, team): {"A": "qa", "B": "qb"}[team] for game in GAMES["game_id"] for team in "AB"}


def play(game, player, yards, kneel=0, scramble=0, two=0):
    return {"game_id": game, "posteam": "A", "rusher_player_id": player, "yards_gained": yards,
            "qb_kneel": kneel, "qb_scramble": scramble, "two_point_attempt": two}  # fmt: skip


RUNS = split_runs(
    pd.DataFrame(
        [play("g1", "qa", 5), play("g1", "qa", 3), play("g1", "qa", 12, scramble=1),
         play("g1", "qa", -1, kneel=1), play("g1", "qa", 2, two=1), play("g2", "qa", 20, scramble=1),
         play("g1", None, 9)]
    )
)  # fmt: skip


def test_runs_are_split_and_two_point_tries_dont_count():
    row = RUNS.loc[("g1", "qa")]
    assert [row[f"runs_{p}"] for p in PARTS] == [2, 1, 1]
    assert [row[f"yards_{p}"] for p in PARTS] == [8, 12, -1]  # kneel-downs lose yards, and count


def test_a_start_without_a_run_counts_as_zeros():
    starts = list_starts(GAMES, QBS, RUNS)
    assert len(starts) == 8
    assert starts[starts["player_id"] == "qb"]["runs_designed"].eq(0).all()


def test_his_record_fades_and_only_uses_earlier_games():
    starts = list_starts(GAMES, QBS, RUNS)
    rows = pd.DataFrame(
        {"game_id": ["g1", "g2", "g3"], "player_id": "qa", "opponent": "B", "kickoff": DAYS[:3]}
    )
    found = add_qb_history(rows, GAMES, starts, 0.5)
    assert list(found["faded_starts"]) == [0, 1, 1.5]
    assert list(found["faded_runs_scramble"]) == [0, 1, 1.5]
    assert list(found["faded_yards_scramble"]) == [0, 12, 26]
    assert np.isnan(found["last8_starts"][0]) and list(found["last8_starts"][1:]) == [19, 19.5]


def test_a_new_qb_starts_as_the_average_one():
    rows = pd.DataFrame({"faded_starts": [0.0, 4.0], "faded_runs_designed": [0.0, 20.0],
                         "faded_yards_designed": [0.0, 160.0]})  # fmt: skip
    model = {"pull": 4, "averages": {"designed": {"runs": 1.0, "yards": 4.0}}}
    number, each = own_record(rows, "designed", model)
    assert list(number) == [1, 3]  # halfway between 5 and 1
    assert each[0] == 4 and each[1] == pytest.approx((160 + 40 * 4) / 60)


def test_opponents_are_rated_before_the_game_and_reset_each_season():
    starts = list_starts(GAMES, QBS, RUNS)
    allows = rate_opponents(GAMES, starts)
    assert allows["g1", "B"] is None  # nothing is known yet
    assert allows["g2", "B"] == 20 and allows["g3", "B"] == 20
    league = np.mean([20, 0, 20, 0, 0, 0])
    after = 20 + 0.1 * (0 - 20)
    assert allows["g4", "B"] == pytest.approx(after + (league - after) / 3)


def test_snaps_come_from_games_he_played_before():
    shares = pd.DataFrame(
        {"snap_share": [0.2, 0.4, 0.9]},
        index=pd.MultiIndex.from_tuples([("g1", "r"), ("g2", "r"), ("g3", "r")], names=["game_id", "player_id"]),
    )
    rows = pd.DataFrame({"player_id": ["r", "r", "new"], "kickoff": [DAYS[2], DAYS[3], DAYS[3]]})
    found = add_snaps(rows, shares, dict(zip(GAMES["game_id"], GAMES["kickoff"])))
    assert found["snap_last8"].tolist() == pytest.approx([0.3, 0.5, 0.0])


def make_rows(count=400):
    random = np.random.default_rng(1)
    fast = random.random(count)
    runs = {"designed": random.poisson(4 * fast), "scramble": random.poisson(3 * fast), "kneel": random.poisson(0.7, count)}
    yards = {"designed": 4 * runs["designed"], "scramble": 7 * runs["scramble"], "kneel": -runs["kneel"]}
    table = {"position": "QB", "games": 20, "last8_attempts": 30, "our_margin": random.normal(0, 5, count),
             "our_total": 45.0, "wind": 0.0, "opponent_runs": 15.0, "faded_starts": 10.0}  # fmt: skip
    for part, usual in [("designed", 4 * fast), ("scramble", 3 * fast), ("kneel", 0.7 + 0 * fast)]:
        each = {"designed": 4, "scramble": 7, "kneel": -1}[part]
        table |= {f"faded_runs_{part}": 10 * usual, f"faded_yards_{part}": 10 * usual * each,
                  f"actual_runs_{part}": runs[part], f"actual_yards_{part}": yards[part]}  # fmt: skip
    return pd.DataFrame(table).assign(actual_rushing_yards=sum(yards.values()))


def test_the_three_parts_add_up_and_runners_are_projected_higher():
    rows = make_rows()
    model = fit_qb(rows, QB_RUSHING, Settings(0.2, 4))
    parts, projected = add_up_parts(rows, model), project_qb(rows, model)["projection"]
    assert np.allclose(parts["mean"], sum(parts[f"{p}_yards"] for p in PARTS))
    assert (parts["kneel_yards"] < 0).all()  # they take yards away, as sportsbooks count them
    fast = rows["faded_runs_designed"]
    assert projected[fast > 30].mean() > projected[fast < 10].mean() + 15
    assert (rows["actual_rushing_yards"] > projected).mean() == pytest.approx(0.5, abs=0.06)


def test_running_backs_need_two_targets_and_receivers_never_count():
    from src.prop_models import main_group

    rows = pd.DataFrame({"position": ["RB", "RB", "WR", "RB"], "games": [9, 9, 9, 3], "last8_targets": [2, 1.9, 8, 5]})
    for stat in STATS[:2]:
        assert main_group(rows, stat.market).tolist() == [True, False, False, False]
    assert describe_starts(pd.DataFrame(columns=["player_id", "kickoff", *RUNS.columns]), 0.2).empty


def test_the_qb_method_is_still_used_after_a_stat_is_sent_to_another_process():
    import pickle

    from src.prop_new import fit_stat, project_stat

    stat, rows = pickle.loads(pickle.dumps(STATS[2])), make_rows()
    model = fit_stat(rows, stat, Settings(0.2, 4))
    assert set(model["parts"]) == set(PARTS)
    assert "kneel_yards" in project_stat(rows, stat, model)


# --- Live: the log, reasons, labels and grading ---

GAME, KICKOFF = "2026_16_CLE_BAL", "2026-12-27T18:00:00Z"


def logged(player="rb", market="rb_receptions", ours=3.0, position="RB", kickoff=KICKOFF, **changes):
    return {"logged_at_utc": "2026-12-27T12:00:00Z", "kickoff_utc": kickoff, "season": 2026, "week": 16,
            "game_id": GAME, "team": "BAL", "opponent": "CLE", "player_id": player, "player": player,
            "position": position, "market": market, "group": "main", "status": "active",
            "projection": ours, "last8_average": 2.0, "version": "v"} | changes  # fmt: skip


def line(player="rb", market="receptions", number=2.5, saved="2026-12-27T16:00:00Z"):
    return {"saved_at_utc": saved, "kickoff_utc": KICKOFF, "game_id": GAME, "player_id": player,
            "market": market, "book": "a", "line": number, "over_price": -110, "under_price": -110,
            "matched": True}  # fmt: skip


RESULTS = {GAME: {"rb": {"rushing_yards": 50, "receiving_yards": 30, "receptions": 4, "passing_yards": 0},
                  "qb": {"rushing_yards": 12, "receiving_yards": 0, "receptions": 0, "passing_yards": 200}}}
CUTS = {name: {"Strong minus": -0.1, "Minus": -0.05, "Plus": 0.05, "Strong plus": 0.1} for name in MEASURED}


def grade_new(rows, lines):
    lines = None if lines is None else pd.DataFrame(lines)
    return grade_new_props(pd.DataFrame(rows), RESULTS, lines, {}, CUTS)


def test_each_new_stat_uses_its_own_line_result_and_gap():
    rows = [logged(), logged(market="rb_receiving_yards", ours=20.0),
            logged("qb", "qb_rushing_yards", 15.0, "QB")]  # fmt: skip
    lines = [line(), line(market="receiving_yards", number=26.5), line(market="rushing_yards", number=60.5),
             line("qb", "rushing_yards", 13.0), line("qb", "passing_yards", 210.5)]  # fmt: skip
    found = grade_new(rows, lines)
    assert list(found["line"]) == [2.5, 26.5, 13.0]
    assert list(found["actual"]) == [4, 30, 12]
    assert list(found["result"]) == ["win", "loss", "loss"]
    assert list(found["gap"]) == ["Medium", "Large", "Medium"]


@pytest.mark.parametrize(
    "market, gap, size",
    [("rb_receptions", 0.29, "Small"), ("rb_receptions", 0.3, "Medium"), ("rb_receptions", 0.6, "Medium"),
     ("rb_receptions", 0.61, "Large"), ("rb_receiving_yards", 2.9, "Small"), ("rb_receiving_yards", 3, "Medium"),
     ("rb_receiving_yards", 6, "Medium"), ("rb_receiving_yards", 6.1, "Large"), ("qb_rushing_yards", 1.9, "Small"),
     ("qb_rushing_yards", 2, "Medium"), ("qb_rushing_yards", 4, "Medium"), ("qb_rushing_yards", 4.1, "Large")],
)  # fmt: skip
def test_gap_sizes(market, gap, size):
    assert find_gap_size(10 + gap, 10, market) == find_gap_size(10 - gap, 10, market) == size


def test_games_before_december_26_are_never_graded():
    early = logged(kickoff="2026-12-26T04:59:00Z", logged_at_utc="2026-12-25T12:00:00Z")  # 11:59 PM Friday
    assert grade_new([early], None).empty
    assert len(grade_new([early | {"kickoff_utc": "2026-12-26T05:00:00Z"}], None)) == 1


def test_bengals_at_colts_never_counts_but_the_night_game_does():
    """Its projections were only in a preview. The game itself has results and lines."""
    colts, vikings = "2026_16_CIN_IND", "2026_16_WAS_MIN"
    evening = {"logged_at_utc": "2026-12-26T23:15:00Z"}  # after the first kickoff, before the second
    afternoon = {"game_id": colts, "kickoff_utc": "2026-12-26T21:30:00Z"}
    night = {"game_id": vikings, "kickoff_utc": "2026-12-27T01:00:00Z"}
    results = {game: RESULTS[GAME] for game in [colts, vikings]}
    lines = pd.DataFrame([line(saved="2026-12-26T19:35:00Z") | game for game in [afternoon, night]])

    def graded(*rows):
        found = grade_new_props(pd.DataFrame(rows), results, lines, {}, CUTS)
        return list(zip(found["game_id"], found["result"]))

    assert graded(logged(**evening, **night)) == [(vikings, "win")]  # as the log will be
    # Even a row added late, after its kickoff, wouldn't count.
    assert graded(logged(**evening, **afternoon), logged(**evening, **night)) == [(vikings, "win")]


def test_the_preview_is_never_read_by_the_site_or_the_log():
    for path in [*Path("src").glob("*.py"), *Path("views").glob("*.py"), *Path("scripts").glob("*.py")]:
        assert "stage19_preview" not in path.read_text(), path


def test_a_stat_missing_from_the_last_save_has_no_line():
    old, new = line(saved="2026-12-27T10:00:00Z"), line(market="rushing_yards")
    assert grade_new([logged()], [old, new])["line"].isna().all()


def test_the_first_four_stats_keep_their_cutoffs_and_results():
    assert OFFICIAL == ["rushing_yards", "receiving_yards", "receptions", "passing_yards"]
    assert [GAP_CUTOFFS[name] for name in OFFICIAL] == [(5, 10), (5, 10), (0.4, 0.8), (12, 24)]
    assert not set(MEASURED) & set(OFFICIAL)


def test_reasons_add_up_and_a_qb_is_rated_by_what_defenses_allow_qbs():
    frozen = json.loads(Path("outputs/stage19_models.json").read_text())["models"]
    stat = STATS[2]
    faded = {f"faded_{what}_{part}": 4.0 for part in PARTS for what in ["runs", "yards"]}
    rows = pd.DataFrame([faded | {"faded_starts": 3.0, "our_margin": 4.0, "our_total": 50.0,
                                  "opponent_runs": 25.0, "wind": 10.0}])  # fmt: skip
    ordinary = {"our_margin": 0.0, "our_total": 45.0, "opponent_runs": 13.0, "wind": 0.0,
                "opponent_carries": 1.0}  # fmt: skip
    model = frozen[stat.name]
    reasons = explain_stat(rows, stat, model, ordinary)
    total = reasons[REASONS].sum(axis=1)[0]
    assert total == pytest.approx(project_qb(rows, model)["projection"][0])
    assert reasons["injuries"][0] == 0 and reasons["opponent"][0] != 0


def test_new_lines_are_copies_and_the_old_ones_stay():
    lines = pd.DataFrame([line(), line("qb", "rushing_yards", 20.5)])
    before = lines.copy()
    assert list(lines_for_new(lines)["market"]) == ["rb_receptions", "qb_rushing_yards"]
    pd.testing.assert_frame_equal(lines, before)


def test_the_new_step_is_separate_and_gets_no_key():
    steps = yaml.safe_load(Path(".github/workflows/run.yml").read_text())["jobs"]["props"]["steps"]
    names = [step.get("name") for step in steps]
    step = steps[names.index("Log newer player projections")]
    assert "env" not in step and "!cancelled()" in step["if"] and step["timeout-minutes"] <= 5
    assert names.index("Log player projections") < names.index("Save quick picks") < names.index(step["name"])
    assert names.index(step["name"]) < names.index("Save player results")


def test_quick_picks_never_see_the_new_stats():
    for path in ["scripts/save_quick_picks.py", "src/quick_picks.py", "views/quick_picks.py"]:
        text = Path(path).read_text()
        assert "prop_new" not in text and "props_new" not in text
    assert not set(MEASURED) & set(PROPS)


# --- The pages ---


def show(name, monkeypatch, tmp_path, damaged=False):
    folder = tmp_path / "site"
    for part in ["outputs", "predictions", ".github"]:
        shutil.copytree(common.FOLDER / part, folder / part)
    keep_week_16(folder / "predictions")
    rows = [logged(), logged("qb", "qb_rushing_yards", 15.0, "QB")]
    pd.DataFrame(rows).assign(opponent_gap=0.0, teammates_out=False, questionable=False,
                              wind_knots=0.0).to_csv(folder / NEW_LOG, index=False)  # fmt: skip
    (folder / NEW_DETAILS).write_text("{}")
    (folder / NEW_RESULTS).write_text("{broken" if damaged else json.dumps(RESULTS))
    (folder / "predictions/prop_results.json").write_text(json.dumps({"2026_16_HOU_PHI": {}}))
    monkeypatch.setattr(common, "FOLDER", folder)
    monkeypatch.setattr(common, "load_prop_lines", lambda: pd.DataFrame([line(), line("qb", "rushing_yards", 13.0)]))
    return open_page(name, monkeypatch, final_scores(GAME))


def test_player_props_page_has_a_button_for_every_stat(monkeypatch, tmp_path):
    app = show("player_props", monkeypatch, tmp_path)
    assert len(app.segmented_control(key="stat").options) == 8  # with All
    app.segmented_control(key="stat").set_value("rb_receptions").run()
    assert not app.exception
    text = page_text(app)
    assert ">3.0<" in text and "2.5" in text and "about 46% of the time" in text


def test_the_headline_box_counts_them_and_says_when_they_joined(monkeypatch, tmp_path):
    text = page_text(show("track_record", monkeypatch, tmp_path))
    assert "all seven stats" in text and "1-1-0" in text
    assert "QB rushing yards joined December 27" in text  # the first game in this made-up log
    assert "set before that night’s 8:00 PM kickoff" in text and "Bengals at Colts" in text


def test_a_damaged_new_file_leaves_the_rest(monkeypatch, tmp_path):
    text = page_text(show("track_record", monkeypatch, tmp_path, damaged=True))
    assert "Player props" in text and "Backtest: winner" in text and "1-1-0" not in text


def test_how_it_works_says_they_run_high(monkeypatch):
    text = page_text(open_page("how_it_works", monkeypatch))
    assert "These run slightly high" in text and "The quarterback test ran twice" in text
    assert "from December 26, 2026 on" in text and "its projections were never logged" in text
