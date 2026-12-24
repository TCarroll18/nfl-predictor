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
RECENTLY = pd.Timedelta(hours=2)
# Early games are saved by the 11:30 AM run, because the 12:20 PM one could be late, and
# by the 6:07 PM run the evening before.
EARLY_GAMES = (time(12, 30), time(14, 0))
EARLY_FROM, OTHERS_FROM, EVENING_FROM = time(11, 0), time(12, 0), time(17, 0)

# The kinds of save, most important first. If credits run short, the last goes first.
ONE, EVENING, UPDATE = KINDS = ["one save", "evening before", "update"]

SUFFIXES = {"jr", "sr", "ii", "iii", "iv", "v"}


# --- Choosing the games -----------------------------------------------------


def is_early(kickoff):
    first, last = EARLY_GAMES
    return first <= kickoff.tz_convert(EASTERN).time() <= last


def find_save(kickoff, last_saved, now):
    """Return which kind of save this game needs now, or None.

    ONE is the save every game should get. For early games that is the one on the day.
    EVENING is an extra one the evening before an early game, and UPDATE a later one the
    same day for the others. This looks at the time and at what is already saved, not at
    which run it is, so a late or skipped run can't leave out a game or pay twice.
    """
    if not now + MARGIN < kickoff:
        return None
    local = now.tz_convert(EASTERN)
    if is_early(kickoff):
        days = (kickoff.tz_convert(EASTERN).date() - local.date()).days
        if days == 1 and local.time() >= EVENING_FROM and not has_save(kickoff, last_saved):
            return EVENING
        if days != 0 or local.time() < EARLY_FROM or saved_on_the_day(kickoff, last_saved):
            return None
        return ONE
    if kickoff > now + WINDOW or local.time() < OTHERS_FROM:
        return None
    if not has_save(kickoff, last_saved):
        return ONE
    return UPDATE if now - last_saved >= RECENTLY else None


def has_save(kickoff, last_saved):
    """Whether any save counts for this kickoff. An old one is from before it was moved."""
    return last_saved is not None and kickoff - last_saved < SAVES_COUNT_FOR


def saved_on_the_day(kickoff, last_saved):
    if last_saved is None:
        return False
    return last_saved.tz_convert(EASTERN).date() == kickoff.tz_convert(EASTERN).date()


# --- The budget -------------------------------------------------------------


def planned_time(kickoff, kind):
    """When a game's ONE save, or its EVENING one, can first happen."""
    local = kickoff.tz_convert(EASTERN)
    before = local - pd.Timedelta(days=1)
    if kind == EVENING:
        return at(before, EVENING_FROM)
    if is_early(kickoff):
        return at(local, EARLY_FROM)
    noon = at(local, OTHERS_FROM)
    # A morning game's only chance is the afternoon or evening before.
    return noon if noon + MARGIN < kickoff else max(at(before, OTHERS_FROM), kickoff - WINDOW)


def at(day, clock):
    return pd.Timestamp.combine(day.date(), clock).tz_localize(EASTERN).tz_convert("UTC")


def credits_to_reserve(kind, kickoffs, saved, now):
    """Return the credits to leave for more important saves later this month.

    `kickoffs` maps every game to its kickoff. The order is: a game's only save, then
    evening-before saves, then updates. A game's own later save counts too.
    """
    month_end = (now.normalize() + pd.offsets.MonthBegin(1)).normalize()
    count = 0
    for game, kickoff in kickoffs.items():
        last = saved.get(game)
        if kickoff <= now + MARGIN:
            continue
        needs_one = not has_save(kickoff, last)
        if is_early(kickoff) and kind != ONE:
            needs_one = not saved_on_the_day(kickoff, last)
        count += needs_one and planned_time(kickoff, ONE) < month_end
        if kind == UPDATE and is_early(kickoff) and not has_save(kickoff, last):
            start = planned_time(kickoff, EVENING)
            still_to_come = now.tz_convert(EASTERN).date() < kickoff.tz_convert(EASTERN).date()
            count += still_to_come and start < month_end
    return COST * count


def can_afford(kind, game, kickoffs, saved, used, now):
    """Whether to pay for this save. A game's only save never waits for anything."""
    if kind == ONE and not has_save(kickoffs[game], saved.get(game)):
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
    if now >= game["kickoff_utc"]:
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
