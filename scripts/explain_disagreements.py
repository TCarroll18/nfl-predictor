"""Look for reasons behind the 10 biggest disagreements, using what happened.

This uses each game's own snap counts and dropbacks, so it can only explain past
games. None of it is a model input, and no prediction is changed or scored.

Run from the project folder: python -m scripts.explain_disagreements
"""

import json

import nflreadpy as nfl
import numpy as np
import pandas as pd

from scripts.compare_market import EARLIER, LATER
from scripts.compare_stage5 import OUTPUTS
from src.market import MARKET, MODEL
from src.players import load_snaps

RECENT_GAMES = 4
REGULAR_SHARE = 0.5  # a regular averaged at least half the snaps in those games
PLAY_COLUMNS = ["game_id", "season", "posteam", "pass", "two_point_attempt", "passer_id"]
UNUSUAL = 0.10  # the 10% of team-games where regulars played least
CLEARLY_LOW = 0.75  # above this, a team is only just unusual

TABLE = OUTPUTS / "stage6_disagreements.csv"
CHECKS = OUTPUTS / "stage6_disagreement_checks.json"


def playing_time_kept(snaps, team_games):
    """How much of their usual playing time each team's regulars got.

    1.0 means as much as in the last four games. `team_games` has one row per
    team per game, in kickoff order.
    """
    lineups = {
        key: group.set_index("player_id")["share"]
        for key, group in snaps.groupby(["game_id", "team"])
    }
    rows = []
    for team, games in team_games.groupby("team"):
        ids = list(games["game_id"])
        for i in range(RECENT_GAMES, len(ids)):
            recent = [lineups.get((game, team)) for game in ids[i - RECENT_GAMES : i]]
            today = lineups.get((ids[i], team))
            if today is None or any(lineup is None for lineup in recent):
                continue
            usual = pd.concat(recent).groupby(level=0).sum() / RECENT_GAMES
            usual = usual[usual >= REGULAR_SHARE]
            kept = today.reindex(usual.index).fillna(0).sum() / usual.sum()
            rows.append({"game_id": ids[i], "team": team, "kept": kept})
    return pd.DataFrame(rows).set_index(["game_id", "team"])["kept"]


def list_team_games(games):
    """One row per team per game, within each season."""
    sides = [
        games[["game_id", "season", "kickoff", f"{side}_team"]].rename(
            columns={f"{side}_team": "team"}
        )
        for side in ["home", "away"]
    ]
    return pd.concat(sides).sort_values(["kickoff", "game_id"])


def is_final_week(games):
    """The last regular-season week: 17 through 2020, then 18."""
    last_week = np.where(games["season"] <= 2020, 17, 18)
    return (games["game_type"] == "REG") & (games["week"] == last_week)


def explain(row):
    """Say what the data supports about the team the market trusted less."""
    reasons = []
    if row["wrong_starter"]:
        reasons.append(row["wrong_starter"])
    if row["kept"] <= row["unusual_below"]:
        strength = "consistent with" if row["kept"] <= CLEARLY_LOW else "weak evidence of"
        reasons.append(
            f"{row['doubted']}'s regulars got {row['kept']:.0%} of their usual "
            f"playing time, {strength} resting players"
        )
    if row["new_qb"]:
        reasons.append(row["new_qb"])
    return "; ".join(reasons) or "No clear reason in the data"


def first_dropbacks(plays, qb_ids):
    """Map (game, team) to the first QB who dropped back, in every season."""
    dropbacks = plays[
        (plays["pass"] == 1)
        & (plays["two_point_attempt"] != 1)
        & plays["passer_id"].isin(qb_ids)
    ]
    return dropbacks.groupby(["game_id", "posteam"])["passer_id"].first().to_dict()


def count_wrong_starters(games, first):
    """Compare the starters the model was given with the first QB to drop back."""
    checked = different = 0
    for side in ["home", "away"]:
        keys = zip(games["game_id"], games[f"{side}_team"])
        for key, given in zip(keys, games[f"{side}_qb_id"]):
            if key in first:
                checked += 1
                different += first[key] != given
    return checked, different


def load_all_games():
    columns = ["game_id", "season", "game_type", "week", "kickoff", "home_team",
               "away_team", "home_qb_id", "away_qb_id", MODEL, MARKET]  # fmt: skip
    files = [pd.read_csv(path, parse_dates=["kickoff"]) for path in [EARLIER, LATER]]
    return pd.concat([file[columns] for file in files], ignore_index=True)


def main():
    games = load_all_games()
    seasons = sorted(games["season"].unique())
    snaps = load_snaps(seasons)
    kept = pd.concat(
        playing_time_kept(snaps, list_team_games(group))
        for _, group in games.groupby("season")
    )
    final_ids = set(games[is_final_week(games)]["game_id"])
    other = kept[~kept.index.get_level_values("game_id").isin(final_ids)]
    unusual_below = float(other.quantile(UNUSUAL))

    # Who took the first dropback, compared with the starter the model was given.
    players = nfl.load_players().to_pandas().dropna(subset=["gsis_id"])
    names = dict(zip(players["gsis_id"], players["display_name"]))
    qb_ids = set(players[players["position"] == "QB"]["gsis_id"])
    plays = pd.concat(
        nfl.load_pbp([season]).select(PLAY_COLUMNS).to_pandas() for season in seasons
    )
    first = first_dropbacks(plays, qb_ids)

    top = pd.read_csv(TABLE)
    given = games.set_index("game_id")
    rows = []
    for game in top.to_dict("records"):
        doubted = "home" if game[MARKET] < game[MODEL] else "away"
        team = game[f"{doubted}_team"]
        wrong = []
        for side in ["home", "away"]:
            actual = first.get((game["game_id"], game[f"{side}_team"]))
            if actual and actual != given.loc[game["game_id"], f"{side}_qb_id"]:
                wrong.append(
                    f"The schedule named {game[f'{side}_qb_name']} as "
                    f"{game[f'{side}_team']}'s starter, but {names[actual]} took the first dropback"
                )
        previous, starter = game[f"{doubted}_previous_qb"], game[f"{doubted}_qb_name"]
        changed = isinstance(previous, str) and previous != starter and not wrong
        rows.append(
            {
                "doubted": team,
                "kept": kept[game["game_id"], team],
                "unusual_below": unusual_below,
                "wrong_starter": "; ".join(wrong),
                "new_qb": f"{starter} started instead of {previous}" if changed else "",
            }
        )
    facts = pd.DataFrame(rows)
    top["market_trusted_less"] = facts["doubted"]
    top["their_regulars_playing_time"] = facts["kept"].round(3)
    top["likely_reason"] = [explain(row) for row in rows]
    top.to_csv(TABLE, index=False)

    gaps = (games[MODEL] - games[MARKET]).abs() * 100
    final_week, big = is_final_week(games), gaps >= 10
    checked, different = count_wrong_starters(games[games["season"] <= 2022], first)
    checks = {
        "usual_playing_time_kept_median": float(other.median()),
        "unusual_below": unusual_below,
        "final_week_10_plus_share": float(big[final_week].mean()),
        "other_weeks_10_plus_share": float(big[~final_week].mean()),
        "final_week_games": int(final_week.sum()),
        "starters_checked_2018_2022": checked,
        "starters_not_first_to_drop_back_2018_2022": int(different),
    }
    CHECKS.write_text(json.dumps(checks, indent=2) + "\n")
    print(top[["game_id", "market_trusted_less", "closer", "likely_reason"]].to_string())
    print(json.dumps(checks, indent=2))


if __name__ == "__main__":
    main()
