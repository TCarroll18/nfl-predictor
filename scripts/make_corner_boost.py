"""Work out and lock the missing cornerbacks boost, by outputs/corner_boost_rules.md.

This isn't a test, and nothing passes or fails: the boost is the owner's decision. It uses
2018-2022 only, with each season projected from earlier seasons by the version in use.

Run from the project folder: python -m scripts.make_corner_boost
"""

import json

import nflreadpy as nfl
import pandas as pd

from scripts import compare_prop_role
from scripts.compare_prop_experience import STAGE14, STATS, keep_players, prepare
from scripts.compare_props import LAST_SEASON, RESULTS, TEST_YEARS, load_games
from src.corners import BOOST, faces_missing_corners, find_corner_snaps, find_missing_corners
from src.players import load_statuses
from src.prop_models import Settings, expanded_group, fit_market, main_group, project
from src.prop_volume import EXPERIENCE_INPUTS, idea_inputs

VERSION, REPLACES = "props-v6", "props-v4"
KEPT, MOST = 0.5, 0.10  # use half, up to 10%


def project_seasons(market, tables):
    """Project 2018-2022 with the version in use, each season from earlier ones only."""
    earlier = json.loads(STAGE14.read_text())[market.name]
    chosen = json.loads(RESULTS.read_text())[market.name]["settings_used"]
    extra = [pair for idea in earlier["kept"] for pair in idea_inputs(idea, market)]
    extra += (EXPERIENCE_INPUTS if market.name == "receiving_yards" else []) + [("share", "role_A")]
    parts = []
    for s in TEST_YEARS:
        settings = Settings(**chosen[str(s)])
        rows = tables[settings.share_weight]
        rows = keep_players(rows[rows["season"] <= s], market)
        rows = prepare(rows, market, settings.pull, rows["season"] < s)
        model = fit_market(rows[rows["season"] < s], market, settings, extra=extra,
                           volume_penalty=earlier["pulls_used"][str(s)])  # fmt: skip
        test = rows[rows["season"] == s]
        parts.append(test.join(project(test, market, model)))
    return pd.concat(parts)


def find_missing():
    """Return {(game, team): missing starting corners} for 2018-2022."""
    seasons = list(TEST_YEARS)
    games = load_games(seasons)
    if games["season"].max() > LAST_SEASON:
        raise ValueError("A season is too late.")
    rosters = pd.concat([nfl.load_rosters_weekly([season]).to_pandas() for season in seasons])
    snaps = nfl.load_snap_counts(seasons).to_pandas()
    corner_snaps = find_corner_snaps(snaps, rosters, nfl.load_players().to_pandas())
    return find_missing_corners(games, corner_snaps, load_statuses(seasons, games), set(games["game_id"]))


def work_out(rows, actual, boosted):
    """The boost, from the average actual and projected numbers of both groups."""
    groups = {}
    for name, some in {"boosted": boosted, "others": ~boosted}.items():
        groups[name] = {
            "players": int(some.sum()), "games": int(rows["game_id"][some].nunique()),
            "actual": float(actual[some].mean()), "projected": float(rows["projection"][some].mean()),
        }  # fmt: skip
        groups[name]["ratio"] = groups[name]["actual"] / groups[name]["projected"]
    full = groups["boosted"]["ratio"] / groups["others"]["ratio"] - 1
    return groups | {"full_boost": full, "boost": round(min(max(full * KEPT, 0), MOST), 3)}


def main():
    tables, missing = compare_prop_role.build_everything()[0], find_missing()
    starts = json.loads(compare_prop_role.SAVED.read_text())
    details = {}
    for market in STATS:
        rows = project_seasons(market, tables)
        actual, is_main = rows[f"actual_{market.name}"], main_group(rows, market)
        miss = (rows["projection"] - actual).abs()[is_main].mean()
        if abs(miss - starts[market.name]["A"]["final"]["after"]) > 1e-6:
            raise ValueError(f"{market.label}: these aren't the projections in use.")
        projected = is_main | expanded_group(rows, market)
        rows, actual = rows[projected], actual[projected]
        details[market.name] = work_out(rows, actual, faces_missing_corners(rows, missing))
    saved = {
        "version": VERSION, "replaces": REPLACES, "in_use": True, "passed_our_test": False,
        "used_because": "Owner's decision on December 28, 2026. It hasn't passed the usual test",
        "worked_out_on": "2018-2022", "rules": "outputs/corner_boost_rules.md",
        "boosts": {name: found["boost"] for name, found in details.items()}, "details": details,
    }  # fmt: skip
    BOOST.write_text(json.dumps(saved, indent=1) + "\n")
    print(json.dumps(saved, indent=1))


if __name__ == "__main__":
    main()
