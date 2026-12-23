"""Tests for the one-time backtest. They use made-up games, never the real ones."""

import json

import pandas as pd
import pytest

from scripts import run_line_backtest as backtest


@pytest.fixture
def folder(tmp_path, monkeypatch):
    saved = pd.DataFrame(
        {"game_id": ["a", "b", "c"], "margin": [4, 0, 3], "total": [44, 40, 51],
         "margin_model": [5.0, 5.0, 8.0], "margin_market": [3.0, 3.0, 3.0],
         "total_model": [47.0, 38.0, 45.0], "total_market": [44.0, 44.0, 44.5]}
    )  # fmt: skip
    results = {"last_game_date": "2026-12-21"}
    for name in ["margin", "total"]:
        misses = {
            who: float((saved[f"{name}_{who}"] - saved[name]).abs().mean())
            for who in ["model", "market"]
        }
        results[name] = {"games": 3, "average_miss": misses}
    saved.to_csv(tmp_path / "saved.csv", index=False)
    (tmp_path / "stage8.json").write_text(json.dumps(results))
    monkeypatch.setattr(backtest, "PREDICTIONS", tmp_path / "saved.csv")
    monkeypatch.setattr(backtest, "STAGE8_RESULTS", tmp_path / "stage8.json")
    monkeypatch.setattr(backtest, "RESULTS", tmp_path / "results.json")
    monkeypatch.setattr(backtest, "check_is_on_github", lambda: "abc")
    return tmp_path


def test_backtest_counts_like_live_games(folder):
    backtest.final()
    report = json.loads((folder / "results.json").read_text())
    spread, total = report["spread"]["record"], report["total"]["record"]
    # Game b is a 20-20 tie: the spread and total still count.
    assert (spread["wins"], spread["losses"], spread["pushes"]) == (1, 1, 1)
    assert (total["wins"], total["losses"], total["pushes"]) == (2, 0, 1)
    assert report["spread"]["movement"]["games"] == 0
    assert report["code_commit"] == "abc"


def test_backtest_only_runs_once(folder):
    backtest.final()
    before = (folder / "results.json").read_text()
    with pytest.raises(SystemExit, match="only runs once"):
        backtest.final()
    assert (folder / "results.json").read_text() == before


def test_check_shows_and_saves_no_results(folder, capsys):
    backtest.check()
    assert not (folder / "results.json").exists()
    shown = capsys.readouterr().out
    assert "wins" not in shown and "3 games" in shown


def test_changed_predictions_are_refused(folder):
    saved = pd.read_csv(folder / "saved.csv")
    saved.loc[0, "margin_model"] = 9.0
    saved.to_csv(folder / "saved.csv", index=False)
    with pytest.raises(SystemExit, match="don't match"):
        backtest.final()
    assert not (folder / "results.json").exists()
