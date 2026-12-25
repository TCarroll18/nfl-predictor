"""Stage 14: test three ideas for better player volume on 2018-2022, in a fixed order.

The rules were committed first, in outputs/stage14_definitions.md. Every season is predicted from
earlier ones. Nothing after 2022 is loaded, and nothing live changes.

Run from the project folder: python -m scripts.compare_prop_volume
"""

import json
from concurrent.futures import ProcessPoolExecutor
from functools import partial

import numpy as np
import pandas as pd

from scripts.compare_props import (
    LAST_SEASON,
    OUTPUTS,
    RESULTS,
    SEASONS_NEEDED,
    TEST_YEARS,
    load_everything,
)
from src.prop_models import (
    MARKETS,
    PENALTY,
    SHARE_WEIGHTS,
    Settings,
    bootstrap_games,
    expanded_group,
    fit_market,
    main_group,
    project,
)
from src.prop_volume import (
    IDEAS,
    LESS_PULL,
    QUALITY,
    add_inputs,
    add_records,
    beat_rates,
    describe_records,
    idea_inputs,
    load_chances,
    passes_final_check,
)
from src.props import FIRST_HISTORY_SEASON, add_results, build_rows, load_starting_qbs

PENALTIES = [PENALTY, 30, 10]  # today's first, so a tie or no history keeps it
SAVED = OUTPUTS / "stage14_results.json"


def build_table(data, records, chances, share_weight):
    rows = add_results(build_rows(**data, share_weight=share_weight), data["player_games"])
    return add_records(rows, records, chances)


def predict_season(tables, market, settings, ideas, season, penalty):
    """Predict one season's main group from earlier seasons."""
    rows = tables[settings.share_weight]
    rows = rows[(rows["season"] <= season) & rows["position"].isin(market.positions)]
    rows = rows[main_group(rows, market) | expanded_group(rows, market)]
    rows = add_inputs(rows, market, settings.pull, rows["season"] < season)
    extra = [pair for idea in ideas for pair in idea_inputs(idea, market)]
    model = fit_market(
        rows[rows["season"] < season], market, settings, extra=extra, volume_penalty=penalty
    )
    test = rows[(rows["season"] == season) & main_group(rows, market)]
    return test.join(project(test, market, model))


def misses(rows, market):
    """Return the misses in volume and in the final number."""
    volume = (rows["volume"] - rows[f"actual_{market.volume}"]).abs()
    return volume, (rows["projection"] - rows[f"actual_{market.name}"]).abs()


def predict_all(tables, market, chosen, ideas, penalties):
    return pd.concat(
        predict_season(tables, market, Settings(**chosen[str(s)]), ideas, s, penalties[s])
        for s in TEST_YEARS
    )


def choose_penalties(tables, market, chosen):
    """For each season, the pull with the lowest volume miss on earlier test seasons."""
    found = {
        penalty: [
            misses(predict_season(tables, market, Settings(**chosen[str(s)]), [LESS_PULL], s, penalty), market)[0]
            for s in TEST_YEARS
        ]
        for penalty in PENALTIES
    }  # fmt: skip
    picks = {TEST_YEARS[0]: PENALTY}
    for i, season in enumerate(TEST_YEARS[1:], start=1):
        averages = [np.concatenate(found[p][:i]).mean() for p in PENALTIES]
        picks[season] = PENALTIES[int(np.argmin(averages))]
    return picks


def compare(before, after, market, use_final):
    """Judge an idea by the volume or the final number, against what was kept before it."""
    old, new = misses(before, market), misses(after, market)
    report = {}
    for name, a, b in [("volume", old[0], new[0]), ("final", old[1], new[1])]:
        gain = a - b
        low, high = bootstrap_games(gain, before["game_id"])
        seasons = gain.groupby(before["season"]).mean()
        report[name] = {
            "before": float(a.mean()), "after": float(b.mean()), "gain": float(gain.mean()),
            "low": low, "high": high, "seasons_won": int((seasons > 0).sum()),
            "gain_by_season": {str(s): float(v) for s, v in seasons.items()},
        }  # fmt: skip
    main = report["final" if use_final else "volume"]
    passed = main["gain"] > 0 and main["seasons_won"] >= SEASONS_NEEDED and main["low"] > 0
    report["kept"] = bool(passed and report["final"]["gain"] >= 0)
    return report


def check_market(tables, chosen, market):
    chosen = chosen[market.name]["settings_used"]
    usual = dict.fromkeys(TEST_YEARS, PENALTY)
    picks = choose_penalties(tables, market, chosen)
    start = before = predict_all(tables, market, chosen, [], usual)
    kept, penalties, reports = [], usual, {}
    for idea in IDEAS:
        pulls = picks if idea == LESS_PULL else penalties
        after = predict_all(tables, market, chosen, [*kept, idea], pulls)
        reports[idea] = compare(before, after, market, use_final=idea == QUALITY)
        reports[idea]["beat_rates"] = beat_rates(after, after["projection"], market)
        if reports[idea]["kept"]:
            kept, penalties, before = [*kept, idea], pulls, after
    rates = [beat_rates(rows, rows["projection"], market) for rows in [start, before]]
    return {
        "label": market.label,
        "players": len(start),
        "average_miss": float(misses(start, market)[1].mean()),
        "pulls_used": {str(s): p for s, p in picks.items()},
        "ideas": reports,
        "kept": kept,
        "beat_rates_before": rates[0],
        "beat_rates_after": rates[1],
        "passed": bool(kept) and passes_final_check(*rates),
    }


def show(result):
    print(f"\n{result['label']} ({result['players']} players' games), pulls {result['pulls_used']}")
    for idea, r in result["ideas"].items():
        print(f"  {idea}: {'KEPT' if r['kept'] else 'dropped'}")
        for part in ["volume", "final"]:
            p = r[part]
            print(f"    {part:<7}{p['before']:.4f} to {p['after']:.4f}, gain {p['gain']:+.4f} "
                  f"({p['low']:+.4f} to {p['high']:+.4f}), won {p['seasons_won']} of 5")  # fmt: skip
        print("    beat rates", " ".join(f"{rate:.1%}" for rate in r["beat_rates"]))
    print("  beat rates now", " ".join(f"{rate:.1%}" for rate in result["beat_rates_before"]))
    print(f"  {'PASSED' if result['passed'] else 'FAILED'}")


def load_inputs():
    """Return everything `build_table` needs, for games through 2022."""
    data = load_everything()
    seasons = range(FIRST_HISTORY_SEASON, LAST_SEASON + 1)
    chances, starters = load_chances(seasons), load_starting_qbs(seasons)
    return data, describe_records(data["games"], data["player_games"], chances, starters), chances


def main():
    data, records, chances = load_inputs()
    with ProcessPoolExecutor(max_workers=len(SHARE_WEIGHTS)) as pool:
        built = pool.map(partial(build_table, data, records, chances), SHARE_WEIGHTS)
        tables = dict(zip(SHARE_WEIGHTS, built))
    chosen = json.loads(RESULTS.read_text())
    with ProcessPoolExecutor(max_workers=len(MARKETS)) as pool:
        results = list(pool.map(partial(check_market, tables, chosen), MARKETS))
    for market, result in zip(MARKETS, results):
        if not np.isclose(result["average_miss"], chosen[market.name]["main_group"]["final"]["model"]):
            raise ValueError(f"{market.label}: the starting point isn't stage 10's.")
        show(result)
    SAVED.write_text(json.dumps(dict(zip([m.name for m in MARKETS], results)), indent=1) + "\n")


if __name__ == "__main__":
    main()
