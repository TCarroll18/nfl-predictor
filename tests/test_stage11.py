"""Tests for stage 11's player values. They use made-up players and games."""

import numpy as np
import pandas as pd
import pytest

from scripts import compare_stage11
from src.candidates import fit_logistic
from src.injury_model import INJURY_INPUTS, fit_injury_model
from src.inputs import ALL_INPUTS
from src.player_values import (
    ALL_STATS,
    BACKUP,
    SETTINGS,
    STARTER,
    ValueSettings,
    add_losses,
    clean_charts,
    find_replacement,
    previous_charts,
    rate_performance,
    run_player_values,
    usual_share,
    value_of,
)

PLAIN = ValueSettings(0.0, 0.0)
NORMAL = {
    "receivers": {
        "rates": {"epa": 0.1, "touches": 0.2}, "spreads": {"epa": 0.05, "touches": 0.1},
        "snaps": 50.0, "shares": {STARTER: 0.8, BACKUP: 0.2},
    }
}  # fmt: skip
CHART = {"star": ("WR", 1), "other": ("WR", 1), "second": ("WR", 2), "third": ("WR", 3)}
SHARES = {"star": 0.95, "other": 0.9, "second": 0.3, "third": 0.1}


def make_games(count=6):
    dates = [pd.Timestamp("2015-12-27 13:00")]
    dates += list(pd.date_range("2016-09-11 13:00", periods=count - 1, freq="7D"))
    return pd.DataFrame(
        {
            "game_id": [f"g{number}" for number in range(count)],
            "season": [2015] + [2016] * (count - 1),
            "week": [16, *range(1, count)],
            "kickoff": dates, "home_team": "A", "away_team": "B",
        }
    )  # fmt: skip


def make_player_games(games):
    rows = [
        {"game_id": game.game_id, "season": game.season, "team": team,
         "player_id": f"{team}-{player}", "group": "receivers", "share": share,
         "snaps": 300 * share}
        | dict.fromkeys(ALL_STATS, 0.0) | {"epa": 10 * share**2, "touches": number + 5.0}
        for game in games.itertuples()
        for team in ["A", "B"]
        for number, (player, share) in enumerate(SHARES.items())
    ]  # fmt: skip
    return pd.DataFrame(rows)


def make_inputs(games, out=()):
    """`out` holds the weeks when team A's star is out."""
    statuses, charts = {}, {}
    for game in games.itertuples():
        for team in ["A", "B"]:
            statuses[game.season, game.week, team] = {f"{team}-{p}": 0.0 for p in SHARES}
            charts[game.game_id, team] = {f"{team}-{p}": spot for p, spot in CHART.items()}
        if game.season == 2016 and game.week in out:
            statuses[2016, game.week, "A"]["A-star"] = 1.0
    return statuses, charts


def test_no_data_leakage():
    """A game's own snaps and stats must not affect its input or earlier ones."""
    games = make_games()
    played, inputs = make_player_games(games), make_inputs(games, out=[2, 3, 4])
    changed = played.copy()
    changed.loc[changed["game_id"] == "g3", ["share", "snaps", "epa"]] = [0.5, 60, 99]
    before = run_player_values(games, played, *inputs)
    after = run_player_values(games, changed, *inputs)
    pd.testing.assert_frame_equal(before.loc[:3], after.loc[:3])
    assert not before.loc[4:].equals(after.loc[4:])


def test_losing_the_star_counts_at_first_and_then_fades():
    games = make_games()
    change = run_player_values(games, make_player_games(games), *make_inputs(games, [2, 3, 4]))
    change = change[PLAIN]
    assert change[1] == 0
    assert change[2] > change[3] > change[4] > 0 > change[5]


def test_charts_come_from_the_week_before():
    rows = [(2015, 17, "old"), (2016, 1, "one"), (2016, 2, "two")]
    charts = clean_charts(
        pd.DataFrame(
            [
                {"season": season, "week": week, "club_code": "A", "gsis_id": player,
                 "formation": "Offense", "position": "WR", "depth_team": "1"}
                for season, week, player in rows
            ]
        )
    )  # fmt: skip
    games = pd.DataFrame(
        {"game_id": ["g1", "g2", "g3"], "season": 2016, "week": [1, 2, 3], "home_team": "A",
         "away_team": "B"}
    )  # fmt: skip
    found = previous_charts(charts, games)
    assert [list(found[game, "A"]) for game in ["g1", "g2", "g3"]] == [["old"], ["one"], ["two"]]
    assert found["g1", "B"] == {}


def test_one_early_exit_does_not_lower_his_usual_share():
    full = usual_share([0.9] * 9, "receivers", STARTER, NORMAL)
    left_early = usual_share([0.9] * 8 + [0.05], "receivers", STARTER, NORMAL)
    assert left_early == full


def test_little_data_is_pulled_toward_the_position_average():
    assert usual_share([], "receivers", BACKUP, NORMAL) == 0.2
    one, many = [usual_share([1.0] * n, "receivers", STARTER, NORMAL) for n in [1, 16]]
    assert 0.8 < one < many < 1.0
    great = (50, {"epa": 15.0, "touches": 20.0})
    one, many = [rate_performance([great] * n, "receivers", NORMAL) for n in [1, 16]]
    assert 0 < one < many
    assert rate_performance([], "receivers", NORMAL) == 0
    assert rate_performance([great], "offensive_line", NORMAL) == 0  # no stats for linemen


def test_value_is_never_negative_or_huge():
    assert value_of(0.8, -9, 0.5) == 0
    assert value_of(0.8, 9, 0.5) == pytest.approx(1.6)


def find(player, chart=CHART, healthy=("other", "second", "third"), used=()):
    healthy = {name: SHARES[name] for name in healthy}
    return find_replacement(player, "receivers", "WR", CHART, chart, healthy, set(used))


def test_replacements():
    assert find("star") == "second"  # not the other starter, who already plays
    assert find("star", used=["second"]) == "third"  # nobody replaces two players
    assert find("star", healthy=["other"]) is None
    # A backup who has since moved up is still the one who replaced him.
    assert find("star", chart=CHART | {"second": ("WR", 1)}) == "second"


def test_later_injuries_in_a_group_count_extra():
    assert add_losses([0.2, 0.6], 0.0) == pytest.approx(0.8)
    assert add_losses([0.2, 0.6], 0.5) == pytest.approx(0.9)  # the biggest counts once
    assert add_losses([0.6], 0.5) == 0.6 and add_losses([], 0.5) == 0


def test_the_copy_is_the_chosen_model_apart_from_one_input():
    random = np.random.default_rng(0)
    games = pd.DataFrame(random.normal(size=(300, len(ALL_INPUTS))), columns=ALL_INPUTS)
    games["home_score"] = np.where(games["elo_log_odds"] + random.normal(size=300) > 0, 21, 14)
    games["away_score"] = 17
    assert np.allclose(fit_injury_model(games, ALL_INPUTS)(games), fit_logistic(games)(games))
    assert len(set(ALL_INPUTS) - set(INJURY_INPUTS)) == 1


@pytest.mark.parametrize(
    "gain, won, spread, passed",
    [(0.001, 4, 0.0, True), (0.001, 3, 0.1, False), (0.001, 5, -0.01, False),
     (-0.001, 4, 0.1, False)],
)  # fmt: skip
def test_the_rule(gain, won, spread, passed):
    verdict = compare_stage11.judge(
        {"gain": gain, "seasons_won": won, "low": -0.001}, {"gain": spread}
    )
    assert verdict["passed"] == passed and not verdict["range_excludes_zero"]


def test_settings_only_come_from_earlier_seasons_and_ties_go_to_the_simplest():
    losses = {s: {2017: np.array([0.6]), 2018: np.array([0.6])} for s in SETTINGS}
    assert compare_stage11.choose_setting(losses, [2017]) == PLAIN
    losses[SETTINGS[4]][2018] = np.array([0.1])
    assert compare_stage11.choose_setting(losses, [2017]) == PLAIN
    assert compare_stage11.choose_setting(losses, [2017, 2018]) == SETTINGS[4]


def test_later_seasons_are_refused(monkeypatch):
    games = pd.DataFrame({"season": [2022, 2023], "game_id": ["a", "b"]})
    monkeypatch.setattr(compare_stage11, "build_table", lambda: (games, None))
    with pytest.raises(ValueError, match="after 2022"):
        compare_stage11.main()
