"""Tests for the chance of going over. They use made-up projections."""

import numpy as np
import pandas as pd
import pytest

from src.prop_chances import (
    SHAPES,
    chance_of_over,
    fit_chances,
    practice_line,
    typical_miss,
)


def make_rows(size=6000, seed=0):
    random = np.random.default_rng(seed)
    projection = random.uniform(20, 90, size)
    rows = pd.DataFrame({"projection": projection, "mean": projection})
    return rows, np.round(projection + random.normal(0, 0.3 * projection))


@pytest.mark.parametrize("shape", SHAPES)
def test_chances_match_what_happens(shape):
    past, actual = make_rows()
    model = fit_chances(past, actual, shape)
    test, result = make_rows(seed=1)
    line = np.floor(test["projection"] * 1.15) + 0.5
    chance = chance_of_over(test, line, model)
    assert chance.mean() == pytest.approx((result > line).mean(), abs=0.03)


@pytest.mark.parametrize("shape", SHAPES)
def test_a_higher_line_is_harder_and_a_higher_projection_easier(shape):
    past, actual = make_rows()
    model = fit_chances(past, actual, shape)
    same = pd.DataFrame({"projection": [60.0] * 3, "mean": [60.0] * 3})
    chances = chance_of_over(same, [40.5, 60.5, 80.5], model)
    assert chances[0] > chances[1] > chances[2]
    players = pd.DataFrame({"projection": [40.0, 80.0], "mean": [40.0, 80.0]})
    assert np.diff(chance_of_over(players, [60.5, 60.5], model))[0] > 0


def test_misses_grow_with_the_projection():
    past, actual = make_rows()
    model = fit_chances(past, actual, "normal")
    small, big = typical_miss([20, 80], model)
    assert small == pytest.approx(6, rel=0.2) and big == pytest.approx(24, rel=0.2)


def test_a_push_is_left_out():
    past, actual = make_rows()
    model = fit_chances(past, actual, "normal")
    row = pd.DataFrame({"projection": [60.0], "mean": [60.0]})
    # Over 60 means 61 or more, and under means 59 or less, so 60 itself favors neither.
    assert chance_of_over(row, 60, model)[0] == pytest.approx(0.5)


def test_practice_lines_are_half_numbers():
    rows = pd.DataFrame({"last8_median_receptions": [4.0, 4.5, 0.0]})
    assert practice_line(rows, "receptions").tolist() == [4.5, 4.5, 0.5]
