"""Tests for stage 20. Every player is made up. No internet."""

import numpy as np
import pandas as pd
import pytest

from scripts.compare_stage20 import best_multiplier, judge
from src.prop_backups import add_missing_lead, find_missing_leads
from src.props import STATS

GAMES = pd.DataFrame(
    {"game_id": [f"g{i}" for i in range(1, 8)], "season": 2020, "week": range(1, 8), "home_team": "A", "away_team": "B"}
)


def play(game, player, carries, position="RB"):
    return dict.fromkeys(STATS, 0) | {"game_id": game, "team": "A", "player_id": player, "position": position, "carries": carries}


def find(statuses, games=7):
    rows = [play("g1", "lead", 15), play("g1", "back", 5), play("g1", "qb", 30, "QB")]
    # The back stays behind him: with a big enough role, he would become the lead back himself.
    rows += [play(f"g{i}", who, n, where) for i in range(2, games) for who, n, where in
             [("back", 5, "RB"), ("qb", 45, "QB")]]
    return find_missing_leads(GAMES, pd.DataFrame(rows), {(2020, week, "A"): s for week, s in statuses.items()}, 0.3)


def test_the_lead_back_counts_only_when_he_cant_play():
    here = {"back": 0.0}
    assert find({1: here, 2: here | {"lead": 1.0}}) == {("g2", "A"): pytest.approx(15 / 50)}  # the QB can't be the lead
    assert ("g2", "A") in find({2: here})  # no longer on the team
    assert find({2: here | {"lead": 0.3}}) == {}  # Questionable backs may play
    assert find({}) == {}


def test_he_no_longer_counts_after_four_games_without_him():
    found = find({week: {"back": 0.0, "lead": 1.0} for week in range(2, 8)})
    assert [game for game, _ in found] == ["g2", "g3", "g4", "g5"]


def test_the_next_back_has_the_highest_usual_share():
    rows = pd.DataFrame(
        {"game_id": ["g2"] * 3 + ["g3"], "team": "A", "player_id": ["x", "y", "w", "x"],
         "position": ["RB", "RB", "WR", "RB"], "share_carries": [0.1, 0.3, 0.9, 0.2]}
    )  # fmt: skip
    found = add_missing_lead(rows, {("g2", "A"): 0.6})
    assert list(found["lead_out_next"][[0, 1, 3]]) == [0, 0.6, 0]
    assert list(found["lead_out_other"][[0, 1, 3]]) == [0.6, 0, 0]


def test_the_multiplier_gives_the_lowest_average_miss_even_with_repeated_row_numbers():
    random = np.random.default_rng(1)
    rows = pd.DataFrame({"projection": random.uniform(5, 90, 400), "actual": random.gamma(2, 25, 400)},
                        index=np.r_[0:200, 0:200])  # fmt: skip
    numbers = np.linspace(0.3, 2, 1701)
    misses = [(rows["projection"] * n - rows["actual"]).abs().mean() for n in numbers]
    assert best_multiplier(rows) == pytest.approx(numbers[int(np.argmin(misses))], abs=0.002)


def test_the_rule_needs_four_seasons():
    rows = pd.DataFrame({"game_id": range(500), "season": np.repeat(range(2018, 2023), 100)})
    actual, before = pd.Series(0.0, range(500)), pd.Series(5.0, range(500))
    assert judge(before, before - 1, actual, rows)["passed"]
    worse = before - 1 + 1.5 * rows["season"].isin([2018, 2019])
    result = judge(before, worse, actual, rows)
    assert result["gain"] > 0 and result["seasons_won"] == 3 and not result["passed"]
