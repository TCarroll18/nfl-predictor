"""Tests for the player rows and projections. They use made-up games, no internet."""

import numpy as np
import pandas as pd
import pytest

from scripts import compare_props
from src.prop_models import (
    MARKETS,
    Settings,
    bootstrap_games,
    expanded_group,
    fit_market,
    fit_ridge,
    main_group,
    own_rate,
    project,
)
from src.props import (
    STATS,
    add_results,
    build_rows,
    clean_player_games,
    clean_weekly_charts,
    find_starting_qbs,
    is_moving_up,
    pick_dated_charts,
    rate_teams,
    summarize_teams,
)

RUSHING, RECEIVING, RECEPTIONS, PASSING = MARKETS


def stat_row(game, team, player, position, **stats):
    row = {"game_id": game, "team": team, "player_id": player, "position": position}
    return row | dict.fromkeys(STATS, 0.0) | stats


def make_league(weeks=12, seed=0):
    """Two teams that play each other every week, with random stats."""
    random = np.random.default_rng(seed)
    games, stats, statuses, charts, qbs = [], [], {}, {}, {}
    for week in range(1, weeks + 1):
        game = f"2018_{week:02}_B_A"
        games.append(
            {"game_id": game, "season": 2018, "week": week, "home_team": "A", "away_team": "B",
             "kickoff": pd.Timestamp("2018-09-02") + pd.Timedelta(weeks=week)}
        )  # fmt: skip
        for team in "AB":
            for name, position in [("rb1", "RB"), ("rb2", "RB"), ("wr1", "WR"), ("te1", "TE")]:
                carries = float(random.integers(5, 20)) if position == "RB" else 0.0
                targets = float(random.integers(1, 10))
                stats.append(
                    stat_row(game, team, team + name, position, carries=carries,
                             rushing_yards=carries * 4 + random.normal(0, 10), targets=targets,
                             receptions=targets * 0.6, receiving_yards=targets * 8)
                )  # fmt: skip
            throws = float(random.integers(25, 40))
            stats.append(
                stat_row(game, team, team + "qb", "QB", attempts=throws, passing_yards=throws * 7)
            )
            key = (2018, week, team)
            statuses[key] = {team + n: 0.0 for n in ["rb1", "rb2", "wr1", "te1", "qb"]}
            charts[key] = {team + "rb1": ("RB", 1), team + "rb2": ("RB", 2),
                           team + "wr1": ("WR", 1), team + "te1": ("TE", 1)}  # fmt: skip
            qbs[game, team] = team + "qb"
    games, stats = pd.DataFrame(games), pd.DataFrame(stats)
    return {
        "games": games, "player_games": stats, "statuses": statuses, "charts": charts, "qbs": qbs,
        "lines": {g: (3.0, 45.0) for g in games["game_id"]}, "wind": {},
    }  # fmt: skip


def rows_for(league, **changes):
    league = league | changes
    ratings = rate_teams(league["games"], summarize_teams(league["player_games"]))
    return build_rows(**league, ratings=ratings, share_weight=0.2)


# --- No information from the game itself, or later ---


@pytest.mark.parametrize("week", [1, 5, 12])
def test_a_game_and_later_ones_do_not_change_its_rows(week):
    league = make_league()
    stats = league["player_games"].copy()
    later = stats["game_id"] >= f"2018_{week:02}"
    stats.loc[later, STATS] = stats.loc[later, STATS] * 3 + 7
    before, after = rows_for(league), rows_for(league, player_games=stats)
    pd.testing.assert_frame_equal(
        before[before["week"] <= week].reset_index(drop=True),
        after[after["week"] <= week].reset_index(drop=True),
    )
    if week < 12:  # the change must matter afterwards, or this proves nothing
        assert not before[before["week"] > week].equals(after[after["week"] > week])


def test_last_8_games_leave_out_this_one():
    league = make_league()
    rows = rows_for(league)
    stats = league["player_games"]
    earlier = stats[stats["player_id"] == "Arb1"]["carries"].iloc[3:11]
    row = rows[(rows["player_id"] == "Arb1") & (rows["week"] == 12)].iloc[0]
    assert row["last8_carries"] == pytest.approx(earlier.mean())
    assert row["last8_median_carries"] == pytest.approx(earlier.median())
    assert row["games"] == 11


def test_players_who_are_out_or_not_starting_at_qb_get_no_row():
    league = make_league()
    league["statuses"][2018, 12, "A"]["Arb1"] = 1.0
    league["qbs"]["2018_12_B_A", "A"] = "Bqb"
    rows = rows_for(league)
    week = rows[(rows["week"] == 12) & (rows["team"] == "A")]
    assert "Arb1" not in set(week["player_id"]) and "Aqb" not in set(week["player_id"])


def test_a_missing_teammate_leaves_work_for_the_others():
    league = make_league()
    normal = rows_for(league)
    league["statuses"][2018, 12, "A"]["Arb1"] = 1.0
    without = rows_for(league)

    def extra(rows):
        return rows[(rows["player_id"] == "Arb2") & (rows["week"] == 12)]["extra_carries"].iloc[0]

    assert extra(normal) == 0
    usual = normal[(normal["player_id"] == "Arb1") & (normal["week"] == 12)]["share_carries"]
    assert extra(without) == pytest.approx(usual.iloc[0], rel=0.01)


def test_a_players_games_for_a_new_team_do_not_change_what_he_left_behind():
    """His new team can be playing at the same time as his old one."""
    league = make_league()
    game = league["games"].iloc[-1]
    before = league["games"].iloc[-2]
    # In week 12, team A's top back plays for C, in a game that is gone through first.
    extra = game.copy()
    extra["game_id"], extra["home_team"], extra["away_team"] = "2018_12_A0", "C", "D"
    games = pd.concat([league["games"].iloc[:-1], pd.DataFrame([extra, game])], ignore_index=True)
    assert before["week"] == 11
    del league["statuses"][2018, 12, "A"]["Arb1"]
    lines = league["lines"] | {"2018_12_A0": (0.0, 45.0)}

    def extra_work(carries):
        moved = [stat_row("2018_12_A0", "C", "Arb1", "RB", carries=carries, rushing_yards=9.0,
                          targets=1.0, attempts=1.0),
                 stat_row("2018_12_A0", "C", "Crb", "RB", carries=20.0, targets=1.0, attempts=1.0),
                 stat_row("2018_12_A0", "D", "Drb", "RB", carries=20.0, targets=1.0, attempts=1.0)]  # fmt: skip
        stats = pd.concat([league["player_games"], pd.DataFrame(moved)], ignore_index=True)
        rows = rows_for(league, games=games, player_games=stats, lines=lines)
        return rows[(rows["player_id"] == "Arb2") & (rows["week"] == 12)]["extra_carries"].iloc[0]

    assert extra_work(1.0) == extra_work(200.0) > 0


def test_nobody_gets_more_than_all_of_the_missing_work():
    league = make_league()
    # The starters are out, and the only one left hasn't played for 4 games.
    stats = league["player_games"]
    idle = (stats["player_id"] == "Arb2") & (stats["game_id"] >= "2018_08")
    league["player_games"] = stats[~idle]
    league["statuses"][2018, 12, "A"]["Arb1"] = 1.0
    rows = rows_for(league)
    week = rows[(rows["week"] == 12) & (rows["player_id"] == "Arb2")].iloc[0]
    usual = rows[(rows["week"] == 11) & (rows["player_id"] == "Arb1")].iloc[0]["share_carries"]
    assert 0 < week["extra_carries"] <= usual + 0.1


def test_our_margin_is_seen_from_each_team():
    rows = rows_for(make_league())
    assert set(rows[rows["team"] == "A"]["our_margin"]) == {3.0}
    assert set(rows[rows["team"] == "B"]["our_margin"]) == {-3.0}


# --- Expanded role ---

def moving_up(player, chart, old_charts, unavailable, shares=None):
    return is_moving_up(player, chart, old_charts, unavailable, lambda name: (shares or {}).get(name, 0))


CHART = {"one": ("RB", 1), "two": ("RB", 2), "three": ("RB", 3), "tight": ("TE", 1)}


@pytest.mark.parametrize(
    "player, unavailable, expected",
    [
        ("two", set(), False),  # nobody is out
        ("two", {"one"}, True),
        ("three", {"one"}, False),  # the second back moves up, not the third
        ("three", {"one", "two"}, True),
        ("one", {"two"}, False),  # already starting
        ("two", {"tight"}, False),  # another position
        ("nobody", {"one"}, False),
    ],
)
def test_moving_up(player, unavailable, expected):
    assert moving_up(player, CHART, [], unavailable) == expected


def test_a_starter_on_reserve_may_be_gone_from_the_chart():
    now = {"two": ("RB", 2), "three": ("RB", 3)}
    assert moving_up("two", now, [CHART], {"one"})
    assert not moving_up("two", now, [CHART], set())  # he left the team: not an injury


def test_newer_charts_promote_the_backup_as_soon_as_the_starter_is_hurt():
    now = {"two": ("RB", 1), "one": ("RB", 2), "three": ("RB", 3)}
    assert moving_up("two", now, [CHART], {"one"})
    assert not moving_up("three", now, [CHART], {"one"})
    assert not moving_up("two", now, [CHART], set())  # he simply won the job
    assert not moving_up("two", now, [now], {"one"})  # he was already ahead by then


def test_receivers_have_several_starting_spots():
    chart = {"a": ("WR", 1), "b": ("WR", 1), "c": ("WR", 1), "d": ("WR", 2), "e": ("WR", 2)}
    assert moving_up("d", chart, [], {"a"}, {"d": 0.1, "e": 0.05})
    assert not moving_up("e", chart, [], {"a"}, {"d": 0.1, "e": 0.05})  # one spot opened
    assert not moving_up("d", chart, [], set())


def test_the_groups_never_overlap():
    rows = pd.DataFrame(
        {
            "position": ["RB", "RB", "RB", "RB", "WR"],
            "games": [8, 8, 8, 3, 8],
            "last8_carries": [8.0, 7.9, 7.9, 12.0, 9.0],
            "last8_targets": [1.0, 1.0, 1.0, 1.0, 1.0],
            "moving_up": [True, True, False, True, True],
        }
    )
    assert main_group(rows, RUSHING).tolist() == [True, False, False, False, False]
    assert expanded_group(rows, RUSHING).tolist() == [False, True, False, True, False]


# --- Loading ---


def test_someone_who_played_but_did_nothing_gets_zeros():
    stats = pd.DataFrame([stat_row("g", "OAK", "a", "WR", targets=3.0)])
    snaps = pd.DataFrame(
        {"game_id": "g", "team": "OAK", "pfr_player_id": ["pa", "pb", "pq", "pz"],
         "position": ["WR", "WR", "QB", "WR"], "offense_snaps": [30, 10, 5, 0]}
    )  # fmt: skip
    players = pd.DataFrame({"pfr_id": ["pa", "pb", "pq", "pz"], "gsis_id": ["a", "b", "q", "z"]})
    result = clean_player_games(stats, snaps, players).set_index("player_id")
    assert set(result.index) == {"a", "b"}  # a QB must throw, and z never played
    assert result["targets"].to_dict() == {"a": 3.0, "b": 0.0}
    assert set(result["team"]) == {"LV"}


def test_the_starter_is_the_first_qb_to_drop_back():
    plays = pd.DataFrame(
        {"game_id": "g", "posteam": "SD", "pass": [0, 1, 1, 1], "two_point_attempt": 0,
         "passer_id": ["q2", "rb", "q1", "q2"]}
    )  # fmt: skip
    assert find_starting_qbs(plays, {"q1", "q2"}) == {("g", "LAC"): "q1"}


def test_both_kinds_of_depth_chart():
    weekly = pd.DataFrame(
        {"season": 2022, "week": [1.0, 1.0, None], "club_code": "OAK", "depth_team": ["2", "1", "1"],
         "gsis_id": ["a", "a", "b"], "position": "RB", "formation": "Offense"}
    )  # fmt: skip
    assert clean_weekly_charts(weekly) == {(2022, 1, "LV"): {"a": ("RB", 1)}}
    dated = pd.DataFrame(
        {"dt": ["2025-09-01T10:00:00Z", "2025-09-06T10:00:00Z", "2025-09-08T10:00:00Z"],
         "team": "LV", "gsis_id": ["old", "right", "after"], "pos_abb": "RB", "pos_rank": 1, "pos_slot": 11}
    )  # fmt: skip
    dated = pd.concat([dated, dated.assign(team="KC")])
    game = pd.DataFrame(
        {"season": [2025], "week": [1], "home_team": ["LV"], "away_team": ["KC"],
         "kickoff_utc": [pd.Timestamp("2025-09-07T17:00:00Z")]}
    )  # fmt: skip
    assert pick_dated_charts(dated, game)[2025, 1, "LV"] == {"right": ("RB", 1)}


def test_newer_charts_have_a_starter_in_each_receiver_spot():
    chart = pd.DataFrame(
        {"dt": "2025-09-06T10:00:00Z", "team": "LV", "gsis_id": ["a", "b", "c", "d"],
         "pos_abb": "WR", "pos_rank": [1, 2, 3, 4], "pos_slot": [1, 2, 8, 1]}
    )  # fmt: skip
    game = pd.DataFrame(
        {"season": [2025], "week": [1], "home_team": ["LV"], "away_team": ["LV"],
         "kickoff_utc": [pd.Timestamp("2025-09-07T17:00:00Z")]}
    )  # fmt: skip
    found = pick_dated_charts(chart, game)[2025, 1, "LV"]
    assert {player: rank for player, (_, rank) in found.items()} == {"a": 1, "b": 1, "c": 1, "d": 2}


# --- The model ---


def test_ridge_finds_a_clear_pattern_and_the_penalty_pulls():
    x = pd.DataFrame({"a": np.arange(200.0)})
    weak = fit_ridge(x, 2 * x["a"] + 5, penalty=0)["inputs"]["a"]
    strong = fit_ridge(x, 2 * x["a"] + 5, penalty=200)["inputs"]["a"]
    assert weak["weight"] / weak["spread"] == pytest.approx(2)
    assert strong["weight"] == pytest.approx(weak["weight"] / 2)


def test_little_work_is_pulled_to_average():
    rows = pd.DataFrame(
        {"position": "RB", "faded_rushing_yards": [0.0, 80.0, 8000.0], "faded_carries": [0.0, 10.0, 1000.0]}
    )
    rate = own_rate(rows, RUSHING, 100, {"RB": 4.0})
    assert rate[0] == 4.0 and 4.0 < rate[1] < 4.5 and rate[2] > 7


@pytest.mark.parametrize("market", MARKETS, ids=lambda market: market.name)
def test_every_market_fits_and_projects(market):
    league = make_league(weeks=30)
    rows = add_results(rows_for(league), league["player_games"])
    model = fit_market(rows, market, Settings(0.2, market.pulls[0]))
    result = project(rows[rows["position"].isin(market.positions)], market, model)
    assert result.notna().all().all() and (result["projection"] >= 0).all()
    without = fit_market(rows, market, Settings(0.2, market.pulls[0]), use_lines=False)
    assert "our_total" not in str(without) and "our_margin" not in str(without)


# --- The rule ---


def scored(gain, seasons=range(2018, 2023), games=60):
    """Players whose last-8 figures miss by `gain` more than the model does."""
    rows = []
    for season in seasons:
        for game in range(games):
            extra = gain[season] if isinstance(gain, dict) else gain
            rows.append(
                {"season": season, "game_id": f"{season}_{game}", "actual_rushing_yards": 50.0,
                 "projection": 45.0, "last8_rushing_yards": 45.0 - extra + game % 3 - 1,
                 "last8_median_rushing_yards": 45.0 - extra}
            )  # fmt: skip
    return pd.DataFrame(rows)


def test_the_pass_rule():
    assert compare_props.compare(scored(2.0), RUSHING)[1]
    assert not compare_props.compare(scored(-2.0), RUSHING)[1]
    four = {2018: 3, 2019: 3, 2020: 3, 2021: 3, 2022: -1}
    three = four | {2021: -1}
    assert compare_props.compare(scored(four), RUSHING)[1]
    assert not compare_props.compare(scored(three), RUSHING)[1]
    against, _ = compare_props.compare(scored(0.05), RUSHING)
    assert against["last8_average"]["low"] < 0  # too small to be sure


def test_the_bootstrap_draws_whole_games():
    random = np.random.default_rng(0)
    game_luck = np.repeat(random.normal(0, 1, 100), 10)  # ten linked players a game
    low, high = bootstrap_games(game_luck, np.repeat(np.arange(100), 10))
    alone_low, alone_high = bootstrap_games(game_luck, np.arange(1000))
    assert high - low > 2 * (alone_high - alone_low)


def test_settings_are_chosen_on_earlier_seasons_only():
    misses = [{2018: np.array([5.0]), 2019: np.array([1.0])},
              {2018: np.array([4.0]), 2019: np.array([9.0])}]  # fmt: skip
    assert compare_props.choose(misses, []) == 0
    assert compare_props.choose(misses, [2018]) == 1
    assert compare_props.choose(misses, [2018, 2019]) == 0


def test_nothing_after_2022_is_used():
    assert compare_props.LAST_SEASON == 2022
    lines = pd.read_csv(compare_props.LINES)
    assert lines["season"].max() == 2022 and lines["season"].min() == 2017


def test_only_a_missing_star_counts_as_one():
    league = make_league()
    stats = league["player_games"]
    league["statuses"][2018, 12, "A"]["Arb1"] = 1.0
    for carries, is_star in [(15.0, True), (14.0, False)]:
        stats.loc[stats["player_id"] == "Arb1", "carries"] = carries
        rows = rows_for(league)
        row = rows[(rows["player_id"] == "Arb2") & (rows["week"] == 12)].iloc[0]
        assert row["extra_carries"] > 0
        assert row["star_carries"] == (pytest.approx(row["extra_carries"]) if is_star else 0)
        assert (rows[rows["week"] < 12]["star_carries"] == 0).all()  # he played in those


def test_the_main_player_is_the_one_with_the_most_work_a_game():
    league = make_league()
    stats = league["player_games"]
    stats.loc[stats["player_id"] == "Arb1", "carries"] = 9.0
    stats.loc[stats["player_id"] == "Arb2", "carries"] = 5.0

    def is_out(player):
        league["statuses"][2018, 12, "A"] = {
            p: float(p == player) for p in league["statuses"][2018, 12, "A"]
        }
        rows = rows_for(league)
        rows = rows[rows["team"] == "A"]
        assert not rows[rows["week"] < 12]["main_out_carries"].any()
        return rows[rows["week"] == 12]["main_out_carries"].all()

    assert is_out("Arb1")  # there is no cutoff, so 9 carries can be the main back
    assert not is_out("Arb2")
