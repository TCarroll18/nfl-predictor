"""Work out and lock the top receiver adjustment, by outputs/top_receiver_rules.md.

This isn't a test, and nothing passes or fails: it is the owner's decision. It uses 2018-2022
only, with each season projected from earlier seasons by the versions in use.

Run from the project folder: python -m scripts.make_top_receiver
"""

import json

import numpy as np
import pandas as pd

from scripts import compare_prop_role
from scripts.compare_prop_experience import STATS
from scripts.compare_props import LAST_SEASON, RESULTS, TEST_YEARS, load_everything, predict_season
from scripts.make_corner_boost import project_seasons
from src.prop_models import MARKETS, Settings, expanded_group, main_group
from src.props import add_results, build_rows
from src.top_receiver import TOP_RECEIVER, VERSION, find_top_receivers_out, loses_top_receiver

PASSING = next(market for market in MARKETS if market.name == "passing_yards")
KEPT = 0.5
LIMITS = {"receivers": (0.0, 0.15), "passing_yards": (-0.10, 0.0)}
DRAWS = 10_000


def work_out(actual, projected, games, affected, limits):
    """The size, from the average actual and projected numbers with and without the top receiver."""
    groups = {}
    for name, some in {"affected": affected, "others": ~affected}.items():
        groups[name] = {
            "players": int(some.sum()), "games": int(games[some].nunique()),
            "actual": float(actual[some].mean()), "projected": float(projected[some].mean()),
        }  # fmt: skip
        groups[name]["ratio"] = groups[name]["actual"] / groups[name]["projected"]
    full = groups["affected"]["ratio"] / groups["others"]["ratio"] - 1
    # Add up each game, then draw whole games.
    parts = pd.DataFrame({"game": games, "a1": actual.where(affected, 0), "p1": projected.where(affected, 0),
                          "a0": actual.where(~affected, 0), "p0": projected.where(~affected, 0)})  # fmt: skip
    parts, random = parts.groupby("game").sum().to_numpy(float), np.random.default_rng(0)
    draws = []
    for _ in range(DRAWS // 500):
        t = parts[random.integers(0, len(parts), (500, len(parts)))].sum(axis=1)
        draws.append((t[:, 0] / t[:, 1]) / (t[:, 2] / t[:, 3]) - 1)
    low, high = np.percentile(np.concatenate(draws), [2.5, 97.5])
    size = round(min(max(full * KEPT, limits[0]), limits[1]), 3) + 0.0
    return groups | {"full_effect": full, "range_95": [float(low), float(high)], "change": size}


def main():
    tables, data = compare_prop_role.build_everything()[0], load_everything()
    games = data["games"]
    if games["season"].max() > LAST_SEASON:
        raise ValueError("A season is too late.")
    wanted = set(games[games["season"].isin(TEST_YEARS)]["game_id"])
    found = find_top_receivers_out(games, data["player_games"], data["statuses"], wanted)
    print(f"{len(found)} of {2 * len(wanted)} team games had just lost their top receiver.")
    saved = json.loads(RESULTS.read_text())
    starts = json.loads(compare_prop_role.SAVED.read_text())
    details = {}
    for market in [*STATS, PASSING]:
        if market is PASSING:
            chosen = saved[market.name]["settings_used"]
            weights = {chosen[str(s)]["share_weight"] for s in TEST_YEARS}
            passers = {w: add_results(build_rows(**data, share_weight=w), data["player_games"]) for w in weights}
            rows = pd.concat([predict_season(passers, market, Settings(**chosen[str(s)]), s) for s in TEST_YEARS])
            start = saved[market.name]["main_group"]["final"]["model"]
        else:
            rows = project_seasons(market, tables)
            start = starts[market.name]["A"]["final"]["after"]
        actual, is_main = rows[f"actual_{market.name}"], main_group(rows, market)
        if abs((rows["projection"] - actual).abs()[is_main].mean() - start) > 1e-6:
            raise ValueError(f"{market.label}: these aren't the projections in use.")
        affected = loses_top_receiver(rows, found)
        groups = {"main": is_main}
        if market is not PASSING:
            groups["expanded role"] = expanded_group(rows, market)
        limits = LIMITS.get(market.name, LIMITS["receivers"])
        details[market.name] = {
            name: work_out(actual[g], rows["projection"][g], rows["game_id"][g], affected[g], limits)
            for name, g in groups.items()
        }
    result = {
        "version": VERSION, "in_use": True, "passed_our_test": False,
        "used_because": "Owner's decision on December 28, 2026. It hasn't passed the usual test",
        "worked_out_on": "2018-2022", "rules": "outputs/top_receiver_rules.md",
        "changes": {m: {g: r["change"] for g, r in groups.items()} for m, groups in details.items()},
        "details": details,
    }  # fmt: skip
    TOP_RECEIVER.write_text(json.dumps(result, indent=1) + "\n")
    for market, groups in details.items():
        for name, r in groups.items():
            a = r["affected"]
            print(f"{market}, {name}: {a['players']} players, {a['games']} games, {a['projected']:.2f} projected, "
                  f"{a['actual']:.2f} actual, others' ratio {r['others']['ratio']:.3f}, full {r['full_effect']:+.1%} "
                  f"({r['range_95'][0]:+.1%} to {r['range_95'][1]:+.1%}), use {r['change']:+.1%}")  # fmt: skip


if __name__ == "__main__":
    main()
