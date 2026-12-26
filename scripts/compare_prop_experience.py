"""Stage 16: does knowing a receiver is in his first two seasons improve his projection?

The rules were committed first, in outputs/stage16_definitions.md. Every season is predicted from
earlier ones. Nothing after 2022 is loaded, and nothing live changes.

Run from the project folder: python -m scripts.compare_prop_experience
"""

import json
from concurrent.futures import ProcessPoolExecutor
from functools import partial

import nflreadpy as nfl
import pandas as pd

from scripts.compare_prop_volume import SAVED as STAGE14
from scripts.compare_prop_volume import build_table, compare, load_inputs, misses, predict_all
from scripts.compare_props import OUTPUTS, RESULTS, SEASONS_NEEDED, TEST_YEARS
from src.prop_models import (
    MARKETS,
    Settings,
    bootstrap_games,
    expanded_group,
    fit_market,
    main_group,
    project,
)
from src.prop_volume import (
    EXPERIENCE_INPUTS,
    add_experience,
    add_inputs,
    beat_rates,
    find_young,
    idea_inputs,
)

SAVED = OUTPUTS / "stage16_results.json"
STATS = [market for market in MARKETS if market.name in ("receiving_yards", "receptions")]
OTHER_DRAWS = range(1, 21)


def load_rookie_seasons():
    players = nfl.load_players().to_pandas().dropna(subset=["gsis_id"])
    return players.drop_duplicates("gsis_id").set_index("gsis_id")["rookie_season"]


def prepare(rows, market, pull, is_training):
    """The stage 14 inputs and the new ones. `rows` has one market's players."""
    return add_experience(add_inputs(rows, market, pull, is_training), market.volume)


def keep_players(rows, market):
    rows = rows[rows["position"].isin(market.positions)]
    return rows[main_group(rows, market) | expanded_group(rows, market)]


def predict_season(tables, market, settings, ideas, season, penalty):
    """The same as in stage 14, with the new inputs."""
    rows = tables[settings.share_weight]
    rows = keep_players(rows[rows["season"] <= season], market)
    rows = prepare(rows, market, settings.pull, rows["season"] < season)
    extra = [pair for idea in ideas for pair in idea_inputs(idea, market)] + EXPERIENCE_INPUTS
    model = fit_market(
        rows[rows["season"] < season], market, settings, extra=extra, volume_penalty=penalty
    )
    test = rows[(rows["season"] == season) & main_group(rows, market)]
    return test.join(project(test, market, model))


def describe_group(before, after, market, chosen):
    before, after = before[chosen], after[chosen]
    actual = before[f"actual_{market.name}"]
    gain = misses(before, market)[1] - misses(after, market)[1]
    low, high = bootstrap_games(gain, before["game_id"])
    report = {"players": len(before), "gain": float(gain.mean()), "low": low, "high": high,
              "targets": float(before["actual_targets"].mean())}  # fmt: skip
    for name, rows in [("before", before), ("after", after)]:
        report[name] = {
            "average_miss": float(misses(rows, market)[1].mean()),
            "beat_us": float((actual > rows["projection"]).mean()),
            "our_targets": float(rows["volume"].mean()),
        }
    return report


def check_stat(tables, chosen, stage14, market):
    settings, earlier = chosen[market.name]["settings_used"], stage14[market.name]
    pulls = {season: earlier["pulls_used"][str(season)] for season in TEST_YEARS}
    before = predict_all(tables, market, settings, earlier["kept"], pulls)
    after = pd.concat(
        predict_season(tables, market, Settings(**settings[str(s)]), earlier["kept"], s, pulls[s])
        for s in TEST_YEARS
    )
    report = compare(before, after, market, use_final=True)
    final, gain = report["final"], misses(before, market)[1] - misses(after, market)[1]
    lows = [bootstrap_games(gain, before["game_id"], seed=seed)[0] for seed in OTHER_DRAWS]
    return {
        "label": market.label,
        "passed": bool(
            final["gain"] > 0 and final["seasons_won"] >= SEASONS_NEEDED and final["low"] > 0
        ),
        "volume": report["volume"],
        "final": final,
        "other_draws_above_zero": sum(low > 0 for low in lows),
        "years_1_2": describe_group(before, after, market, before["young"] == 1),
        "veterans": describe_group(before, after, market, before["young"] == 0),
        "beat_rates_before": beat_rates(before, before["projection"], market),
        "beat_rates_after": beat_rates(after, after["projection"], market),
    }


def build_young_table(data, records, chances, rookies, share_weight):
    rows = build_table(data, records, chances, share_weight)
    return rows.assign(young=find_young(rows, rookies))


def main():
    inputs, rookies = load_inputs(), load_rookie_seasons()
    chosen, stage14 = json.loads(RESULTS.read_text()), json.loads(STAGE14.read_text())
    weights = sorted({s["share_weight"] for m in STATS for s in chosen[m.name]["settings_used"].values()})
    with ProcessPoolExecutor(max_workers=3) as pool:
        tables = dict(zip(weights, pool.map(partial(build_young_table, *inputs, rookies), weights)))
    with ProcessPoolExecutor(max_workers=len(STATS)) as pool:
        results = list(pool.map(partial(check_stat, tables, chosen, stage14), STATS))
    for market, result in zip(STATS, results):
        final = result["final"]
        print(f"{result['label']}: {'PASSED' if result['passed'] else 'FAILED'}")
        print(f"  {final['before']:.4f} to {final['after']:.4f}, gain {final['low']:+.4f} to "
              f"{final['high']:+.4f}, won {final['seasons_won']} of 5, other draws above zero "
              f"{result['other_draws_above_zero']} of {len(OTHER_DRAWS)}")  # fmt: skip
    SAVED.write_text(json.dumps(dict(zip([m.name for m in STATS], results)), indent=1) + "\n")


if __name__ == "__main__":
    main()
