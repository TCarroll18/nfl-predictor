"""Rebuild the star ratings for a finished week, as a look back only.

They were never shown or saved before kickoff, so they don't count in any record, and no rule
changes because of them. Each prop uses the last projection logged before kickoff and the last
lines saved. It prints totals only, and saves each rating to a private file.

    python -m scripts.look_back_stars 2026 16 props-data/prop_lines.csv props-data/look_back.csv
"""

import json
import sys

import nflreadpy as nfl
import pandas as pd

from scripts.freeze_back_role import FROZEN as STAGE23
from scripts.freeze_new_props import FROZEN as NEW_MODELS
from scripts.freeze_prop_experience import FROZEN as STAGE16
from scripts.freeze_prop_role import FROZEN as STAGE17
from scripts.freeze_prop_volume import FROZEN as STAGE14
from scripts.freeze_props import FROZEN as MODELS
from scripts.predict_live import LOG
from scripts.predict_new_props import find_unconfirmed, load_plays
from scripts.predict_props import load_players_and_stats, pick_versions
from scripts.save_stars import make_helpers, read_json
from src.data import clean_games
from src.forecasts import FORECAST_LOG
from src.live import add_utc_kickoff, predictions_that_count, standard_team_codes
from src.live_props import ACTIVE, MAIN, PROPS_LOG, build_live_tables, last_rows
from src.live_scores import SCORE_LOG, scores_that_count
from src.live_signals import latest_winds
from src.player_overrides import load_set_by_hand, set_statuses
from src.players import combine_statuses
from src.prop_new import QB_RUSHING, add_qb_history, list_starts, split_runs
from src.prop_new_live import NEW_CUTOFFS, NEW_DETAILS, NEW_LOG, NEW_RESULTS, merge_details
from src.prop_reasons import CUTOFFS, DETAILS
from src.prop_record import RESULTS
from src.props import (
    FIRST_HISTORY_SEASON,
    clean_player_games,
    find_starting_qbs,
    pick_dated_charts,
)
from src.star_ranges import ALL_STATS, describe_past
from src.star_record import grade_ratings
from src.stars import RANGES, make_inputs, rate_all

KEYS = ["game_id", "player_id", "market"]


def load_week(season, week):
    """Return (every player's row before that week, past facts, names), as a live run would have."""
    games = add_utc_kickoff(clean_games(nfl.load_schedules(list(range(FIRST_HISTORY_SEASON, season + 1))).to_pandas()))
    games = games.sort_values("kickoff", kind="stable").reset_index(drop=True)
    now = (games["season"] == season) & (games["week"] == week)
    finished = games[games["kickoff"] < games[now]["kickoff"].min()].reset_index(drop=True)
    wanted = games[now].reset_index(drop=True)
    stats, snaps, players = load_players_and_stats(season)
    player_games = clean_player_games(stats, snaps, players)
    player_games = player_games[player_games["game_id"].isin(finished["game_id"])]
    roster = standard_team_codes(nfl.load_rosters_weekly([season]).to_pandas())
    roster = roster[roster["week"] == week]
    injuries = standard_team_codes(nfl.load_injuries([season]).to_pandas())
    if "date_modified" not in injuries:
        injuries["date_modified"] = pd.NaT
    by_hand, _ = load_set_by_hand(season, week, wanted, set(roster["team"]), roster)
    statuses = combine_statuses(roster, injuries[injuries["week"] == week], wanted)
    picks = predictions_that_count(pd.read_csv(LOG))
    picks = picks[picks["game_id"].isin(wanted["game_id"])]
    scores = scores_that_count(pd.read_csv(SCORE_LOG))
    newer = [json.loads(path.read_text()) for path in [STAGE14, STAGE16, STAGE17, STAGE23]]
    models = pick_versions(json.loads(MODELS.read_text()), newer)[0] | json.loads(NEW_MODELS.read_text())["models"]
    tables = build_live_tables(
        finished, wanted, player_games, set_statuses(statuses, by_hand, season, week),
        pick_dated_charts(nfl.load_depth_charts([season]).to_pandas(),
                          pd.concat([finished[finished["season"] == season], wanted])),
        {(row[f"game_id"], row[f"{side}_team"]): row[f"{side}_qb_id"] for row in picks.to_dict("records") for side in ["home", "away"]},
        {game: (row["home_margin"], row["total"]) for game, row in scores.items()},
        latest_winds(pd.read_csv(FORECAST_LOG)), sorted({model["share_weight"] for model in models.values()}),
    )  # fmt: skip
    plays = load_plays(range(FIRST_HISTORY_SEASON, season + 1))
    qb_ids = set(players[players["position"] == "QB"]["gsis_id"])
    starts = list_starts(finished, find_starting_qbs(plays, qb_ids), split_runs(plays))
    both = pd.concat([finished, wanted], ignore_index=True)
    past = describe_past(player_games, stats, dict(zip(finished["game_id"], finished["kickoff"])))
    return tables, models, starts, both, wanted, past


def use_logged(tables, models, starts, games, past, logged, details):
    """Each stat's inputs, with the numbers that were really logged before kickoff."""
    parts, unmatched = [], 0
    for stat in ALL_STATS:
        model = models[stat.name]
        its = logged[logged["market"] == stat.name]
        rows = tables[model["share_weight"]]
        if stat.market == QB_RUSHING:
            rows = add_qb_history(rows[rows["position"] == "QB"].reset_index(drop=True), games, starts, model["share_weight"])
        rows = rows.drop(columns="questionable").merge(
            its[["game_id", "player_id", "group", "projection", "volume", "wind_knots", "questionable"]], on=["game_id", "player_id"]
        )  # fmt: skip
        unmatched += len(its) - len(rows)
        found = [details.get(g, {}).get(stat.name, {}).get(p) or {} for g, p in zip(rows["game_id"], rows["player_id"])]
        times = pd.Series([(1 + f.get("corners_share", 0)) * (1 + f.get("top_out_share", 0)) for f in found], index=rows.index)
        shown = rows["projection"].copy()
        rows = rows.assign(projection=rows["projection"] / times, wind=rows["wind_knots"], questionable=rows["questionable"].astype(float))
        part = make_inputs(rows, stat, past, dict(zip(its["player_id"], its["player"])), times)
        parts.append(part.assign(projection=shown.to_numpy()))
    if unmatched:
        print(f"{unmatched} logged projections couldn't be rebuilt.")
    return pd.concat(parts, ignore_index=True)


def main():
    if len(sys.argv) != 5:
        sys.exit("Give the season, the week, the private lines file and where to save the ratings")
    season, week = int(sys.argv[1]), int(sys.argv[2])
    tables, models, starts, games, wanted, past = load_week(season, week)
    logged = pd.concat([pd.read_csv(PROPS_LOG), pd.read_csv(NEW_LOG)], ignore_index=True)
    logged = last_rows(logged[logged["game_id"].isin(wanted["game_id"])], KEYS)
    logged = logged[logged["status"] == ACTIVE]
    details = merge_details(read_json(DETAILS), read_json(NEW_DETAILS))
    inputs = use_logged(tables, models, starts, games, past, logged, details)
    lines, log = pd.read_csv(sys.argv[3]), pd.read_csv(LOG)
    helpers = make_helpers(details, read_json(CUTOFFS) | read_json(NEW_CUTOFFS))
    rows = []
    for game in wanted.itertuples():  # each game as it stood just before its own kickoff
        now = game.kickoff_utc - pd.Timedelta(minutes=1)
        rows.append(rate_all(inputs[inputs["game_id"] == game.game_id], read_json(RANGES), lines, *helpers,
                             find_unconfirmed(log[pd.to_datetime(log["logged_at_utc"], utc=True) <= now], season, week, now),
                             {}, wanted[wanted["game_id"] == game.game_id], "look back", now))  # fmt: skip
    rows = pd.concat(rows, ignore_index=True)
    rows.to_csv(sys.argv[4], index=False)
    graded = grade_ratings(rows, read_json(RESULTS), read_json(NEW_RESULTS))
    print(f"{len(rows)} props, {(rows['skip'] == '').sum()} rated, {len(graded)} with a result to grade.")
    print(rows["skip"].replace("", "rated").value_counts().to_string())


if __name__ == "__main__":
    main()
