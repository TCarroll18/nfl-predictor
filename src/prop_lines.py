"""Prop lines from sportsbooks, saved before kickoff.

They come from The Odds API. Its terms ban sharing the data as raw files, so lines
are saved in a private repo and never printed. They are only a benchmark: no
projection uses them.
"""

import re
import unicodedata
from datetime import time

import pandas as pd
import requests

from src.live import LiveDataError, format_utc
from src.status import clock

URL = "https://api.the-odds-api.com/v4/sports/americanfootball_nfl"
MARKETS = {
    "player_rush_yds": "rushing_yards",
    "player_reception_yds": "receiving_yards",
    "player_receptions": "receptions",
    "player_pass_yds": "passing_yards",
}
COST = len(MARKETS)  # credits for one game: one for each market
MOST_CREDITS = 450  # stop here each month. The free plan allows 500.

EASTERN = "America/New_York"
WINDOW = pd.Timedelta(hours=18)
SAVES_COUNT_FOR = pd.Timedelta(hours=36)
MARGIN = pd.Timedelta(minutes=5)  # leaves time to save before kickoff
# Every game gets two saves: an early one the evening before, and a late one near kickoff.
# When the late one can happen, by kickoff time. Runs can start up to an hour late, so each
# time leaves room for that.
MORNING_ENDS = time(12, 30)  # a game before this, such as in London, is only saved the day before
LATE_FROM = [  # (kickoffs up to, late save from)
    # The noon run. For 1:00 PM games, inactive players are announced around 11:30 AM.
    (time(15, 30), time(12, 0)),
    (time(18, 45), time(14, 0)),  # the 2:47 PM run, on Saturdays and Sundays
    (time(23, 59), time(17, 0)),  # the 6:07 PM run
]
# Games before this were saved by the old rules, so their late line is never called missing.
TWO_SAVES_FROM = pd.Timestamp("2026-12-31", tz=EASTERN)
AFTERNOON_RUN_DAYS = (5, 6)  # Saturday and Sunday. On other days, use the noon run instead
FIRST_SAVE = time(11, 0)  # nothing is saved earlier in the day
NOON, EVENING_FROM = time(12, 0), time(17, 0)

# The kinds of save, most important first. If credits run short, the early ones go first.
LATE, EARLY = KINDS = ["late save", "early save"]

SUFFIXES = {"jr", "sr", "ii", "iii", "iv", "v"}


# --- Choosing the games -----------------------------------------------------


def late_start(kickoff):
    """When a game's late save can first happen."""
    local = kickoff.tz_convert(EASTERN)
    if local.time() < MORNING_ENDS:
        return max(at(local - pd.Timedelta(days=1), NOON), kickoff - WINDOW)
    start = next(start for last, start in LATE_FROM if local.time() <= last)
    if start == time(14, 0) and local.day_of_week not in AFTERNOON_RUN_DAYS:
        start = NOON
    return at(local, start)


def find_save(kickoff, last_saved, now):
    """Return which kind of save this game needs now, or None.

    This looks at the time and at what is already saved, not at which run it is, so a late or
    skipped run can't leave out a game or pay twice. A Thursday game has no run the evening
    before, so its early save is at noon that day. So is one that the evening run missed.
    """
    local, day = now.tz_convert(EASTERN), kickoff.tz_convert(EASTERN)
    if not now + MARGIN < kickoff or local.time() < FIRST_SAVE:
        return None
    if now >= late_start(kickoff):
        return None if has_late_save(kickoff, last_saved) else LATE
    if has_save(kickoff, last_saved):
        return None
    if day.time() < MORNING_ENDS:
        return None
    days = (day.date() - local.date()).days
    is_time = local.time() >= (EVENING_FROM if days == 1 else NOON)
    return EARLY if days in (0, 1) and is_time else None


def has_save(kickoff, last_saved):
    """Whether any save counts for this kickoff. An old one is from before it was moved."""
    return last_saved is not None and kickoff - last_saved < SAVES_COUNT_FOR


def has_late_save(kickoff, last_saved):
    return last_saved is not None and last_saved >= late_start(kickoff)


def late_is_missing(kickoff, last_saved, now):
    """Whether it's too late for this game's late save, and it never happened."""
    is_over = now + MARGIN >= kickoff >= TWO_SAVES_FROM
    return is_over and not has_late_save(kickoff, last_saved)


def describe_save(kickoff, last_saved, now):
    """Say when a game's prop lines were saved, so an early line isn't taken for a current one."""
    if last_saved is None:
        return ""
    local = last_saved.tz_convert(EASTERN)
    when = f"{local:%a} {clock(local)}"
    if late_is_missing(kickoff, last_saved, now):
        return f"Late lines are missing. These are early lines, saved {when}."
    if kickoff < TWO_SAVES_FROM or has_late_save(kickoff, last_saved):
        return f"Lines saved {when}."
    return f"Early lines, saved {when}. They may have moved since."


# --- The budget -------------------------------------------------------------


def at(day, clock):
    return pd.Timestamp.combine(day.date(), clock).tz_localize(EASTERN).tz_convert("UTC")


def credits_to_reserve(kind, kickoffs, saved, now):
    """Return the credits to leave for more important saves later this month.

    `kickoffs` maps every game to its kickoff. An early save leaves enough for every game's late
    one, its own too. A late save leaves enough for games that have nothing saved yet.
    """
    month_end = (now.normalize() + pd.offsets.MonthBegin(1)).normalize()
    is_done = has_late_save if kind == EARLY else has_save
    count = sum(
        kickoff > now + MARGIN
        and not is_done(kickoff, saved.get(game))
        and late_start(kickoff) < month_end
        for game, kickoff in kickoffs.items()
    )
    return COST * count


def can_afford(kind, game, kickoffs, saved, used, now):
    """Whether to pay for this save. A game's only late save never waits for anything."""
    if kind == LATE and not has_save(kickoffs[game], saved.get(game)):
        return used + COST <= MOST_CREDITS
    return used + COST + credits_to_reserve(kind, kickoffs, saved, now) <= MOST_CREDITS


def last_saves(log):
    """Return {game: when its lines were last saved}."""
    times = pd.to_datetime(log["saved_at_utc"], utc=True)
    return times.groupby(log["game_id"]).max().to_dict()


def find_missed(games, saved, now):
    """Return games that kicked off in the last day with no saved line."""
    if not saved:
        return []  # nothing has ever been saved, so nothing was missed
    kickoff = games["kickoff_utc"]
    recent = games[
        (kickoff <= now + MARGIN)
        & (kickoff > now - pd.Timedelta(days=1))
        & (kickoff > min(saved.values()))
    ]
    return [game for game in recent["game_id"] if game not in saved]


def find_missing_late(games, saved, now):
    """Return games that kicked off in the last day with an early line but no late one."""
    return [
        game.game_id
        for game in games.itertuples()
        if game.kickoff_utc > now - pd.Timedelta(days=1)
        and has_save(game.kickoff_utc, saved.get(game.game_id))
        and late_is_missing(game.kickoff_utc, saved[game.game_id], now)
    ]


# --- Downloading ------------------------------------------------------------


def ask(path, key, **options):
    """Return (the answer, credits used this month).

    Errors never include the web address, because the key is part of it.
    """
    problem = None
    try:
        answer = requests.get(f"{URL}/{path}", params={"apiKey": key, **options}, timeout=20)
    except requests.RequestException as error:
        problem = f"The Odds API couldn't be reached ({type(error).__name__})"
    if problem:  # raised out here, so the original error isn't attached to it
        raise LiveDataError(problem)
    if answer.status_code != 200:
        code = re.search(r'"error_code":\s*"([A-Z_]+)"', answer.text)
        reason = f", {code[1]}" if code else ""
        raise LiveDataError(f"The Odds API answered {answer.status_code}{reason}")
    used = answer.headers.get("x-requests-used")
    if used is None:
        raise LiveDataError("The Odds API didn't say how many credits are used")
    return answer.json(), int(float(used))


def find_events(events, games, team_names):
    """Return {game_id: the API's id}, matched by both teams and the day."""
    found = {}
    for game in games.to_dict("records"):
        teams = (team_names[game["away_team"]], team_names[game["home_team"]])
        for event in events:
            gap = abs(pd.Timestamp(event["commence_time"]) - game["kickoff_utc"])
            if (event["away_team"], event["home_team"]) == teams and gap < pd.Timedelta(days=1):
                found[game["game_id"]] = event["id"]
    return found


# --- Players ----------------------------------------------------------------


def simplify(name):
    """Make different spellings of a name the same: "Amon-Ra St. Brown Jr."."""
    text = unicodedata.normalize("NFKD", name).encode("ascii", "ignore").decode().lower()
    words = re.sub(r"[^a-z ]", "", text.replace("-", " ")).split()
    while len(words) > 2 and words[-1] in SUFFIXES:
        words.pop()
    return "".join(words)


def list_names(roster, teams):
    """Return {simplified name: {(player ID, team)}} for the two teams."""
    names = {}
    for row in roster[roster["team"].isin(teams)].dropna(subset=["gsis_id"]).itertuples():
        for first in {row.first_name, row.football_name}:
            if isinstance(first, str):
                name = simplify(f"{first} {row.last_name}")
                names.setdefault(name, set()).add((row.gsis_id, row.team))
        names.setdefault(simplify(row.full_name), set()).add((row.gsis_id, row.team))
    return names


def match_player(name, names):
    """Return (player ID, team), or two blanks unless exactly one player fits."""
    found = names.get(simplify(name), set())
    return next(iter(found)) if len(found) == 1 else ("", "")


# --- Rows -------------------------------------------------------------------


def make_rows(answer, game, names, now):
    """Return one row for each book, market, player and line."""
    # The API's own start time counts too, in case a game was moved up.
    starts = pd.Timestamp(answer.get("commence_time") or game["kickoff_utc"])
    if now >= min(starts, game["kickoff_utc"]):
        return []
    rows = {}
    for book in answer.get("bookmakers", []):
        for market in book["markets"]:
            if market["key"] not in MARKETS:
                continue
            for side in market["outcomes"]:
                if side["name"] not in ("Over", "Under") or side.get("point") is None:
                    continue
                key = (book["key"], market["key"], side["description"], side["point"])
                if key not in rows:
                    player_id, team = match_player(side["description"], names)
                    rows[key] = {
                        "saved_at_utc": format_utc(now),
                        "kickoff_utc": format_utc(game["kickoff_utc"]),
                        "game_id": game["game_id"],
                        "season": game["season"],
                        "week": game["week"],
                        "book": book["key"],
                        "market": MARKETS[market["key"]],
                        "player": side["description"],
                        "player_id": player_id,
                        "team": team,
                        "matched": bool(player_id),
                        "line": side["point"],
                        "over_price": None,
                        "under_price": None,
                        "book_updated_utc": market.get("last_update"),
                    }
                rows[key][f"{side['name'].lower()}_price"] = side["price"]
    return list(rows.values())
