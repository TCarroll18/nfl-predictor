"""Test the star ratings' ranges on 2019-2022, by outputs/star_rules.md.

Every season is tested with ranges learned from earlier seasons only. Nothing after 2022 is
loaded, no sportsbook line is used, and nothing live changes. The projections are rebuilt first,
and must match the published average miss of the version each stat uses.

Run from the project folder: python -m scripts.compare_stars
"""

import json
from concurrent.futures import ProcessPoolExecutor

import nflreadpy as nfl
import numpy as np
import pandas as pd

from scripts import compare_back_role, compare_new_props, compare_prop_role
from scripts.compare_props import (
    LAST_SEASON,
    OUTPUTS,
    RESULTS,
    TEST_YEARS,
    load_everything,
    predict_season,
)
from scripts.compare_stage20 import RUSHING, predict_backs
from scripts.make_corner_boost import project_seasons
from src.prop_models import Settings, bootstrap_games, main_group
from src.prop_new import STATS as NEW_STATS
from src.props import FIRST_HISTORY_SEASON, add_results, build_rows
from src.star_ranges import (
    ALL_STATS,
    A,
    B,
    MAIN_STATS,
    STAT,
    add_past,
    can_rate,
    chance_over,
    describe_past,
    find_inputs,
    fit_leaning,
    fit_shared,
    place,
)

SAVED, RANGES = OUTPUTS / "star_results.json", OUTPUTS / "star_ranges.json"
RANGE_YEARS = [year for year in TEST_YEARS if year > TEST_YEARS[0]]
SEASONS_NEEDED = len(RANGE_YEARS) - 1
SPREADS = {"passing_yards": [0.85, 0.925, 1.0, 1.075, 1.15]}
USUAL_SPREAD = [0.7, 0.85, 1.0, 1.15, 1.3]
GROUPS = {"50-55%": (0.5, 0.55), "55-60%": (0.55, 0.6), "60-65%": (0.6, 0.65), "65-70%": (0.65, 0.7), "70%+": (0.7, 1.01)}
MOST_OFF, ENOUGH = 0.04, 200


# --- The projections, rebuilt season by season ------------------------------------------------


def check_same(rows, market, published):
    miss = (rows["projection"] - rows[f"actual_{market.name}"]).abs()[main_group(rows, market)].mean()
    if not np.isclose(miss, published):
        raise ValueError(f"{market.label}: these aren't the projections in use.")
    return rows


def rebuild_backs():
    tables = compare_back_role.build_everything()[0]
    chosen = json.loads(RESULTS.read_text())["rushing_yards"]["settings_used"]
    rows = pd.concat(predict_backs(tables, Settings(**chosen[str(s)]), compare_back_role.EXTRA, s)[0] for s in TEST_YEARS)
    published = json.loads(compare_back_role.SAVED.read_text())["main_group"]["after"]
    return {"rushing_yards": check_same(rows, RUSHING, published)}


def rebuild_receivers():
    tables = compare_prop_role.build_everything()[0]
    published = json.loads(compare_prop_role.SAVED.read_text())
    return {
        name: check_same(project_seasons(MAIN_STATS[name], tables), MAIN_STATS[name], published[name]["A"]["final"]["after"])
        for name in ["receiving_yards", "receptions"]
    }


def rebuild_passers():
    data, market = load_everything(), MAIN_STATS["passing_yards"]
    saved = json.loads(RESULTS.read_text())[market.name]
    chosen = {s: Settings(**saved["settings_used"][str(s)]) for s in TEST_YEARS}
    tables = {w: add_results(build_rows(**data, share_weight=w), data["player_games"])
              for w in {settings.share_weight for settings in chosen.values()}}  # fmt: skip
    rows = pd.concat([predict_season(tables, market, chosen[s], s) for s in TEST_YEARS])
    return {market.name: check_same(rows, market, saved["main_group"]["final"]["model"])}


def rebuild_new():
    data, snaps, runs, qbs = compare_new_props.load_new()
    saved = json.loads(compare_new_props.RESULTS.read_text())
    weights = {s["share_weight"] for stat in NEW_STATS for s in saved[stat.name]["settings_used"].values()}
    tables = {w: compare_new_props.build_with_results(data, snaps, runs, qbs, w) for w in weights}
    found = {}
    for stat in NEW_STATS:
        used = saved[stat.name]["settings_used"]
        rows = pd.concat(compare_new_props.predict_season(tables, stat, Settings(**used[str(s)]), s) for s in TEST_YEARS)
        found[stat.name] = check_same(rows, stat.market, saved[stat.name]["misses"]["model"])
    return found


def rebuild_all():
    """Return {stat: every player who can get stars, 2018-2022, with his result and inputs}."""
    with ProcessPoolExecutor(max_workers=4) as pool:
        jobs = [pool.submit(job) for job in (rebuild_backs, rebuild_receivers, rebuild_passers, rebuild_new)]
        data = load_everything()
        stats = nfl.load_player_stats(list(range(FIRST_HISTORY_SEASON, LAST_SEASON + 1))).to_pandas()
        found = {name: rows for job in jobs for name, rows in job.result().items()}
    games = data["games"]
    if games["season"].max() > LAST_SEASON:
        raise ValueError("A season is too late.")
    past = describe_past(data["player_games"], stats, dict(zip(games["game_id"], games["kickoff"])))
    result = {}
    for stat in ALL_STATS:
        rows = found[stat.name]
        rows = add_past(rows[can_rate(rows, stat)].reset_index(drop=True), past)
        result[stat.name] = rows.assign(actual=rows[f"actual_{stat.market.name}"])
    return result


# --- The test ------------------------------------------------------------------------------


def make_lines(rows, stat):
    """The stand-in lines: a spread around our projection, and his last-8 average."""
    lines = {f"{share:g}": rows["projection"] * share for share in SPREADS.get(stat.name, USUAL_SPREAD)}
    lines["last8"] = rows[f"last8_{stat.market.name}"]
    table = pd.DataFrame({name: np.floor(values.clip(lower=0)) + 0.5 for name, values in lines.items()})
    long = table.reset_index(names="row").melt("row", var_name="kind", value_name="line")
    # Listed once if two are the same. "last8" is kept, so it can be shown on its own.
    long = long.assign(first=long["kind"] != "last8").sort_values(["row", "first"], kind="stable")
    return long.drop_duplicates(["row", "line"]).drop(columns="first")


def test_season(rows, stat, season):
    """Return every player and line of one season, with both versions' chances."""
    before, now = rows[rows["season"] < season], rows[rows["season"] == season].reset_index(drop=True)
    models = {
        A: fit_shared(before["projection"], before["actual"]),
        B: fit_leaning(before["projection"], before["actual"], find_inputs(before, stat)),
    }
    cases = make_lines(now, stat)
    about = now.loc[cases["row"], ["game_id", "season", "player_id", "actual"]].reset_index(drop=True)
    cases = pd.concat([cases.reset_index(drop=True), about], axis=1)
    for version, model in models.items():
        center, width = place(model, now["projection"], find_inputs(now, stat))
        cases[version] = chance_over(model, center[cases["row"]], width[cases["row"]], cases["line"])
    return cases.assign(over=cases["actual"] > cases["line"])


def log_loss(chance, over):
    return -np.log(np.where(over, chance, 1 - chance))


def check_groups(cases, version):
    """How often our side happened, for each group of chances."""
    side_over = cases[version] >= 0.5
    chance = np.where(side_over, cases[version], 1 - cases[version])
    right = np.where(side_over, cases["over"], ~cases["over"])
    found = {}
    for name, (low, high) in GROUPS.items():
        g = (chance >= low) & (chance < high)
        if g.any():
            gap = right[g].mean() - chance[g].mean()
            found[name] = {"cases": int(g.sum()), "players": len(cases[g].drop_duplicates(["game_id", "player_id"])),
                           "expected": float(chance[g].mean()), "happened": float(right[g].mean()),
                           "gap": float(gap), "too_far": bool(g.sum() >= ENOUGH and abs(gap) > MOST_OFF)}  # fmt: skip
    return found


def test_stat(rows, stat):
    cases = pd.concat([test_season(rows, stat, season) for season in RANGE_YEARS], ignore_index=True)
    loss = pd.DataFrame({v: log_loss(cases[v], cases["over"]) for v in [A, B]})
    key = [cases["season"], cases["game_id"], cases["player_id"]]
    players = loss.groupby(key).mean().reset_index()
    gain = players[A] - players[B]
    by_season = gain.groupby(players["season"]).mean()
    low, high = bootstrap_games(gain, players["game_id"])
    use_b = bool(gain.mean() > 0 and (by_season > 0).sum() >= SEASONS_NEEDED)
    used = B if use_b else A
    return cases, {
        "used": used, "players": len(players), "log_loss": {v: float(players[v].mean()) for v in [A, B]},
        "gain": float(gain.mean()), "low": low, "high": high, "seasons_won": int((by_season > 0).sum()),
        "gain_by_season": {str(s): float(g) for s, g in by_season.items()},
        "held_up": {v: check_groups(cases, v) for v in [A, B]},
        "held_up_last8": check_groups(cases[cases["kind"] == "last8"], used),
        "average_move": float((cases[B] - cases[A]).abs().mean()),
    }  # fmt: skip


def freeze(rows, stat, version):
    """Learn the range in use from all of 2018-2022."""
    if version == A:
        return fit_shared(rows["projection"], rows["actual"])
    return fit_leaning(rows["projection"], rows["actual"], find_inputs(rows, stat))


def show(name, report):
    r = report
    print(f"\n##### {name}: use {r['used']}. {r['players']} players' games. Log loss A {r['log_loss'][A]:.5f}, B "
          f"{r['log_loss'][B]:.5f}, gain {r['gain']:+.5f} ({r['low']:+.5f} to {r['high']:+.5f}), won {r['seasons_won']} of "
          f"{len(RANGE_YEARS)}, { {s: round(g, 5) for s, g in r['gain_by_season'].items()} }")  # fmt: skip
    for title, groups in [(f"version {r['used']}, all lines", r["held_up"][r["used"]]), ("last-8 lines only", r["held_up_last8"])]:
        print(f"  {title}: " + " | ".join(
            f"{g}: {v['expected']:.1%} said, {v['happened']:.1%} happened ({v['cases']}{', TOO FAR' if v['too_far'] else ''})"
            for g, v in groups.items()))  # fmt: skip


def main():
    tables = rebuild_all()
    reports, models = {}, {}
    for stat in ALL_STATS:
        _, reports[stat.name] = test_stat(tables[stat.name], stat)
        models[stat.name] = freeze(tables[stat.name], stat, reports[stat.name]["used"])
    SAVED.write_text(json.dumps(reports, indent=1) + "\n")
    for name, report in reports.items():
        show(name, report)
    stop = [f"{name} {g}" for name, r in reports.items() for g, v in r["held_up"][r["used"]].items() if v["too_far"]]
    if stop:
        raise SystemExit(f"\nSTOP: more than 4 points off in {', '.join(stop)}. Nothing was locked.")
    RANGES.write_text(json.dumps({"version": "stars-v1", "learned_from": "2018-2022", "rules": "outputs/star_rules.md",
                                  "models": models}, indent=1) + "\n")  # fmt: skip


if __name__ == "__main__":
    main()
