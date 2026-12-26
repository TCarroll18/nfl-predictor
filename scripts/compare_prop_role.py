"""Stage 17: test the Role Score, then the late-season factor, on 2018-2022.

The rules were committed first, in outputs/stage17_definitions.md. The scores learn from 2013-2017
only. Leaks are checked before anything is scored. Nothing after 2022 is loaded, and nothing live
changes.

Run from the project folder: python -m scripts.compare_prop_role
"""

import json
from concurrent.futures import ProcessPoolExecutor
from functools import partial

import nflreadpy as nfl
import numpy as np
import pandas as pd

from scripts.compare_prop_experience import (
    OTHER_DRAWS,
    STAGE14,
    STATS,
    build_young_table,
    describe_group,
    keep_players,
    load_rookie_seasons,
    prepare,
)
from scripts.compare_prop_experience import SAVED as STAGE16
from scripts.compare_prop_volume import compare, load_inputs, misses
from scripts.compare_props import LAST_SEASON, OUTPUTS, RESULTS, SEASONS_NEEDED, TEST_YEARS
from src.players import combine_statuses
from src.prop_models import Settings, bootstrap_games, fit_market, main_group, project
from src.prop_role import (
    FIRST_LEARNED,
    INPUTS,
    LAST_LEARNED,
    LATE,
    OLD_CODES,
    add_player_facts,
    combine_roles,
    describe_roles,
    fit_score,
    list_wanted,
    load_injured,
    load_rosters,
    role_score,
)
from src.prop_volume import EXPERIENCE_INPUTS, beat_rates, find_young, idea_inputs
from src.props import FIRST_HISTORY_SEASON, STATS as COUNTS

SAVED = OUTPUTS / "stage17_results.json"
PARTS = {"A": INPUTS, "B": [*INPUTS, LATE]}
CHECKED_WEEK = (2021, 15)  # late enough for both parts


def load_roles(data):
    """Return (each player's games with snaps, air yards and injuries, who can play each week)."""
    everything = range(FIRST_HISTORY_SEASON, LAST_SEASON + 1)
    seasons = range(FIRST_LEARNED, LAST_SEASON + 1)
    rosters = load_rosters(seasons)
    injuries = nfl.load_injuries(list(seasons)).to_pandas()
    injuries["team"] = injuries["team"].replace(OLD_CODES)
    roles = combine_roles(
        data["player_games"],
        nfl.load_player_stats(list(everything)).to_pandas(),
        nfl.load_snap_counts(list(seasons)).to_pandas(),
        nfl.load_players().to_pandas(),
        load_injured(seasons, rosters),
    )
    return roles, combine_statuses(rosters, injuries, data["games"])


def learning_rows(data, roles, statuses, rookies):
    """The main group's games in 2013-2017, with the inputs and the targets they then had."""
    rows = roles.merge(data["games"][["game_id", "season"]], on="game_id")
    rows = rows[rows["season"].between(FIRST_LEARNED, LAST_LEARNED)]
    rows = rows[rows["position"].isin(["WR", "TE"])]
    found = describe_roles(data["games"], roles, statuses, list_wanted(rows))
    rows = rows[["game_id", "season", "team", "player_id", "position", "targets"]]
    rows = rows.rename(columns={"targets": "actual_targets"}).join(found, on=["game_id", "player_id"])
    rows["team_targets"] = [
        data["ratings"][key]["team_targets"] for key in zip(rows["game_id"], rows["team"])
    ]
    rows = add_player_facts(rows.assign(young=find_young(rows, rookies)))
    return rows[rows["enough_games"] & (rows["usual_targets"] >= STATS[0].least_volume)]


def fit_scores(learning):
    """Return {part: (the score for 2017's rows, the score for later ones)}."""
    early = learning[learning["season"] < LAST_LEARNED]
    return {part: (fit_score(early, names), fit_score(learning, names)) for part, names in PARTS.items()}


def add_scores(table, found, scores):
    """Add each part's score to the WR and TE rows from 2017 on."""
    rows = table[table["position"].isin(["WR", "TE"])]
    rows = add_player_facts(rows.join(found, on=["game_id", "player_id"]))
    first = rows["season"] <= LAST_LEARNED
    return rows.assign(
        **{
            f"role_{part}": role_score(rows, late).where(~first, role_score(rows, early))
            for part, (early, late) in scores.items()
        }
    )


def check_for_leaks(data, roles, statuses, found, wanted):
    """Scramble a week's results and everything later. Its inputs must not change."""
    season, week = CHECKED_WEEK
    games = data["games"].astype({"home_score": float, "away_score": float})
    start = games[(games["season"] == season) & (games["week"] == week)]["kickoff"].min()
    late = games["kickoff"] >= start
    this_week = games[late & (games["season"] == season) & (games["week"] == week)]["game_id"]
    random = np.random.default_rng(0)
    games.loc[late, ["home_score", "away_score"]] = random.integers(0, 60, (late.sum(), 2))
    changed = roles.copy()
    rows = changed["game_id"].isin(games[late]["game_id"])
    numbers = [*COUNTS, "offense_snaps", "offense_pct", "part_targets", "part_air"]
    changed[numbers] = changed[numbers].astype(float)
    changed.loc[rows, numbers] = random.uniform(0, 1, (rows.sum(), len(numbers)))
    changed.loc[rows, "injured"] = random.random(rows.sum()) < 0.5
    # Who then played must not matter either, so most of them are taken out.
    changed = changed[~rows | (random.random(len(changed)) < 0.3)]
    after = describe_roles(games, changed, statuses, wanted)
    ids = found.index.get_level_values("game_id")
    checked = ids.isin(data["games"][~late]["game_id"]) | ids.isin(this_week)
    pd.testing.assert_frame_equal(found[checked], after.loc[found.index][checked])
    if found[~checked].equals(after.loc[found.index][~checked]):
        raise ValueError("Scrambling changed nothing, so the check proves nothing.")
    if not found[ids.isin(this_week)][LATE].any():
        raise ValueError("The checked week has no one in Part B.")
    print(f"No leaks: {checked.sum()} rows through week {week} of {season} didn't change.")


def predict_season(tables, market, settings, extra, season, penalty):
    rows = tables[settings.share_weight]
    rows = keep_players(rows[rows["season"] <= season], market)
    rows = prepare(rows, market, settings.pull, rows["season"] < season)
    model = fit_market(
        rows[rows["season"] < season], market, settings, extra=extra, volume_penalty=penalty
    )
    test = rows[(rows["season"] == season) & main_group(rows, market)]
    return test.join(project(test, market, model))


def judge(before, after, market):
    report = compare(before, after, market, use_final=True)
    final, gain = report["final"], misses(before, market)[1] - misses(after, market)[1]
    draws = [bootstrap_games(gain, before["game_id"], seed=seed)[0] for seed in OTHER_DRAWS]
    above = sum(low > 0 for low in draws)
    passed = final["gain"] > 0 and final["seasons_won"] >= SEASONS_NEEDED and final["low"] > 0
    groups = {"years_1_2": before["young"] == 1, "veterans": before["young"] == 0,
              "left_injured": before["left_injured"].astype(bool), "out_of_race": before[LATE] == 1}  # fmt: skip
    return {
        "passed": bool(passed and above == len(OTHER_DRAWS)),
        "volume": report["volume"],
        "final": final,
        "other_draws_above_zero": above,
        "beat_rates_before": beat_rates(before, before["projection"], market),
        "beat_rates_after": beat_rates(after, after["projection"], market),
    } | {name: describe_group(before, after, market, chosen) for name, chosen in groups.items()}


def check_stat(tables, chosen, stage14, market):
    settings, earlier = chosen[market.name]["settings_used"], stage14[market.name]
    extra = [pair for idea in earlier["kept"] for pair in idea_inputs(idea, market)]
    if market.name == "receiving_yards":  # props-v3. Catches use props-v2
        extra += EXPERIENCE_INPUTS

    def predict(more):
        return pd.concat(
            predict_season(tables, market, Settings(**settings[str(s)]), extra + more, s,
                           earlier["pulls_used"][str(s)])
            for s in TEST_YEARS
        )  # fmt: skip

    now = predict([])
    result = {"label": market.label, "A": judge(now, with_a := predict([("share", "role_A")]), market)}
    if result["A"]["passed"]:
        result["B"] = judge(with_a, predict([("share", "role_B")]), market)
    return result


def show(result):
    for part in ["A", "B"]:
        if part not in result:
            print(f"{result['label']}, Part {part}: not tested, because Part A failed")
            continue
        r, f = result[part], result[part]["final"]
        print(f"{result['label']}, Part {part}: {'PASSED' if r['passed'] else 'FAILED'}")
        print(f"  {f['before']:.4f} to {f['after']:.4f}, gain {f['gain']:.4f} ({f['low']:+.4f} to "
              f"{f['high']:+.4f}), won {f['seasons_won']} of 5, other draws above zero "
              f"{r['other_draws_above_zero']} of {len(OTHER_DRAWS)}")  # fmt: skip


def build_everything():
    """Return (the tables with both scores, the learning rows, the scores), after the leak check."""
    data, records, chances = load_inputs()
    rookies = load_rookie_seasons()
    roles, statuses = load_roles(data)
    chosen = json.loads(RESULTS.read_text())
    weights = {s["share_weight"] for m in STATS for s in chosen[m.name]["settings_used"].values()}
    weights = sorted(weights | {chosen[m.name]["final_settings"]["share_weight"] for m in STATS})
    with ProcessPoolExecutor(max_workers=3) as pool:
        build = partial(build_young_table, data, records, chances, rookies)
        tables = dict(zip(weights, pool.map(build, weights)))
    wanted = list_wanted(tables[weights[0]])
    found = describe_roles(data["games"], roles, statuses, wanted)
    check_for_leaks(data, roles, statuses, found, wanted)
    learning = learning_rows(data, roles, statuses, rookies)
    scores = fit_scores(learning)
    return {w: add_scores(t, found, scores) for w, t in tables.items()}, learning, scores


def main():
    tables, learning, _ = build_everything()
    print(f"The scores learned from {len(learning)} games, {int(learning[LATE].sum())} in Part B.")
    chosen, stage14 = json.loads(RESULTS.read_text()), json.loads(STAGE14.read_text())
    with ProcessPoolExecutor(max_workers=len(STATS)) as pool:
        results = list(pool.map(partial(check_stat, tables, chosen, stage14), STATS))
    earlier = json.loads(STAGE16.read_text())
    starts = [earlier["receiving_yards"]["final"]["after"], earlier["receptions"]["final"]["before"]]
    for result, start in zip(results, starts):
        if not np.isclose(result["A"]["final"]["before"], start):
            raise ValueError(f"{result['label']}: the starting point isn't the version in use.")
        show(result)
    SAVED.write_text(json.dumps(dict(zip([m.name for m in STATS], results)), indent=1) + "\n")


if __name__ == "__main__":
    main()
