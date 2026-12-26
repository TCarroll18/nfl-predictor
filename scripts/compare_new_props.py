"""Stage 19: test RB receptions, RB receiving yards and QB rushing yards, on 2018-2022.

The rules were fixed first, in outputs/stage19_definitions.md. Every season is predicted from
earlier seasons only. Nothing after 2022 is loaded.

Run from the project folder:
    python -m scripts.compare_new_props check    (checks the inputs, scores nothing)
    python -m scripts.compare_new_props
"""

import json
import sys
from concurrent.futures import ProcessPoolExecutor
from functools import partial

import nflreadpy as nfl
import numpy as np
import pandas as pd

from scripts.compare_prop_experience import OTHER_DRAWS
from scripts.compare_props import (
    BARS,
    LAST_SEASON,
    TEST_YEARS,
    average_misses,
    choose,
    compare,
    load_everything,
)
from scripts.compare_stage5 import OUTPUTS
from src.prop_models import SHARE_WEIGHTS, bootstrap_games, expanded_group, main_group
from src.prop_new import (
    QB_RUSHING,
    RUN_COLUMNS,
    STATS,
    add_qb_history,
    add_run_results,
    add_snaps,
    fit_stat,
    list_starts,
    project_stat,
    settings_for,
    split_runs,
)
from src.prop_volume import find_snap_shares
from src.props import (
    FIRST_HISTORY_SEASON,
    FIRST_SNAP_SEASON,
    STATS as PLAYER_STATS,
    add_results,
    build_rows,
    load_starting_qbs,
    rate_teams,
    summarize_teams,
)

RESULTS = OUTPUTS / "stage19_results.json"
CHECKED_WEEK = (2021, 9)


def load_new():
    """Return (stage 10's data, snap shares, the runs of each player and game, all starters)."""
    seasons = range(FIRST_HISTORY_SEASON, LAST_SEASON + 1)
    snaps = nfl.load_snap_counts(list(range(FIRST_SNAP_SEASON, LAST_SEASON + 1))).to_pandas()
    snaps = find_snap_shares(snaps, nfl.load_players().to_pandas())
    plays = pd.concat([nfl.load_pbp([s]).select(RUN_COLUMNS).to_pandas() for s in seasons])
    return load_everything(), snaps, split_runs(plays), load_starting_qbs(seasons)


def build_table(data, snaps, runs, qbs, weight):
    """Every RB's and starting QB's row, with the new inputs."""
    games = data["games"]
    rows = build_rows(**data, share_weight=weight)
    rows = rows[rows["position"].isin(["RB", "QB"])].reset_index(drop=True)
    rows = add_snaps(rows, snaps, dict(zip(games["game_id"], games["kickoff"])))
    is_qb = rows["position"] == "QB"
    qb_rows = add_qb_history(rows[is_qb], games, list_starts(games, qbs, runs), weight)
    return pd.concat([rows[~is_qb], qb_rows]).sort_index()


def build_with_results(data, snaps, runs, qbs, weight):
    table = add_results(build_table(data, snaps, runs, qbs, weight), data["player_games"])
    return add_run_results(table, runs)


def check_for_leaks(data, snaps, runs, qbs):
    """Scramble a week's results and everything later. Its rows must not change."""
    season, week = CHECKED_WEEK
    games = data["games"]
    start = games[(games["season"] == season) & (games["week"] == week)]["kickoff"].min()
    late = set(games[games["kickoff"] >= start]["game_id"])
    this_week = set(games[(games["season"] == season) & (games["week"] == week)]["game_id"])
    random = np.random.default_rng(0)

    def scramble(table, ids, columns):
        table, rows = table.copy(), ids.isin(late)
        table[columns] = table[columns].astype(float)
        table.loc[rows, columns] = random.uniform(0, 30, (rows.sum(), len(columns)))
        return table

    player_games = scramble(data["player_games"], data["player_games"]["game_id"], PLAYER_STATS)
    new_games = games.astype({"home_score": float, "away_score": float})
    rows = new_games["game_id"].isin(late)
    new_games.loc[rows, ["home_score", "away_score"]] = random.integers(0, 60, (rows.sum(), 2))
    ratings = rate_teams(new_games, summarize_teams(player_games))
    changed = data | {"games": new_games, "player_games": player_games, "ratings": ratings}
    before = build_table(data, snaps, runs, qbs, 0.20)
    after = build_table(
        changed,
        scramble(snaps, snaps.index.get_level_values("game_id"), ["snap_share"]),
        scramble(runs, runs.index.get_level_values("game_id"), list(runs.columns)),
        qbs, 0.20,
    )  # fmt: skip
    key = ["game_id", "player_id"]
    before, after = before.set_index(key), after.set_index(key)
    ids = before.index.get_level_values("game_id")
    checked = before[~ids.isin(late) | ids.isin(this_week)]
    pd.testing.assert_frame_equal(checked, after.loc[checked.index], check_dtype=False)
    later = before[ids.isin(late - this_week)]
    shared = later.index.intersection(after.index)
    if later.loc[shared].equals(after.loc[shared]):
        raise ValueError("Scrambling changed nothing, so the check proves nothing.")
    print(f"No leaks: {len(checked)} rows through week {week} of {season} didn't change.")


def predict_season(tables, stat, settings, season):
    table = tables[settings.share_weight]
    table = table[table["position"].isin(stat.market.positions)]
    model = fit_stat(table[table["season"] < season], stat, settings)
    test = table[table["season"] == season]
    return test.join(project_stat(test, stat, model))


def predict_stat(tables, stat):
    """As in stage 10: each season's settings come from the earlier test seasons."""
    settings, market = settings_for(stat), stat.market
    predicted = {s: [predict_season(tables, stat, x, s) for x in settings] for s in TEST_YEARS}
    misses = [
        {s: (predicted[s][i]["projection"] - predicted[s][i][f"actual_{market.name}"])
            .abs()[main_group(predicted[s][i], market)] for s in TEST_YEARS}
        for i in range(len(settings))
    ]  # fmt: skip
    picks = {s: choose(misses, [y for y in TEST_YEARS if y < s]) for s in TEST_YEARS}
    table = pd.concat([predicted[s][picks[s]] for s in TEST_YEARS])
    return table, {str(s): vars(settings[i]) for s, i in picks.items()}, settings[choose(misses, TEST_YEARS)]


def simple_misses(table, market):
    """Average misses for our number and both bars."""
    actual = table[f"actual_{market.name}"]
    found = {"model": table["projection"]} | {
        bar: table[f"{start}_{market.name}"] for bar, start in BARS.items()
    }
    return {name: float((number - actual).abs().mean()) for name, number in found.items()}


def check_stat(tables, stat):
    table, settings, final = predict_stat(tables, stat)
    market = stat.market
    main = table[main_group(table, market)]
    against, passed = compare(main, market)
    actual = main[f"actual_{market.name}"]
    miss = (main["projection"] - actual).abs()
    draws = {
        bar: sum(bootstrap_games((main[f"{start}_{market.name}"] - actual).abs() - miss,
                                 main["game_id"], seed=seed)[0] > 0 for seed in OTHER_DRAWS)
        for bar, start in BARS.items()
    }  # fmt: skip
    quarter = pd.qcut(main["projection"].rank(method="first"), 4, labels=False)
    report = {
        "label": market.label, "passed": bool(passed), "players": len(main),
        "games": int(main["game_id"].nunique()), "misses": simple_misses(main, market),
        "against": against, "other_draws_above_zero": draws,
        "misses_by_season": {str(s): simple_misses(t, market) for s, t in main.groupby("season")},
        "average": {"ours": float(main["projection"].mean()), "actual": float(actual.mean()),
                    "last8": float(main[f"last8_{market.name}"].mean())},
        "beat_our_number": float((actual > main["projection"]).mean()),
        "beat_by_quarter": [float(v) for v in (actual > main["projection"]).groupby(quarter).mean()],
        "settings_used": settings, "final_settings": vars(final),
    }  # fmt: skip
    if market is QB_RUSHING:
        starts = main["last8_starts"].notna()
        gain = (main["last8_starts"] - actual).abs()[starts] - miss[starts]
        low, high = bootstrap_games(gain, main["game_id"][starts])
        report["against_last8_starts"] = {
            "players": int(starts.sum()), "gain": float(gain.mean()), "low": low, "high": high,
            "seasons_won": int((gain.groupby(main["season"][starts]).mean() > 0).sum()),
        }  # fmt: skip
        report["parts"] = {
            part: {"ours": float(main[f"{part}_{what}"].mean()),
                   "actual": float(main[f"actual_{what}_{part}"].mean())}
            for part in ["designed", "scramble", "kneel"] for what in ["runs"]
        }  # fmt: skip
    else:
        report["steps"] = {k: average_misses(main, market)[k] for k in ["volume", "efficiency"]}
        expanded = table[expanded_group(table, market)]
        report["expanded_role"] = {"players": len(expanded)} | simple_misses(expanded, market)
    return report


def show(name, r):
    print(f"\n{r['label']} ({name}): {'PASSED' if r['passed'] else 'FAILED'}, {r['players']} player games")
    print("  average miss:", {k: round(v, 3) for k, v in r["misses"].items()})
    for bar, a in r["against"].items():
        print(f"  gain over {bar}: {a['gain']:.4f} ({a['low']:.4f} to {a['high']:.4f}), won "
              f"{a['seasons_won']} of 5, other draws {r['other_draws_above_zero'][bar]} of 20, "
              f"{ {s: round(v, 3) for s, v in a['gain_by_season'].items()} }")  # fmt: skip
    for key in ["average", "beat_our_number", "beat_by_quarter", "against_last8_starts", "parts",
                "steps", "expanded_role", "final_settings"]:  # fmt: skip
        if key in r:
            print(f"  {key}: {r[key]}")


def main():
    options = sys.argv[1:]
    if options not in ([], ["check"]):
        sys.exit("The only option is check")
    data, snaps, runs, qbs = load_new()
    if data["games"]["season"].max() > LAST_SEASON:
        raise ValueError("A season is too late.")
    if options:
        check_for_leaks(data, snaps, runs, qbs)
    with ProcessPoolExecutor(max_workers=3) as pool:
        tables = dict(zip(SHARE_WEIGHTS, pool.map(partial(build_with_results, data, snaps, runs, qbs), SHARE_WEIGHTS)))
    table = tables[0.20]
    for stat in STATS:
        rows = table[main_group(table, stat.market) & table["season"].isin(TEST_YEARS)]
        print(f"{stat.name}: {len(rows)} player games, {len(rows) / rows['game_id'].nunique():.1f} a game")
    parts = table[table["position"] == "QB"]
    added = parts[[f"actual_yards_{p}" for p in ["designed", "scramble", "kneel"]]].sum(axis=1)
    print(f"QB runs add up to the official yards in {(added == parts['actual_rushing_yards']).mean():.1%} of games.")
    if options:
        return
    with ProcessPoolExecutor(max_workers=3) as pool:
        reports = dict(zip([s.name for s in STATS], pool.map(partial(check_stat, tables), STATS)))
    RESULTS.write_text(json.dumps(reports, indent=1) + "\n")
    for name, report in reports.items():
        show(name, report)


if __name__ == "__main__":
    main()
