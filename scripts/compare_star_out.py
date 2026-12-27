"""Stage 24: test a separate bump when a star teammate is out, on 2018-2022.

The rules were committed first, in outputs/stage24_definitions.md. Leaks are checked before
anything is scored. Nothing after 2022 is loaded, and nothing live changes.

Run from the project folder: python -m scripts.compare_star_out
"""

import json
from concurrent.futures import ProcessPoolExecutor

import numpy as np
import pandas as pd

from scripts import compare_back_role, compare_prop_role
from scripts.compare_prop_experience import OTHER_DRAWS, STAGE14, STATS, keep_players, prepare
from scripts.compare_props import LAST_SEASON, OUTPUTS, RESULTS, TEST_YEARS, load_everything
from scripts.compare_stage20 import RUSHING, describe, judge, predict_backs
from src.prop_models import Settings, fit_market, main_group, project
from src.prop_volume import EXPERIENCE_INPUTS, idea_inputs
from src.props import STATS as COUNTS
from src.props import build_rows

SAVED = OUTPUTS / "stage24_results.json"
CHECKED_WEEK = (2021, 9)
STAR_INPUTS = ["star_carries", "star_targets"]


def check_for_leaks():
    """Scramble a week's results and everything later. The star inputs must not change."""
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
    key = ["game_id", "player_id"]
    before, after = (
        build_rows(**(data | {"player_games": table}), share_weight=0.3).set_index(key)[STAR_INPUTS]
        for table in (data["player_games"], changed)
    )
    known = set(games["game_id"]) - late | set(games[now]["game_id"])
    old, new = (t[t.index.get_level_values("game_id").isin(known)].sort_index() for t in (before, after))
    pd.testing.assert_frame_equal(old, new.loc[old.index])
    if len(old) != len(new) or not (old > 0).any().all():
        raise ValueError("The check proves nothing.")
    if before.sum().equals(after.sum()):
        raise ValueError("Scrambling changed nothing, so the check proves nothing.")
    return f"No leaks: {len(old)} rows through week {week} of {season} didn't change."


def test_backs():
    tables = compare_back_role.build_everything()[0]
    chosen = json.loads(RESULTS.read_text())["rushing_yards"]["settings_used"]
    now = compare_back_role.EXTRA

    def predict(extra):
        parts = [predict_backs(tables, Settings(**chosen[str(s)]), extra, s) for s in TEST_YEARS]
        return pd.concat(p for p, _ in parts), dict(zip(TEST_YEARS, (m for _, m in parts)))

    start = json.loads(compare_back_role.SAVED.read_text())["main_group"]["after"]
    return {RUSHING.name: report(RUSHING, *predict(now), *predict([*now, ("share", "star_carries")]), start)}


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
                rows = prepare(rows, market, settings.pull, rows["season"] < s)
                models[s] = fit_market(rows[rows["season"] < s], market, settings, extra=extra,
                                       volume_penalty=earlier["pulls_used"][str(s)])  # fmt: skip
                test = rows[rows["season"] == s]
                parts.append(test.join(project(test, market, models[s])))
            return pd.concat(parts), models

        start = starts[market.name]["A"]["final"]["after"]
        found[market.name] = report(market, *predict(now), *predict([*now, ("share", "star_targets")]), start)
    return found


def report(market, before, old_models, after, models, start):
    actual, ours, new = before[f"actual_{market.name}"], before["projection"], after["projection"]
    work, star = before[f"actual_{market.volume}"], before[f"star_{market.volume}"]
    if not np.isclose((ours - actual).abs()[main_group(before, market)].mean(), start):
        raise ValueError(f"{market.label}: the starting point isn't the version in use.")
    biggest = star.groupby([before["game_id"], before["team"]]).transform("max")
    groups = {"star_out": star > 0, "biggest_part": (star > 0) & (star == biggest),
              "everyone": star >= 0, "main_group": main_group(before, market)}  # fmt: skip
    result = {}
    for name, g in groups.items():
        result[name] = judge(ours[g], new[g], actual[g], before[g]) | {
            "now": describe(ours[g], actual[g], before[g]),
            "new": describe(new[g], actual[g], before[g]),
            "work": {"now": float(before["volume"][g].mean()), "new": float(after["volume"][g].mean()),
                     "actual": float(work[g].mean())},
        }  # fmt: skip

    def passed_on(model, name):
        value = model["share"]["inputs"][name]
        return value["weight"] / value["spread"]

    extra, one = f"extra_{market.volume}", f"star_{market.volume}"
    result["passed_on"] = {
        str(s): {"now": passed_on(old_models[s], extra), "others": passed_on(m, extra),
                 "star": passed_on(m, extra) + passed_on(m, one)}
        for s, m in models.items()
    }  # fmt: skip
    out = result["star_out"]
    result["rule"] = {
        "lower_miss": out["gain"] > 0,
        "four_of_five_seasons": out["seasons_won"] >= 4,
        "range_above_zero": out["low"] > 0,
        "other_draws_above_zero": out["other_draws_above_zero"] == len(OTHER_DRAWS),
        "everyone_no_worse": result["everyone"]["gain"] >= 0,
        "work_goes_up": out["work"]["new"] > out["work"]["now"],
    }
    return result | {"passed": all(result["rule"].values())}


def show(name, result):
    print(f"\n##### {name}: {'PASSED' if result['passed'] else 'FAILED'}  {result['rule']}")
    for group in ["star_out", "biggest_part", "everyone", "main_group"]:
        r = result[group]
        print(f"{group}: {r['players']} players, {r['games']} games, {r['before']:.4f} to {r['after']:.4f}, gain "
              f"{r['gain']:+.4f} ({r['low']:+.4f} to {r['high']:+.4f}), won {r['seasons_won']} of 5, draws "
              f"{r['other_draws_above_zero']} of {len(OTHER_DRAWS)}; "
              f"{ {s: round(g, 3) for s, g in r['gain_by_season'].items()} }")  # fmt: skip
        for key in ["now", "new"]:
            d = r[key]
            print(f"   {key}: beat us {d['beat_us']:.1%} ({d['low']:.1%} to {d['high']:.1%}), ours {d['ours']:.2f}, "
                  f"real {d['actual']:.2f}")  # fmt: skip
        print("   work", {k: round(v, 2) for k, v in r["work"].items()})
    print("passed on", {s: {k: round(v, 3) for k, v in p.items()} for s, p in result["passed_on"].items()})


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
