"""Stage 20: test backup running backs (A) and easier matchups (B), on 2018-2022.

The rules were committed first, in outputs/stage20_definitions.md. Every season is predicted from
earlier ones. Nothing after 2022 is loaded, and nothing live changes.

Run from the project folder: python -m scripts.compare_stage20 A   (or B)
"""

import json
import sys
from concurrent.futures import ProcessPoolExecutor
from functools import partial

import numpy as np
import pandas as pd

from scripts.compare_new_props import RESULTS as STAGE19
from scripts.compare_new_props import build_with_results, load_new
from scripts.compare_prop_experience import OTHER_DRAWS, STAGE14, keep_players, prepare
from scripts.compare_prop_role import build_everything
from scripts.compare_props import (
    LAST_SEASON,
    OUTPUTS,
    RESULTS,
    SEASONS_NEEDED,
    TEST_YEARS,
    load_everything,
)
from src.prop_backups import INPUTS, add_missing_lead, find_missing_leads
from src.prop_models import (
    MARKETS,
    Settings,
    bootstrap_games,
    expanded_group,
    fit_market,
    main_group,
    project,
)
from src.prop_new import STATS as NEW_STATS
from src.prop_new import fit_stat, list_starts, project_stat
from src.prop_new_live import NEW_CUTOFFS, explain_stat, ordinary_for_new
from src.prop_reasons import CUTOFFS, MINUS, PLUS, explain, ordinary_values
from src.prop_volume import EXPERIENCE_INPUTS, idea_inputs
from src.props import add_results, build_rows, summarize_teams

SAVED = {part: OUTPUTS / f"stage20_{part}_results.json" for part in "AB"}
BY_NAME = {market.name: market for market in MARKETS}
RUSHING = BY_NAME["rushing_yards"]
FIRST = min(TEST_YEARS) - 1  # 2017, the first season with rows
CHECKED_WEEK = (2021, 9)


def judge(before, after, actual, rows):
    """The pass rule. `rows` gives each miss its game and season."""
    old, new = (before - actual).abs(), (after - actual).abs()
    gain = old - new
    low, high = bootstrap_games(gain, rows["game_id"])
    seasons = gain.groupby(rows["season"]).mean()
    won = int((seasons > 0).sum())
    draws = [bootstrap_games(gain, rows["game_id"], seed=seed)[0] for seed in OTHER_DRAWS]
    return {
        "other_draws_above_zero": sum(low > 0 for low in draws),  # shown, but not in the rule
        "players": len(rows), "games": int(rows["game_id"].nunique()),
        "before": float(old.mean()), "after": float(new.mean()), "gain": float(gain.mean()),
        "low": low, "high": high, "seasons_won": won,
        "gain_by_season": {str(s): float(g) for s, g in seasons.items()},
        "passed": bool(gain.mean() > 0 and won >= SEASONS_NEEDED and low > 0),
    }  # fmt: skip


def describe(projection, actual, rows):
    """How often players beat our number, with a range that draws whole games."""
    beat = (actual > projection).astype(float)
    low, high = bootstrap_games(beat, rows["game_id"])
    return {"players": len(rows), "beat_us": float(beat.mean()), "low": low, "high": high,
            "ours": float(projection.mean()), "actual": float(actual.mean())}  # fmt: skip


# --- A. Backup running backs -------------------------------------------------


def build_backs(data, weight):
    """Every back's row. Who is next is settled before looking at who played."""
    rows = build_rows(**data, share_weight=weight)
    missing = find_missing_leads(data["games"], data["player_games"], data["statuses"], weight)
    return add_missing_lead(rows, missing)


def check_for_leaks(data):
    """Scramble a week's results and everything later. The new inputs must not change."""
    season, week = CHECKED_WEEK
    games, random = data["games"], np.random.default_rng(0)
    now = (games["season"] == season) & (games["week"] == week)
    late = set(games[games["kickoff"] >= games[now]["kickoff"].min()]["game_id"])
    player_games = data["player_games"].copy()
    scrambled = player_games["game_id"].isin(late)
    player_games["carries"] = player_games["carries"].astype(float)
    player_games.loc[scrambled, "carries"] = random.uniform(0, 30, scrambled.sum())
    player_games = player_games[~scrambled | (random.random(len(player_games)) < 0.5)]
    before = find_missing_leads(games, data["player_games"], data["statuses"], 0.3)
    after = find_missing_leads(games, player_games, data["statuses"], 0.3)
    known = {g for g in games["game_id"] if g not in late} | set(games[now]["game_id"])
    if {k: v for k, v in before.items() if k[0] in known} != {k: v for k, v in after.items() if k[0] in known}:
        raise ValueError("A later result changed an earlier row.")
    if before == after:
        raise ValueError("Scrambling changed nothing, so the check proves nothing.")
    print(f"No leaks: {sum(k[0] in known for k in before)} missing lead backs didn't change.")


def predict_backs(tables, settings, extra, season):
    rows = tables[settings.share_weight]
    model = fit_market(rows[rows["season"] < season], RUSHING, settings, extra=extra)
    test = rows[(rows["season"] == season) & rows["position"].isin(RUSHING.positions)]
    test = test[main_group(test, RUSHING) | expanded_group(test, RUSHING)]
    return test.join(project(test, RUSHING, model)), model


def test_a():
    data = load_everything()
    if data["games"]["season"].max() > LAST_SEASON:
        raise ValueError("A season is too late.")
    check_for_leaks(data)
    chosen = json.loads(RESULTS.read_text())["rushing_yards"]
    settings = {s: Settings(**chosen["settings_used"][str(s)]) for s in TEST_YEARS}
    weights = sorted({s.share_weight for s in settings.values()})
    with ProcessPoolExecutor(max_workers=3) as pool:
        tables = dict(zip(weights, pool.map(partial(build_backs, data), weights)))
    tables = {w: add_results(t, data["player_games"]) for w, t in tables.items()}
    before = pd.concat(predict_backs(tables, settings[s], (), s)[0] for s in TEST_YEARS)
    after, models = zip(*(predict_backs(tables, settings[s], INPUTS, s) for s in TEST_YEARS))
    after = pd.concat(after)
    actual, ours, new = before["actual_rushing_yards"], before["projection"], after["projection"]
    is_main = main_group(before, RUSHING)
    miss = float((ours - actual).abs()[is_main].mean())
    if not np.isclose(miss, chosen["main_group"]["final"]["model"]):
        raise ValueError("The starting point isn't the version in use.")

    groups = {"lead_out": before["lead_out"] > 0}
    groups["next_back"] = groups["lead_out"] & (before["lead_out_next"] > 0)
    groups["other_backs"] = groups["lead_out"] & (before["lead_out_other"] > 0)
    groups["lead_out_main_group"] = groups["lead_out"] & is_main
    groups["lead_plays"] = ~groups["lead_out"]
    groups["everyone"] = pd.Series(True, index=before.index)
    report = {}
    for name, g in groups.items():
        report[name] = judge(ours[g], new[g], actual[g], before[g])
        report[name] |= {"now": describe(ours[g], actual[g], before[g]), "new": describe(new[g], actual[g], before[g]),
                         "carries": {"now": float(before["volume"][g].mean()), "new": float(after["volume"][g].mean()),
                                     "actual": float(before["actual_carries"][g].mean())}}  # fmt: skip
    report["learned"] = {
        str(s): {name: m["share"]["inputs"][name]["weight"] / m["share"]["inputs"][name]["spread"]
                 for _, name in INPUTS} | {"extra_carries": m["share"]["inputs"]["extra_carries"]["weight"] / m["share"]["inputs"]["extra_carries"]["spread"]}
        for s, m in zip(TEST_YEARS, models)
    }  # fmt: skip
    report["passed"] = report["lead_out"]["passed"] and report["everyone"]["after"] <= report["everyone"]["before"]
    return report


# --- B. Easier matchups ------------------------------------------------------


def label_easier(test, explain_week, ordinary, cutoffs):
    """Whether each player has an easier label, from what was known before that week."""
    shares = pd.concat(
        explain_week(rows, ordinary[key])["opponent_share"] for key, rows in test.groupby(["season", "week"])
    )
    shares = shares.loc[test.index]
    return shares >= cutoffs[PLUS], shares


def tidy(test, projection, market, easier, shares, cutoffs):
    return pd.DataFrame(
        {"game_id": test["game_id"], "season": test["season"], "projection": projection,
         "actual": test[f"actual_{market.name}"], "easier": easier, "tougher": shares <= cutoffs[MINUS]}
    )  # fmt: skip


def walk(rows, market, seasons, fit, predict, explainer, ordinary, cutoffs):
    """Return each test season's predictions, and 2017's from the 2018 model."""
    found = {}
    for season in seasons:
        table = rows(season)
        model = fit(table[table["season"] < season], season)
        for year in [season] + ([FIRST] if season == min(TEST_YEARS) else []):
            test = table[(table["season"] == year) & main_group(table, market)].reset_index(drop=True)
            explain_week = partial(explainer, model)
            easier, shares = label_easier(test, explain_week, ordinary, cutoffs)
            found[year] = tidy(test, predict(test, model), market, easier, shares, cutoffs)
    return found


def best_multiplier(rows):
    """The number that, times our projections, gives the lowest average miss. A weighted median."""
    rows = rows[rows["projection"] > 0].reset_index(drop=True)
    ratio = (rows["actual"] / rows["projection"]).sort_values()
    weight = rows["projection"].loc[ratio.index].cumsum()
    return float(ratio.iloc[int(np.searchsorted(weight, weight.iloc[-1] / 2))])


def correct(found):
    """Judge the correction, learned for each season from earlier ones."""
    parts, used = [], {}
    for season in TEST_YEARS:
        earlier = [FIRST] if season == min(TEST_YEARS) else [y for y in TEST_YEARS if y < season]
        past = pd.concat(found[y] for y in earlier)
        used[str(season)] = number = best_multiplier(past[past["easier"]])
        rows = found[season]
        parts.append(rows.assign(new=rows["projection"].where(~rows["easier"], rows["projection"] * number)))
    table = pd.concat(parts, ignore_index=True)
    easy, tough = table[table["easier"]], table[table["tougher"]]
    average = table[~table["easier"] & ~table["tougher"]]
    return {
        **judge(easy["projection"], easy["new"], easy["actual"], easy), "multipliers": used,
        "easier": describe(easy["projection"], easy["actual"], easy),
        "average": describe(average["projection"], average["actual"], average),
        "tougher": describe(tough["projection"], tough["actual"], tough),
        "main_group_miss": float((table["projection"] - table["actual"]).abs().mean()),
    }  # fmt: skip


def make_ordinary(games, make):
    starts = games[games["season"] >= FIRST].groupby(["season", "week"])["kickoff"].min()
    return {key: make(games[games["kickoff"] < start.normalize()], key[0]) for key, start in starts.items()}


def check_old_stat(tables, ordinary, cutoffs, chosen, stage14, name):
    """Rushing and passing yards use the stage 10 version, receivers the stage 17 one."""
    market, picks = BY_NAME[name], {s: Settings(**chosen[name]["settings_used"][str(s)]) for s in TEST_YEARS}
    extra, pulls = [], {}
    is_receiver = name in ("receiving_yards", "receptions")
    if is_receiver:
        extra = [pair for idea in stage14[name]["kept"] for pair in idea_inputs(idea, market)]
        extra += (EXPERIENCE_INPUTS if name == "receiving_yards" else []) + [("share", "role_A")]
        pulls = stage14[name]["pulls_used"]

    def rows(season):
        table = tables[picks[season].share_weight]
        table = keep_players(table[table["season"] <= season], market)
        return prepare(table, market, picks[season].pull, table["season"] < season) if is_receiver else table

    def fit(table, season):
        more = {"volume_penalty": pulls[str(season)]} if is_receiver else {}
        return fit_market(table, market, picks[season], extra=extra, **more)

    return name, correct(walk(
        rows, market, TEST_YEARS, fit, lambda t, m: project(t, market, m)["projection"],
        lambda m, t, o: explain(t, market, m, o), ordinary, cutoffs[name],
    ))  # fmt: skip


def check_new_stat(tables, ordinary, cutoffs, stage19, number):
    stat = NEW_STATS[number]
    picks = {s: Settings(**stage19[stat.name]["settings_used"][str(s)]) for s in TEST_YEARS}

    def rows(season):
        table = tables[picks[season].share_weight]
        return table[(table["season"] <= season) & table["position"].isin(stat.market.positions)]

    return stat.name, correct(walk(
        rows, stat.market, TEST_YEARS, lambda t, s: fit_stat(t, stat, picks[s]),
        lambda t, m: project_stat(t, stat, m)["projection"], lambda m, t, o: explain_stat(t, stat, m, o),
        ordinary, cutoffs[stat.name],
    ))  # fmt: skip


def test_b():
    chosen, stage14 = json.loads(RESULTS.read_text()), json.loads(STAGE14.read_text())
    stage19, old_cuts = json.loads(STAGE19.read_text()), json.loads(CUTOFFS.read_text())
    new_cuts = json.loads(NEW_CUTOFFS.read_text())
    data, snaps, runs, qbs = load_new()
    if data["games"]["season"].max() > LAST_SEASON:
        raise ValueError("A season is too late.")
    games, teams = data["games"], summarize_teams(data["player_games"])
    starts = list_starts(games, qbs, runs)
    ordinary = make_ordinary(games, partial(ordinary_values, teams))
    new_ordinary = make_ordinary(games, partial(ordinary_for_new, teams, starts))
    roles = build_everything()[0]
    weights = lambda results: sorted({s["share_weight"] for r in results for s in r["settings_used"].values()})  # noqa: E731
    with ProcessPoolExecutor(max_workers=4) as pool:
        need = weights([chosen[n] for n in ("rushing_yards", "passing_yards")])
        old = {w: pool.submit(build_old, data, w) for w in need}
        new = {w: pool.submit(build_with_results, data, snaps, runs, qbs, w) for w in weights(stage19.values())}
        old, new = ({w: job.result() for w, job in jobs.items()} for jobs in (old, new))
        jobs = [pool.submit(check_old_stat, roles if n.startswith("rec") else old, ordinary, old_cuts, chosen, stage14, n)
                for n in BY_NAME]  # fmt: skip
        jobs += [pool.submit(check_new_stat, new, new_ordinary, new_cuts, stage19, i) for i in range(3)]
        results = dict(job.result() for job in jobs)
    stage17 = json.loads((OUTPUTS / "stage17_results.json").read_text())
    for name, r in results.items():  # the starting points must be the versions in use
        now = (stage19[name]["misses"]["model"] if name in stage19 else stage17[name]["A"]["final"]["after"]
               if name in stage17 else chosen[name]["main_group"]["final"]["model"])  # fmt: skip
        if not np.isclose(r["main_group_miss"], now):
            raise ValueError(f"{name}: {r['main_group_miss']} isn't the version in use, {now}.")
    return results


def build_old(data, weight):
    return add_results(build_rows(**data, share_weight=weight), data["player_games"])


def show(name, r):
    print(f"\n{name}: {'PASSED' if r['passed'] else 'FAILED'}  {r['players']} players in {r['games']} games")
    print(f"  {r['before']:.3f} to {r['after']:.3f}, gain {r['gain']:+.3f} ({r['low']:+.3f} to {r['high']:+.3f}), "
          f"won {r['seasons_won']} of 5 { {s: round(g, 3) for s, g in r['gain_by_season'].items()} }")  # fmt: skip
    for key in ["now", "new", "easier", "average", "tougher"]:
        if key in r:
            d = r[key]
            print(f"  {key:<8} beat us {d['beat_us']:.1%} ({d['low']:.1%} to {d['high']:.1%}), n {d['players']}, "
                  f"ours {d['ours']:.2f}, real {d['actual']:.2f}")  # fmt: skip
    for key in ["carries", "multipliers"]:
        if key in r:
            print(f"  {key}: { {k: round(v, 3) for k, v in r[key].items()} }")


def main():
    if sys.argv[1:] not in (["A"], ["B"]):
        sys.exit("Choose A or B")
    part = sys.argv[1]
    report = test_a() if part == "A" else test_b()
    SAVED[part].write_text(json.dumps(report, indent=1) + "\n")
    for name, r in report.items():
        if name not in ("learned", "passed"):
            show(name, r)
    if part == "A":
        print("\nlearned", report["learned"], "\nA", "PASSED" if report["passed"] else "FAILED")


if __name__ == "__main__":
    main()
