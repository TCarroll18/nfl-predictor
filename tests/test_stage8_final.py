"""Tests for the stage 8 test script. They use made-up games, not real results."""

import json

import numpy as np
import pandas as pd
import pytest

from scripts import run_stage8_test
from scripts.compare_stage8 import METHODS
from scripts.run_stage8_test import build_report, predict

FROZEN = {
    "margin": {"points_per_log_odds": 7.0, "likely_range": 10.0},
    "total": {"update_weight": 0.15, "likely_range": 10.0, "constant": 1.0, "inputs": {}},
}


def make_predictions(total_miss):
    count = 400
    actual = np.random.default_rng(0).normal(45, 10, count)
    table = pd.DataFrame(
        {"season": np.repeat([2023, 2024, 2025, 2026], count // 4),
         "margin": actual - 45, "total": actual}
    )  # fmt: skip
    for what in ["margin", "total"]:
        for name in METHODS:
            table[f"{what}_{name}"] = table[what] + 5
    table["total_model"] = table["total"] + total_miss
    return table


def test_report_compares_seasons_and_the_likely_range():
    report = build_report(make_predictions(3), FROZEN)
    assert report["total_beat_both_simple_averages"] is True
    assert report["total"]["gain_by_season"]["2024"]["market"]["gain"] == pytest.approx(2)
    assert report["total"]["likely_range"]["share_inside"] == 1
    worse = build_report(make_predictions(12), FROZEN)
    assert worse["total_beat_both_simple_averages"] is False
    assert worse["total"]["likely_range"]["share_inside"] == 0


def test_averages_use_only_earlier_seasons(monkeypatch):
    history = pd.DataFrame(
        {"season": [2014, 2015, 2022, 2023, 2024], "margin": [99, 2, 4, 9, 99],
         "total": [99, 40, 50, 60, 99], "recent_margin": 0.0, "recent_total": 44.0,
         "spread_line": 3.0, "total_line": 45.0}
    )  # fmt: skip
    monkeypatch.setattr(
        run_stage8_test, "frozen_models",
        lambda: {run_stage8_test.CHOSEN: lambda games: np.full(len(games), 0.6)},
    )  # fmt: skip
    predicted = predict({0.15: history}, history, FROZEN)
    assert list(predicted["total_all_earlier"]) == [45, 50]
    assert list(predicted["margin_all_earlier"]) == [3, 5]
    assert list(predicted["total_model"]) == [45, 45]
    assert (predicted["margin_model"] > 0).all()


def test_the_final_test_only_runs_once(tmp_path, monkeypatch):
    results = tmp_path / "results.json"
    results.write_text(json.dumps({}))
    monkeypatch.setattr(run_stage8_test, "RESULTS", results)
    with pytest.raises(SystemExit, match="already been run"):
        run_stage8_test.final()
    assert results.read_text() == "{}"
