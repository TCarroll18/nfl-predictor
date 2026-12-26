"""Stage 19: RB receptions, RB receiving yards and QB rushing yards.

The rules are fixed in outputs/stage19_definitions.md. Running backs use the stage 10 method
with three more inputs. A QB's rushing is projected in three parts: designed runs, scrambles and
kneel-downs. Everything known about a player comes from games that kicked off earlier.
"""

from collections import defaultdict
from dataclasses import dataclass
from itertools import product

import numpy as np
import pandas as pd
from sklearn.linear_model import QuantileRegressor

from src.data import MOVED_TEAMS
from src.prop_models import (
    MARKETS,
    SHARE_WEIGHTS,
    Market,
    Settings,
    apply_ridge,
    expanded_group,
    fit_market,
    fit_ridge,
    list_settings,
    main_group,
    project,
)

WR_TE = {market.name: market for market in MARKETS}
LEAST_TARGETS = 2  # last-8 average for a running back to qualify


@dataclass(frozen=True)
class NewStat:
    name: str  # what the logs call it. The market's own name is the column it is measured in
    market: Market


def back_market(name, label):
    like = WR_TE[name]
    return Market(name, label, ("RB",), like.volume, like.rate, LEAST_TARGETS, like.pulls)


QB_RUSHING = Market("rushing_yards", "QB rushing yards", ("QB",), "attempts", "yards_per_carry", 0, (8, 4, 2))
STATS = [
    NewStat("rb_receptions", back_market("receptions", "RB receptions")),
    NewStat("rb_receiving_yards", back_market("receiving_yards", "RB receiving yards")),
    NewStat("qb_rushing_yards", QB_RUSHING),
]


def latest_before(rows, history):
    """Join each player's newest history from a game that kicked off before this one."""
    ordered = rows[["player_id", "kickoff"]].reset_index().sort_values("kickoff", kind="stable")
    history = history.sort_values("kickoff", kind="stable")
    found = pd.merge_asof(ordered, history, on="kickoff", by="player_id", allow_exact_matches=False)
    return rows.join(found.set_index("index").drop(columns=["player_id", "kickoff"]))


# --- Running backs ----------------------------------------------------------

SNAPS = {"snap_last8": 8, "snap_last3": 3}
BACK_INPUTS = [("share", "snap_last8"), ("share", "snap_last3"), ("share", "our_margin")]


def add_snaps(rows, snap_shares, kickoffs):
    """Add his average snap share over his last 8 and last 3 games. None yet counts as 0."""
    table = snap_shares.reset_index()
    table["kickoff"] = table["game_id"].map(kickoffs)
    table = table.dropna(subset=["kickoff", "snap_share"]).sort_values("kickoff", kind="stable")
    shares = table.groupby("player_id")["snap_share"]
    for name, count in SNAPS.items():
        table[name] = shares.transform(lambda s, n=count: s.rolling(n, min_periods=1).mean())
    rows = latest_before(rows, table[["player_id", "kickoff", *SNAPS]])
    return rows.fillna(dict.fromkeys(SNAPS, 0.0))


# --- QB rushing: what each start was made of ----------------------------------

RUNS = ["designed", "scramble"]
PARTS = [*RUNS, "kneel"]
RUN_COLUMNS = ["game_id", "posteam", "rusher_player_id", "yards_gained", "qb_kneel", "qb_scramble",
               "two_point_attempt"]  # fmt: skip
OPPONENT_WEIGHT, SEASON_RESET = 0.10, 1 / 3
RUNS_PER_START = 10  # how many runs one start's worth of pull is, for yards on each run


def split_runs(plays):
    """Return the number and yards of each kind of run, for each game and player."""
    runs = plays[plays["rusher_player_id"].notna() & (plays["two_point_attempt"] != 1)]
    kind = np.select([runs["qb_kneel"] == 1, runs["qb_scramble"] == 1], ["kneel", "scramble"], "designed")
    runs = runs.assign(kind=kind, player_id=runs["rusher_player_id"])
    table = runs.groupby(["game_id", "player_id", "kind"])["yards_gained"].agg(["size", "sum"])
    table = table.unstack("kind").fillna(0.0)
    return pd.DataFrame(
        {f"{what}_{part}": table.get((stat, part), 0.0)
         for part in PARTS for what, stat in [("runs", "size"), ("yards", "sum")]},
        index=table.index,
    )  # fmt: skip


def list_starts(games, qbs, runs):
    """One row for each start, oldest first, with what he ran for. No runs counts as zeros."""
    rows = []
    for game in games.itertuples():
        for team, opponent in [(game.home_team, game.away_team), (game.away_team, game.home_team)]:
            if (game.game_id, team) in qbs:
                rows.append((game.game_id, game.season, game.kickoff, team, opponent, qbs[game.game_id, team]))
    starts = pd.DataFrame(rows, columns=["game_id", "season", "kickoff", "team", "opponent", "player_id"])
    return starts.join(runs, on=["game_id", "player_id"]).fillna(dict.fromkeys(runs.columns, 0.0))


def describe_starts(starts, weight):
    """Each QB's faded totals after each of his starts, for use in later games."""
    columns = [f"{what}_{part}" for part in PARTS for what in ["runs", "yards"]]
    totals, rows = defaultdict(lambda: np.zeros(len(columns) + 1)), []
    recent = defaultdict(list)
    for row, numbers in zip(starts.itertuples(), starts[columns].to_numpy()):
        now = (1 - weight) * totals[row.player_id] + np.append(numbers, 1.0)
        totals[row.player_id] = now
        recent[row.player_id].append(sum(numbers[1::2]))
        rows.append([row.player_id, row.kickoff, *now, np.mean(recent[row.player_id][-8:])])
    names = [f"faded_{c}" for c in columns] + ["faded_starts", "last8_starts"]
    return pd.DataFrame(rows, columns=["player_id", "kickoff", *names])


def rate_opponents(games, starts):
    """What each defense usually allows starting QBs on runs, before each game.

    Returns {(game, defense): yards}. A season starts a third of the way back to the average of all
    earlier seasons, which is also where a team begins.
    """
    allowed = dict(zip(zip(starts["game_id"], starts["opponent"]),
                       starts["yards_designed"] + starts["yards_scramble"]))  # fmt: skip
    rating, season, league, seen, result = {}, None, None, [], {}
    for game in games.itertuples():
        if game.season != season:
            season = game.season
            league = np.mean(seen) if seen else None
            rating = {t: r + SEASON_RESET * (league - r) for t, r in rating.items()}
        for team in [game.home_team, game.away_team]:
            result[game.game_id, team] = rating.get(team, league)
        for team in [game.home_team, game.away_team]:
            value = allowed.get((game.game_id, team))
            if value is None:
                continue
            seen.append(value)
            before = rating.get(team, league if league is not None else value)
            rating[team] = before + OPPONENT_WEIGHT * (value - before)
    return result


def add_qb_history(rows, games, starts, weight):
    """Add his record, and what the opponent allows, to each QB's row."""
    rows = latest_before(rows, describe_starts(starts, weight))
    faded = [column for column in rows if column.startswith("faded_") and ("runs_" in column or "yards_" in column or column == "faded_starts")]
    rows = rows.fillna(dict.fromkeys(faded, 0.0))
    allows = rate_opponents(games, starts)
    return rows.assign(opponent_runs=[allows[key] for key in zip(rows["game_id"], rows["opponent"])])


def add_run_results(rows, runs):
    """Add what each QB's runs then were. None counts as zeros."""
    names = {column: f"actual_{column}" for column in runs}
    rows = rows.join(runs.rename(columns=names), on=["game_id", "player_id"])
    return rows.fillna(dict.fromkeys(names.values(), 0.0))


# --- QB rushing: the model ----------------------------------------------------


def own_record(rows, part, model):
    """(His usual number of runs a start, his yards on each), pulled toward the average starter."""
    pull, usual = model["pull"], model["averages"][part]
    number = (rows[f"faded_runs_{part}"] + pull * usual["runs"]) / (rows["faded_starts"] + pull)
    runs = pull * RUNS_PER_START
    each = (rows[f"faded_yards_{part}"] + runs * usual["yards"]) / (rows[f"faded_runs_{part}"] + runs)
    return number, each


def qb_inputs(rows, part, model):
    number, each = own_record(rows, part, model)
    count = pd.DataFrame({"own": number, "our_margin": rows["our_margin"], "our_total": rows["our_total"]})
    if part == "kneel":
        return count, None
    count = count.assign(opponent=rows["opponent_runs"], wind=rows["wind"])
    return count, pd.DataFrame({"own": each, "opponent": rows["opponent_runs"]})


def fit_qb(rows, market, settings):
    rows = rows[main_group(rows, market)]
    model = {"pull": settings.pull, "share_weight": settings.share_weight, "averages": {}, "parts": {}}
    for part in PARTS:
        runs, yards = rows[f"actual_runs_{part}"], rows[f"actual_yards_{part}"]
        model["averages"][part] = {"runs": float(runs.mean()), "yards": float(yards.sum() / runs.sum())}
        count, each = qb_inputs(rows, part, model)
        fitted = {"count": fit_ridge(count, runs)}
        if each is not None:
            ran = runs > 0
            fitted["each"] = fit_ridge(each[ran], yards[ran] / runs[ran], weights=runs[ran])
        model["parts"][part] = fitted
    middle = QuantileRegressor(quantile=0.5, alpha=0, solver="highs")
    middle.fit(add_up_parts(rows, model)["mean"].to_numpy().reshape(-1, 1), rows["actual_rushing_yards"])
    model["middle"] = {"constant": float(middle.intercept_), "slope": float(middle.coef_[0])}
    return model


def add_up_parts(rows, model):
    """Expected number and yards of each kind of run, and the total."""
    result = pd.DataFrame(index=rows.index)
    for part in PARTS:
        count, each = qb_inputs(rows, part, model)
        fitted = model["parts"][part]
        number = apply_ridge(fitted["count"], count).clip(lower=0)
        yards = model["averages"][part]["yards"] if each is None else apply_ridge(fitted["each"], each)
        result[f"{part}_runs"], result[f"{part}_yards"] = number, number * yards
    result["volume"] = result[[f"{part}_runs" for part in PARTS]].sum(axis=1)
    return result.assign(mean=result[[f"{part}_yards" for part in PARTS]].sum(axis=1))


def project_qb(rows, model):
    parts = add_up_parts(rows, model)
    middle = model["middle"]["constant"] + model["middle"]["slope"] * parts["mean"]
    return parts.assign(projection=middle.clip(lower=0))


# --- Any of the three ----------------------------------------------------------


def settings_for(stat):
    """Most cautious first, because a tie goes to the earlier one."""
    if stat.market == QB_RUSHING:
        return [Settings(w, pull) for pull, w in product(QB_RUSHING.pulls, SHARE_WEIGHTS)]
    return list_settings(stat.market)


def fit_stat(rows, stat, settings):
    if stat.market == QB_RUSHING:
        return fit_qb(rows, stat.market, settings)
    return fit_market(rows, stat.market, settings, extra=BACK_INPUTS)


def project_stat(rows, stat, model):
    return project_qb(rows, model) if stat.market == QB_RUSHING else project(rows, stat.market, model)


# --- Upcoming games -------------------------------------------------------------


def project_upcoming(tables, stats_models, games, upcoming, snap_shares, starts, unconfirmed):
    """Return a projection for each player who qualifies in the upcoming games.

    `tables` maps each share weight to stage 10's live rows. `unconfirmed` holds the (game, team)
    pairs whose QB is in doubt: they get no QB projection.
    """
    kickoffs = dict(zip(games["game_id"], games["kickoff"]))
    found = []
    for stat in STATS:
        model = stats_models.get(stat.name)
        if model is None:
            continue
        rows, market = tables[model["share_weight"]], stat.market
        rows = rows[rows["game_id"].isin(upcoming["game_id"]) & rows["position"].isin(market.positions)]
        rows = rows.drop(columns=[c for c in SNAPS if c in rows]).reset_index(drop=True)
        if market == QB_RUSHING:
            doubtful = [key in unconfirmed for key in zip(rows["game_id"], rows["team"])]
            rows = rows[~np.array(doubtful, dtype=bool)].reset_index(drop=True)
            rows = add_qb_history(rows, games, starts, model["share_weight"])
        else:
            rows = add_snaps(rows, snap_shares, kickoffs)
        is_main = main_group(rows, market)
        keep = is_main | expanded_group(rows, market)
        rows = rows.assign(group=np.where(is_main, "main", "expanded role"))[keep]
        if rows.empty:
            continue
        rows = rows.join(project_stat(rows, stat, model))
        found.append(
            rows[["game_id", "team", "opponent", "player_id", "position", "group"]].assign(
                market=stat.name,
                projection=rows["projection"].round(1),
                last8_average=rows[f"last8_{market.name}"].round(1),
                last8_median=rows[f"last8_median_{market.name}"].round(1),
                questionable=rows["questionable"] > 0,
            )
        )
    return pd.concat(found, ignore_index=True) if found else pd.DataFrame()
