"""Stage 25: test a boost for replacements when the main player is out, on 2018-2022.

The rules were committed first, in outputs/stage25_definitions.md. Leaks are checked before
anything is scored. Nothing after 2022 is loaded, and nothing live changes.

Run from the project folder: python -m scripts.compare_replacements
"""

import json
from concurrent.futures import ProcessPoolExecutor

import numpy as np
import pandas as pd

from scripts import compare_back_role, compare_prop_role
from scripts.compare_prop_experience import STAGE14, STATS, keep_players, prepare
from scripts.compare_props import LAST_SEASON, OUTPUTS, RESULTS, TEST_YEARS, load_everything
from scripts.compare_stage20 import RUSHING, describe, predict_backs
from src.prop_models import Settings, expanded_group, fit_market, main_group, project
from src.prop_volume import EXPERIENCE_INPUTS, idea_inputs
from src.props import MAIN_AMONG, build_rows
from src.props import STATS as COUNTS

SAVED = OUTPUTS / "stage25_results.json"
CHECKED_WEEK = (2021, 9)
BOOST = ("share", "replacement")
FLAGS = ["moving_up", *(f"main_out_{volume}" for volume in MAIN_AMONG)]


def add_boost(rows, market):
    """1 for someone moving into a starting spot while his team's main player is out."""
    boosted = rows["moving_up"].astype(bool) & rows[f"main_out_{market.volume}"].astype(bool)
    return rows.assign(replacement=boosted.astype(float))


def check_for_leaks():
    """Scramble a week's results and everything later. Who gets the boost must not change."""
    data = load_everything()
    if data["games"]["season"].max() > LAST_SEASON:
        raise ValueError("A season is too late.")
    season, week = CHECKED_WEEK
    games, random = data["games"], np.random.default_rng(0)
    now = (games["season"] == season) & (games["week"] == week)
    late = set(games[games["kickoff"] >= games[now]["kickoff"].min()]["game_id"])
    changed = data["player_games"].copy()
    rows = changed["game_id"].isin(late)
    changed[COUNTS] = changed[COUNTS].astype(float)
    changed.loc[rows, COUNTS] = random.uniform(0, 30, (rows.sum(), len(COUNTS)))
    changed = changed[~rows | (random.random(len(changed)) < 0.5)]
    before, after = (
        build_rows(**(data | {"player_games": table}), share_weight=0.3)
        .set_index(["game_id", "player_id"])[FLAGS].sort_index()
        for table in (data["player_games"], changed)
    )  # fmt: skip
    known = set(games["game_id"]) - late | set(games[now]["game_id"])
    old, new = (t[t.index.get_level_values("game_id").isin(known)] for t in (before, after))
    pd.testing.assert_frame_equal(old, new)
    if not old.any().all() or before.sum().equals(after.sum()):
        raise ValueError("The check proves nothing.")
    return f"No leaks: {len(old)} rows through week {week} of {season} didn't change."


def test_backs():
    tables = compare_back_role.build_everything()[0]
    tables = {weight: add_boost(table, RUSHING) for weight, table in tables.items()}
    chosen = json.loads(RESULTS.read_text())["rushing_yards"]["settings_used"]
    now = compare_back_role.EXTRA

    def predict(extra):
        parts = [predict_backs(tables, Settings(**chosen[str(s)]), extra, s) for s in TEST_YEARS]
        return pd.concat(p for p, _ in parts), dict(zip(TEST_YEARS, (m for _, m in parts)))

    start = json.loads(compare_back_role.SAVED.read_text())["main_group"]["after"]
    return {RUSHING.name: report(RUSHING, predict(now)[0], *predict([*now, BOOST]), start)}


def test_receivers():
    tables = compare_prop_role.build_everything()[0]
    chosen, stage14 = json.loads(RESULTS.read_text()), json.loads(STAGE14.read_text())
    starts = json.loads(compare_prop_role.SAVED.read_text())
    found = {}
    for market in STATS:
        earlier = stage14[market.name]
        now = [pair for idea in earlier["kept"] for pair in idea_inputs(idea, market)]
        now += (EXPERIENCE_INPUTS if market.name == "receiving_yards" else []) + [("share", "role_A")]

        def predict(extra):
            parts, models = [], {}
            for s in TEST_YEARS:
                settings = Settings(**chosen[market.name]["settings_used"][str(s)])
                rows = tables[settings.share_weight]
                rows = keep_players(rows[rows["season"] <= s], market)
                rows = prepare(add_boost(rows, market), market, settings.pull, rows["season"] < s)
                models[s] = fit_market(rows[rows["season"] < s], market, settings, extra=extra,
                                       volume_penalty=earlier["pulls_used"][str(s)])  # fmt: skip
                test = rows[rows["season"] == s]
                parts.append(test.join(project(test, market, models[s])))
            return pd.concat(parts), models

        start = starts[market.name]["A"]["final"]["after"]
        found[market.name] = report(market, predict(now)[0], *predict([*now, BOOST]), start)
    return found


def range_98(gain, games, repeats=10_000, seed=0):
    """A 98% range for the average gain, drawing whole games."""
    table = pd.DataFrame({"gain": gain.to_numpy(), "game": games.to_numpy()})
    table = table.groupby("game")["gain"].agg(["sum", "size"]).to_numpy(dtype=float)
    random, averages = np.random.default_rng(seed), []
    for _ in range(repeats // 500):
        drawn = table[random.integers(0, len(table), size=(500, len(table)))].sum(axis=1)
        averages.append(drawn[:, 0] / drawn[:, 1])
    low, high = np.percentile(np.concatenate(averages), [1, 99])
    return float(low), float(high)


def report(market, before, after, models, start):
    actual, ours, new = before[f"actual_{market.name}"], before["projection"], after["projection"]
    is_main = main_group(before, market)
    if not np.isclose((ours - actual).abs()[is_main].mean(), start):
        raise ValueError(f"{market.label}: the starting point isn't the version in use.")
    projected = is_main | expanded_group(before, market)
    boosted = projected & (before["replacement"] == 1)
    groups = {"boosted": boosted, "below_cutoff": boosted & ~is_main, "everyone": projected}
    result = {}
    for name, g in groups.items():
        gain = (ours - actual).abs()[g] - (new - actual).abs()[g]
        seasons = gain.groupby(before["season"][g]).mean()
        low, high = range_98(gain, before["game_id"][g])
        work = before[f"actual_{market.volume}"][g]
        result[name] = {
            "players": int(g.sum()), "games": int(before["game_id"][g].nunique()),
            "before": float((ours - actual).abs()[g].mean()), "after": float((new - actual).abs()[g].mean()),
            "gain": float(gain.mean()), "low_98": low, "high_98": high,
            "seasons_won": int((seasons > 0).sum()),
            "gain_by_season": {str(s): float(v) for s, v in seasons.items()},
            "now": describe(ours[g], actual[g], before[g]), "new": describe(new[g], actual[g], before[g]),
            "work": {"now": float(before["volume"][g].mean()), "new": float(after["volume"][g].mean()),
                     "actual": float(work.mean())},
        }  # fmt: skip
    weights = {s: m["share"]["inputs"]["replacement"] for s, m in models.items()}
    result["boost_to_share"] = {str(s): w["weight"] / w["spread"] for s, w in weights.items()}
    main = result["boosted"]
    result["rule"] = {
        "lower_miss": main["gain"] > 0,
        "five_of_five_seasons": main["seasons_won"] == len(TEST_YEARS),
        "98_range_above_zero": main["low_98"] > 0,
        "everyone_no_worse": result["everyone"]["gain"] >= 0,
    }
    return result | {"passed": all(result["rule"].values())}


def show(name, result):
    print(f"\n##### {name}: {'PASSED' if result['passed'] else 'FAILED'}  {result['rule']}")
    for group in ["boosted", "below_cutoff", "everyone"]:
        r = result[group]
        print(f"{group}: {r['players']} players, {r['games']} games, {r['before']:.4f} to {r['after']:.4f}, gain "
              f"{r['gain']:+.4f} ({r['low_98']:+.4f} to {r['high_98']:+.4f}), won {r['seasons_won']} of 5, "
              f"{ {s: round(g, 3) for s, g in r['gain_by_season'].items()} }")  # fmt: skip
        for key in ["now", "new"]:
            print(f"   {key}: beat us {r[key]['beat_us']:.1%} ({r[key]['low']:.1%} to {r[key]['high']:.1%})")
        print("   work", {k: round(v, 2) for k, v in r["work"].items()})
    print("boost to his share", {s: round(v, 4) for s, v in result["boost_to_share"].items()})


def main():
    print(check_for_leaks(), flush=True)  # first, and it stops everything if it fails
    with ProcessPoolExecutor(max_workers=2) as pool:
        jobs = [pool.submit(test) for test in (test_backs, test_receivers)]
        results = {name: r for job in jobs for name, r in job.result().items()}
    SAVED.write_text(json.dumps(results, indent=1) + "\n")
    for name, result in results.items():
        show(name, result)


if __name__ == "__main__":
    main()
