"""Stage 23: test a Role Score for running backs, on 2018-2022.

The rules were committed first, in outputs/stage23_definitions.md. The score learns from 2013-2017
only. Leaks are checked before anything is scored. Nothing after 2022 is loaded, and nothing live
changes.

Run from the project folder: python -m scripts.compare_back_role
"""

import json
from concurrent.futures import ProcessPoolExecutor

import numpy as np
import pandas as pd

from scripts.compare_prop_experience import OTHER_DRAWS, load_rookie_seasons
from scripts.compare_prop_role import load_roles
from scripts.compare_props import LAST_SEASON, OUTPUTS, RESULTS, TEST_YEARS, load_everything
from scripts.compare_stage20 import RUSHING, build_backs, describe, judge, predict_backs
from src.prop_back_role import (
    LEAST_CARRIES,
    add_carry_share,
    back_score,
    describe_backs,
    fit_score,
    list_backs,
)
from src.prop_models import Settings, main_group
from src.prop_role import FIRST_LEARNED, LAST_LEARNED
from src.prop_volume import find_young
from src.props import add_results

SAVED = OUTPUTS / "stage23_results.json"
CHECKED_WEEK = (2021, 9)
EXTRA = [("share", "back_role")]


def learning_rows(data, roles, rookies):
    """Backs' games in 2013-2017, with the inputs and the carries they then had."""
    rows = roles.merge(data["games"][["game_id", "season"]], on="game_id")
    rows = rows[rows["season"].between(FIRST_LEARNED, LAST_LEARNED) & (rows["position"] == "RB")]
    found = describe_backs(data["games"], roles, list_backs(rows))
    rows = rows[["game_id", "season", "team", "player_id", "position", "carries"]]
    rows = rows.rename(columns={"carries": "actual_carries"}).join(found, on=["game_id", "player_id"])
    rows["team_usual"] = [data["ratings"][key]["team_carries"] for key in zip(rows["game_id"], rows["team"])]
    rows = rows.assign(young=find_young(rows, rookies))
    return rows[rows["enough_games"] & (rows["usual_carries"] >= LEAST_CARRIES)]


def add_score(table, found, rookies, scores):
    """Add the score to every back's row. 2017 uses the one that didn't learn from it."""
    rows = table[table["position"] == "RB"].join(found, on=["game_id", "player_id"])
    rows = rows.assign(team_usual=rows["team_carries"], young=find_young(rows, rookies))
    early, late = (back_score(rows, score) for score in scores)
    return rows.assign(back_role=late.where(rows["season"] > LAST_LEARNED, early))


def check_for_leaks(data, roles, found, wanted):
    """Scramble a week's results and everything later. Its inputs must not change."""
    season, week = CHECKED_WEEK
    games, random = data["games"], np.random.default_rng(0)
    now = (games["season"] == season) & (games["week"] == week)
    late = games["kickoff"] >= games[now]["kickoff"].min()
    changed, rows = roles.copy(), roles["game_id"].isin(games[late]["game_id"])
    numbers = ["carries", "rushing_yards", "offense_snaps", "offense_pct", "part_carries"]
    changed[numbers] = changed[numbers].astype(float)
    changed.loc[rows, numbers] = random.uniform(0, 1, (rows.sum(), len(numbers)))
    changed.loc[rows, "injured"] = random.random(rows.sum()) < 0.5
    changed = changed[~rows | (random.random(len(changed)) < 0.3)]
    after = describe_backs(games, changed, wanted).loc[found.index]
    ids = found.index.get_level_values("game_id")
    checked = ids.isin(games[~late]["game_id"]) | ids.isin(games[now]["game_id"])
    pd.testing.assert_frame_equal(found[checked], after[checked])
    if found[~checked].equals(after[~checked]):
        raise ValueError("Scrambling changed nothing, so the check proves nothing.")
    print(f"No leaks: {checked.sum()} rows through week {week} of {season} didn't change.")


def build_everything():
    """Return (the tables with the score, the learning rows, the scores)."""
    data = load_everything()
    if data["games"]["season"].max() > LAST_SEASON:
        raise ValueError("A season is too late.")
    chosen, rookies = json.loads(RESULTS.read_text())["rushing_yards"], load_rookie_seasons()
    weights = {s["share_weight"] for s in chosen["settings_used"].values()}
    weights = sorted(weights | {chosen["final_settings"]["share_weight"]})
    with ProcessPoolExecutor(max_workers=3) as pool:
        jobs = {w: pool.submit(build_backs, data, w) for w in weights}
        roles = add_carry_share(load_roles(data)[0])
        tables = {w: add_results(job.result(), data["player_games"]) for w, job in jobs.items()}
    wanted = list_backs(tables[weights[0]])
    found = describe_backs(data["games"], roles, wanted)
    check_for_leaks(data, roles, found, wanted)
    learning = learning_rows(data, roles, rookies)
    scores = fit_score(learning[learning["season"] < LAST_LEARNED]), fit_score(learning)
    return {w: add_score(t, found, rookies, scores) for w, t in tables.items()}, learning, scores


def run_test(tables):
    chosen = json.loads(RESULTS.read_text())["rushing_yards"]
    settings = {s: Settings(**chosen["settings_used"][str(s)]) for s in TEST_YEARS}
    before = pd.concat(predict_backs(tables, settings[s], (), s)[0] for s in TEST_YEARS)
    after, models = zip(*(predict_backs(tables, settings[s], EXTRA, s) for s in TEST_YEARS))
    after = pd.concat(after)
    actual, ours, new = before["actual_rushing_yards"], before["projection"], after["projection"]
    is_main, lead_out = main_group(before, RUSHING), before["lead_out"] > 0
    if not np.isclose((ours - actual).abs()[is_main].mean(), chosen["main_group"]["final"]["model"]):
        raise ValueError("The starting point isn't the version in use.")
    groups = {"main_group": is_main, "everyone": is_main | True, "lead_out": lead_out,
              "next_back": lead_out & (before["lead_out_next"] > 0),
              "lead_plays_main": ~lead_out & is_main}  # fmt: skip
    report = {}
    for name, g in groups.items():
        report[name] = judge(ours[g], new[g], actual[g], before[g]) | {
            "now": describe(ours[g], actual[g], before[g]),
            "new": describe(new[g], actual[g], before[g]),
            "carries": {"now": float(before["volume"][g].mean()), "new": float(after["volume"][g].mean()),
                        "actual": float(before["actual_carries"][g].mean())},
            "carries_miss": {k: float((t["volume"] - before["actual_carries"]).abs()[g].mean())
                             for k, t in [("now", before), ("new", after)]},
        }  # fmt: skip
    report["trust"] = {
        str(s): m["share"]["inputs"]["back_role"]["weight"] / m["share"]["inputs"]["back_role"]["spread"]
        for s, m in zip(TEST_YEARS, models)
    }
    main = report["main_group"]
    report["rule"] = rule = {
        "lower_miss": main["gain"] > 0,
        "four_of_five_seasons": main["seasons_won"] >= 4,
        "range_above_zero": main["low"] > 0,
        "other_draws_above_zero": main["other_draws_above_zero"] == len(OTHER_DRAWS),
        "everyone_no_worse": report["everyone"]["gain"] >= 0,
        "lead_out_no_worse": report["lead_out"]["gain"] >= 0,
    }
    return report | {"passed": all(rule.values())}


def main():
    tables, learning, _ = build_everything()
    print(f"The score learned from {len(learning)} games.")
    report = run_test(tables)
    SAVED.write_text(json.dumps(report, indent=1) + "\n")
    for name, r in report.items():
        if not isinstance(r, dict) or "gain" not in r:
            print(name, r)
            continue
        print(f"\n{name}: {r['players']} players, {r['games']} games, {r['before']:.3f} to {r['after']:.3f}, gain "
              f"{r['gain']:+.3f} ({r['low']:+.3f} to {r['high']:+.3f}), won {r['seasons_won']} of 5, draws "
              f"{r['other_draws_above_zero']} of {len(OTHER_DRAWS)}")  # fmt: skip
        print("  by season", {s: round(g, 3) for s, g in r["gain_by_season"].items()})
        for key in ["now", "new"]:
            d = r[key]
            print(f"  {key}: beat us {d['beat_us']:.1%} ({d['low']:.1%} to {d['high']:.1%}), ours {d['ours']:.2f}, "
                  f"real {d['actual']:.2f}")  # fmt: skip
        print("  carries", r["carries"], "miss", r["carries_miss"])


if __name__ == "__main__":
    main()
