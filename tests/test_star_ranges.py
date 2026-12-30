"""Tests for the star ratings' ranges, with made-up players whose real chances are known."""

import numpy as np
import pandas as pd
import pytest

from src.star_ranges import (
    INPUTS,
    STAT,
    chance_over,
    describe_past,
    find_inputs,
    find_leans,
    find_quantiles,
    fit_leaning,
    fit_shared,
    is_replacing,
    place,
)


def make_players(count, seed=0, push=0.0, stretch=0.0):
    """Results that are normal in square roots. The spread input can move or widen them."""
    random = np.random.default_rng(seed)
    projection = random.uniform(15, 90, count)
    inputs = pd.DataFrame(0.0, index=range(count), columns=INPUTS)
    inputs["our_margin"] = random.normal(0, 6, count)
    width = 1.5 * np.exp(stretch * inputs["our_margin"])
    miss = random.normal(0, 1, count) * width + push * inputs["our_margin"]
    return projection, np.clip(np.sqrt(projection) + miss, 0, None) ** 2, inputs


def test_the_shared_range_gives_chances_that_come_true():
    model = fit_shared(*make_players(20_000)[:2])
    projection, actual, _ = make_players(20_000, seed=1)
    center, width = place(model, projection)
    for times in [0.8, 1.2]:  # lines below and above the projection
        line = np.floor(projection * times) + 0.5
        chance, over = chance_over(model, center, width, line), actual > line
        checked = 0
        for low in np.arange(0.2, 0.8, 0.05):
            group = (chance >= low) & (chance < low + 0.05)
            if group.sum() >= 1000:
                assert over[group].mean() == pytest.approx(chance[group].mean(), abs=0.03)
                checked += 1
        assert checked >= 2


def test_the_leaning_range_learns_what_moves_and_widens_it():
    projection, actual, inputs = make_players(20_000, push=0.1, stretch=0.05)
    model = fit_leaning(projection, actual, inputs)
    same = np.full(2, 50.0)
    two = pd.DataFrame(0.0, index=range(2), columns=INPUTS).assign(our_margin=[-7.0, 7.0])
    center, width = place(model, same, two)
    assert center[1] - center[0] == pytest.approx(1.4, abs=0.2)
    assert width[1] > 1.4 * width[0]
    leans = find_leans(model, two)
    assert leans["our_margin"][1] > 0 > leans["our_margin"][0]
    assert leans.drop(columns="our_margin").abs().to_numpy().max() < 0.05


def test_a_higher_line_never_has_a_better_chance_and_the_middle_half_is_in_order():
    projection, actual, inputs = make_players(3000, push=0.1)
    model = fit_leaning(projection, actual, inputs)
    center, width = place(model, np.full(100, 40.0), inputs.head(100))
    chances = np.array([chance_over(model, center, width, line) for line in np.arange(0.5, 150)])
    assert (np.diff(chances, axis=0) <= 1e-12).all() and chances.min() >= 0.01 and chances.max() <= 0.99
    low, high = find_quantiles(model, center, width)
    assert (low >= 0).all() and (high > low).all()


def test_a_whole_number_line_leaves_out_the_push():
    model = fit_shared(*make_players(5000)[:2])
    center, width = place(model, np.array([40.0]))
    below, on, above = (chance_over(model, center, width, line)[0] for line in [39.5, 40, 40.5])
    assert above < on < below


def test_a_blank_input_counts_as_average():
    projection, actual, inputs = make_players(3000, push=0.1)
    model = fit_leaning(projection, actual, inputs)
    row = inputs.head(1)
    blank = row.assign(our_margin=np.nan)
    usual = row.assign(our_margin=model["averages"]["our_margin"])
    assert place(model, [40.0], blank)[0][0] == pytest.approx(place(model, [40.0], usual)[0][0])


def test_what_is_known_about_a_player_never_includes_the_same_game():
    games = [f"G{i}" for i in range(12)]
    kickoffs = {game: pd.Timestamp("2022-09-01") + pd.Timedelta(days=7 * i) for i, game in enumerate(games)}
    random = np.random.default_rng(0)
    played = pd.DataFrame({"game_id": games, "player_id": "A", "carries": random.integers(1, 20, 12),
                           "targets": random.integers(1, 9, 12), "attempts": 0})  # fmt: skip
    stats = played[["game_id", "player_id"]].assign(receiving_air_yards=random.uniform(0, 90, 12), passing_air_yards=0.0)
    rows = pd.DataFrame({"game_id": games, "player_id": "A", "kickoff": [kickoffs[g] for g in games]})
    from src.star_ranges import add_past

    before = add_past(rows, describe_past(played, stats, kickoffs))
    changed, changed_stats = played.copy(), stats.copy()
    changed.loc[8:, ["carries", "targets"]] = 50
    changed_stats.loc[8:, "receiving_air_yards"] = 999.0
    after = add_past(rows, describe_past(changed, changed_stats, kickoffs))
    pd.testing.assert_frame_equal(before.head(9), after.head(9))
    assert not before.iloc[9:].equals(after.iloc[9:])
    assert before["varies_carries"].isna().tolist()[:2] == [True, False]
    assert before["varies_carries"][11] == pytest.approx(played["carries"][3:11].std(ddof=0) / played["carries"][3:11].mean())


def make_rows(**changes):
    row = {"position": "WR", "games": 10, "last8_targets": 2.0, "moving_up": True, "main_out_targets": True}
    return pd.DataFrame([row | changes])


def test_only_an_expanded_role_with_the_main_player_out_counts_as_replacing_him():
    stat = STAT["receiving_yards"]
    assert is_replacing(make_rows(), stat).tolist() == [True]
    for change in [{"main_out_targets": False}, {"last8_targets": 6.0}, {"moving_up": False}]:
        assert is_replacing(make_rows(**change), stat).tolist() == [False]


def test_inputs_use_the_right_columns_for_each_stat():
    row = {"our_margin": 3, "our_total": 44, "wind": 5, "volume": 7, "questionable": 1.0, "opponent_runs": 11,
           "opponent_yards_per_target": 8, "opponent_yards_per_carry": 4, "depth_targets": 9, "depth_attempts": 7.5,
           "varies_targets": 0.4, "varies_carries": 0.6, "extra_targets": 0.1, "main_out_targets": True}  # fmt: skip
    rows = pd.DataFrame([row])
    receiver, passer = find_inputs(rows, STAT["receiving_yards"]), find_inputs(rows, STAT["qb_rushing_yards"])
    assert receiver.iloc[0].to_dict() == {"our_margin": 3, "our_total": 44, "matchup": 8, "wind": 5, "depth": 9,
                                          "workload": 7, "varies": 0.4, "missing": 0.1, "questionable": 1}  # fmt: skip
    assert passer.iloc[0][["matchup", "varies", "missing"]].tolist() == [11, 0.6, 1] and passer["depth"].isna().all()
