"""Predict games before kickoff, using models frozen from seasons before 2023.

This never fits a model and never compares a prediction with a result.
"""

from dataclasses import dataclass, field

import pandas as pd

from src.data import MOVED_TEAMS
from src.elo import EloSettings, run_elo
from src.matchups import MATCHUPS, run_matchups, summarize_matchups
from src.model import add_adjustment
from src.players import RESERVE_STATUSES, run_missing_players
from src.qb import QbSettings, run_qb_ratings, summarize_qb_games

# The schedule often names the wrong starter from 2024 on, so from 2023 on use
# the play-by-play. Earlier seasons keep the schedule's QBs, because the frozen
# weights were learned from those.
FIRST_PLAY_BY_PLAY_STARTERS = 2023

FIRST_RATING_SEASON = 2015  # as in stages 1-4. Earlier games are QB history.
MAX_DATA_AGE = pd.Timedelta(hours=36)
FINAL_STATUSES = ["Out", "Doubtful", "Questionable"]


class LiveDataError(Exception):
    """The data is stale or missing, so no prediction should be made."""


# --- Choosing the games -----------------------------------------------------


def add_utc_kickoff(games):
    """Kickoff times are in Eastern time. Add a UTC version."""
    eastern = games["kickoff"].dt.tz_localize("America/New_York")
    return games.assign(kickoff_utc=eastern.dt.tz_convert("UTC"))


def split_games(games, now):
    """Return the games that have kicked off, and the rest of the current week."""
    has_started = games["kickoff_utc"] <= now
    not_started = games[~has_started]
    if not_started.empty:
        raise LiveDataError("The schedule has no games left to predict.")

    season, week = not_started[["season", "week"]].min()
    is_current = (not_started["season"] == season) & (not_started["week"] == week)
    upcoming = not_started[is_current]
    if upcoming["kickoff_utc"].isna().any():
        raise LiveDataError(f"Some week {week} games have no kickoff time yet.")
    teams = list(upcoming["home_team"]) + list(upcoming["away_team"])
    if len(teams) != len(set(teams)):
        raise LiveDataError(f"A team appears twice in week {week}.")
    return games[has_started], upcoming


def keep_finished_games(started, upcoming, plays, snaps):
    """Return the finished games, after checking that none we need is missing.

    A team we are predicting must have a score, plays and snap counts for every
    game it has started this season. Other teams' newest games may be left out,
    because they can't affect this week's predictions.
    """
    season = upcoming["season"].iloc[0]
    has_plays = set(zip(plays["game_id"], plays["posteam"]))
    has_snaps = set(zip(snaps["game_id"], snaps["team"]))
    teams = set(upcoming["home_team"]) | set(upcoming["away_team"])

    problems = []
    incomplete = []
    for game in started[started["season"] == season].itertuples():
        for team in [game.home_team, game.away_team]:
            missing = []
            if pd.isna(game.home_score) or pd.isna(game.away_score):
                missing.append("final score")
            if (game.game_id, team) not in has_plays:
                missing.append("plays")
            if (game.game_id, team) not in has_snaps:
                missing.append("snap counts")
            if missing:
                incomplete.append(game.game_id)
                if team in teams:
                    problems.append(f"{game.game_id} ({team}): no {', '.join(missing)}")
    if problems:
        raise LiveDataError("Earlier games are missing data:\n  " + "\n  ".join(problems))

    finished = started.dropna(subset=["home_score", "away_score"])
    return finished[~finished["game_id"].isin(incomplete)]


def check_age(name, updated_at, now):
    """Stop if a data file is too old, or doesn't say how old it is."""
    if updated_at is None:
        raise LiveDataError(f"The {name} data doesn't say when it was updated.")
    age = now - updated_at
    if age > MAX_DATA_AGE:
        hours = age.total_seconds() / 3600
        raise LiveDataError(f"The {name} data is stale: {hours:.0f} hours old.")


# --- Starting quarterbacks --------------------------------------------------


def first_dropback_starters(plays, qb_ids):
    """Map (game, team) to the first QB who dropped back.

    Only real QBs count, because a running back sometimes throws a team's first
    pass. The plays must be in the order they happened, as downloaded.
    """
    dropbacks = plays[
        (plays["season"] >= FIRST_PLAY_BY_PLAY_STARTERS)
        & (plays["pass"] == 1)
        & (plays["two_point_attempt"] != 1)
        & plays["passer_id"].isin(qb_ids)
    ]
    return dropbacks.groupby(["game_id", "posteam"])["passer_id"].first().to_dict()


def use_play_by_play_starters(finished, starters, names):
    """Replace the schedule's QBs in finished games from 2023 on."""
    finished = finished.copy()
    is_recent = finished["season"] >= FIRST_PLAY_BY_PLAY_STARTERS
    for side in ["home", "away"]:
        recent = finished[is_recent]
        keys = list(zip(recent["game_id"], recent[f"{side}_team"]))
        missing = [key for key in keys if key not in starters]
        if missing:
            raise LiveDataError(f"No QB dropback found for: {missing}")
        ids = [starters[key] for key in keys]
        finished.loc[is_recent, f"{side}_qb_id"] = ids
        finished.loc[is_recent, f"{side}_qb_name"] = [names.get(i, i) for i in ids]
    return finished


@dataclass
class QbNews:
    """What we know about one team's QBs before kickoff."""

    depth: list  # QB ids, first on the depth chart first
    schedule_id: str  # None if the schedule doesn't name one
    last_starter: str  # who started the team's previous game
    reports: dict = field(default_factory=dict)  # QB id -> injury report status
    roster: dict = field(default_factory=dict)  # QB id -> roster status


@dataclass
class QbPick:
    team: str
    qb_id: str  # None if nobody is available
    reason: str
    depth_id: str
    schedule_id: str
    changed: bool = False
    flags: list = field(default_factory=list)


def why_unavailable(qb_id, news):
    """Return why a QB can't play, or None if he can."""
    if news.reports.get(qb_id) in ["Out", "Doubtful"]:
        return news.reports[qb_id]
    if news.roster.get(qb_id) in RESERVE_STATUSES:
        return "on reserve"
    return None


def find_flags(qb_id, depth_id, news, names):
    """Return the reasons to double-check this team's QB."""
    if qb_id is None:
        return ["no QB available, so you must choose one"]
    flags = []
    if depth_id != news.schedule_id:
        listed = names.get(news.schedule_id, news.schedule_id or "nobody")
        flags.append(f"schedule says {listed}")
    unavailable = why_unavailable(qb_id, news)
    if unavailable:
        flags.append(f"he is {unavailable}")
    elif news.roster.get(qb_id) != "ACT":
        flags.append("not on the active roster")
    if news.reports.get(qb_id) == "Questionable":
        flags.append("Questionable")
    if qb_id != news.last_starter:
        flags.append(f"last game: {names.get(news.last_starter, news.last_starter)}")
    return flags


def pick_qb(team, news, names):
    """Take the first available QB on the depth chart."""
    skipped = []
    for rank, qb_id in enumerate(news.depth, start=1):
        unavailable = why_unavailable(qb_id, news)
        if unavailable is None:
            reason = f"depth chart #{rank}"
            break
        skipped.append(f"{names.get(qb_id, qb_id)} is {unavailable}")
    else:
        qb_id, reason = None, "nobody available"
    if skipped:
        reason += f" ({', '.join(skipped)})"
    flags = find_flags(qb_id, qb_id, news, names)
    return QbPick(team, qb_id, reason, qb_id, news.schedule_id, flags=flags)


def change_qb(pick, qb_id, reason, news, names):
    """Return a new pick with the QB the user chose."""
    flags = find_flags(qb_id, pick.depth_id, news, names)
    return QbPick(
        pick.team, qb_id, reason, pick.depth_id, pick.schedule_id, True, flags
    )


def gather_qb_news(upcoming, finished, depth, injuries, rosters):
    """Return each team's QB news. `injuries` and `rosters` are for this week."""
    qbs = depth[(depth["pos_abb"] == "QB") & (depth["dt"] == depth["dt"].max())]
    qbs = qbs.sort_values("pos_rank")
    if qbs["gsis_id"].isna().any():
        unknown = list(qbs[qbs["gsis_id"].isna()]["player_name"])
        print(f"Note: ignoring depth chart QBs without a player ID: {unknown}")
        qbs = qbs.dropna(subset=["gsis_id"])

    news = {}
    for game in upcoming.itertuples():
        for side in ["home", "away"]:
            team = getattr(game, f"{side}_team")
            team_depth = list(dict.fromkeys(qbs[qbs["team"] == team]["gsis_id"]))
            if not team_depth:
                raise LiveDataError(f"No QBs on the depth chart for {team}.")
            roster = rosters[rosters["team"] == team]
            if roster.empty:
                raise LiveDataError(f"No week {game.week} roster for {team}.")
            report = injuries[injuries["team"] == team]
            schedule_id = getattr(game, f"{side}_qb_id")

            played = (finished["home_team"] == team) | (finished["away_team"] == team)
            last = finished[played].iloc[-1]
            last_side = "home" if last["home_team"] == team else "away"
            news[team] = QbNews(
                depth=team_depth,
                schedule_id=None if pd.isna(schedule_id) else schedule_id,
                last_starter=last[f"{last_side}_qb_id"],
                reports=dict(zip(report["gsis_id"], report["report_status"])),
                roster=dict(zip(roster["gsis_id"], roster["status"])),
            )
    return news


def set_qbs(upcoming, picks, names):
    """Put the confirmed QBs into the upcoming games."""
    upcoming = upcoming.copy()
    for side in ["home", "away"]:
        ids = [picks[team].qb_id for team in upcoming[f"{side}_team"]]
        upcoming[f"{side}_qb_id"] = ids
        upcoming[f"{side}_qb_name"] = [names.get(qb_id, qb_id) for qb_id in ids]
    return upcoming


# --- Predicting -------------------------------------------------------------


def predict(finished, upcoming, plays, snaps, statuses, settings):
    """Return `upcoming` with both models' home win probabilities added.

    The rating functions record each prediction before they use that game's
    result. So the upcoming games can go at the end with a made-up 0-0 result,
    which only affects ratings that nobody uses.
    """
    default, challenger = settings["default"], settings["challenger"]
    history = pd.concat(
        [finished, upcoming.assign(home_score=0.0, away_score=0.0)], ignore_index=True
    )
    games = history[history["season"] >= FIRST_RATING_SEASON].reset_index(drop=True)

    elo_prob = run_elo(games, EloSettings(**default["elo"]))["home_win_prob"]

    rated, _ = run_qb_ratings(
        history,
        summarize_qb_games(plays),
        default["qb_starting_value"],
        QbSettings(**default["qb"]),
    )
    missing = run_missing_players(
        games, snaps, statuses, challenger["window"], challenger["regulars_only"]
    )
    summary = summarize_matchups(plays[plays["season"] >= FIRST_RATING_SEASON])
    summary = pd.concat([summary, make_placeholders(upcoming)], ignore_index=True)
    matchups = run_matchups(games, summary, challenger["matchup_update_weight"])

    # Keep only the upcoming games, which are the last rows of every table. Do
    # this before joining tables, because joining can change the row order.
    count = len(upcoming)
    qb_change = rated[["qb_change_gap"]].tail(count).to_numpy()
    default_prob = add_adjustment(
        elo_prob.tail(count).to_numpy(), qb_change, [default["qb_weight"]]
    )
    inputs = pd.concat([missing.tail(count), matchups.tail(count)], axis=1)
    scales = {name: v["typical_change"] for name, v in challenger["inputs"].items()}
    weights = [v["weight"] for v in challenger["inputs"].values()]
    scaled = (inputs[list(scales)] / pd.Series(scales)).to_numpy()
    challenger_prob = add_adjustment(default_prob, scaled, weights)

    result = upcoming.assign(
        default_home_prob=default_prob, challenger_home_prob=challenger_prob
    )
    if result[["default_home_prob", "challenger_home_prob"]].isna().any().any():
        raise LiveDataError("A prediction couldn't be calculated.")
    return result


def make_placeholders(upcoming):
    """Return empty matchup results for games that haven't been played."""
    rows = [
        {"game_id": game.game_id, "team": team, **{f"off_{k}": 0.0 for k in MATCHUPS}}
        for game in upcoming.itertuples()
        for team in [game.home_team, game.away_team]
    ]
    return pd.DataFrame(rows)


# --- The log ----------------------------------------------------------------


def format_utc(time):
    return time.strftime("%Y-%m-%dT%H:%M:%SZ")


def make_log_rows(predictions, picks, names, final_teams, details, settings, now):
    """Return one log row per game, leaving out any that have kicked off.

    `details` holds the values that are the same for every game in a run.
    """
    rows = []
    for game in predictions[predictions["kickoff_utc"] > now].itertuples():
        row = {
            "logged_at_utc": format_utc(now),
            "kickoff_utc": format_utc(game.kickoff_utc),
            "game_id": game.game_id,
            "season": game.season,
            "week": game.week,
            "away_team": game.away_team,
            "home_team": game.home_team,
            "default_version": settings["default"]["version"],
            "default_home_prob": round(game.default_home_prob, 6),
            "challenger_version": settings["challenger"]["version"],
            "challenger_home_prob": round(game.challenger_home_prob, 6),
        }
        for side in ["away", "home"]:
            team = getattr(game, f"{side}_team")
            pick = picks[team]
            row |= {
                f"{side}_qb_id": pick.qb_id,
                f"{side}_qb": names.get(pick.qb_id, pick.qb_id),
                f"{side}_qb_reason": pick.reason,
                f"{side}_qb_changed_by_user": pick.changed,
                f"{side}_qb_flags": "; ".join(pick.flags),
                f"{side}_depth_chart_qb": names.get(pick.depth_id, pick.depth_id),
                f"{side}_schedule_qb": names.get(pick.schedule_id, pick.schedule_id),
                f"{side}_final_injury_statuses": team in final_teams,
            }
        # The betting line is only a benchmark, never a model input.
        row |= {
            "away_moneyline": game.away_moneyline,
            "home_moneyline": game.home_moneyline,
            "spread_line": game.spread_line,
        }
        rows.append(row | details)
    return pd.DataFrame(rows)


def append_to_log(path, rows):
    """Add rows to the end of the log. Nothing already there is touched."""
    is_new = not path.exists()
    if not is_new:
        columns = list(pd.read_csv(path, nrows=0).columns)
        if columns != list(rows.columns):
            raise LiveDataError("The log has different columns from the new rows.")
    path.parent.mkdir(exist_ok=True)
    rows.to_csv(path, mode="a", header=is_new, index=False)


def predictions_that_count(log):
    """Return the last prediction logged before kickoff for each game."""
    logged = pd.to_datetime(log["logged_at_utc"], utc=True)
    before = log[logged < pd.to_datetime(log["kickoff_utc"], utc=True)]
    return before.groupby("game_id", sort=False).tail(1).reset_index(drop=True)


def standard_team_codes(table):
    return table.assign(team=table["team"].replace(MOVED_TEAMS))
