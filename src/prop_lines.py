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
MARGIN = pd.Timedelta(minutes=5)  # leaves time to save before kickoff
RECENTLY = pd.Timedelta(hours=2)
# Early games are saved by the 11:30 AM run, because the 12:20 PM one could be late.
EARLY_GAMES = (time(12, 30), time(14, 0))
EARLY_FROM, OTHERS_FROM = time(11, 0), time(12, 0)

SUFFIXES = {"jr", "sr", "ii", "iii", "iv", "v"}


# --- Choosing the games -----------------------------------------------------


def is_early(kickoff):
    first, last = EARLY_GAMES
    return first <= kickoff.tz_convert(EASTERN).time() <= last


def is_due(kickoff, last_saved, now):
    """Return whether to save this game's lines now.

    This looks at the time and at what is already saved, not at which run it is, so
    a late or skipped run can't leave out a game or pay for one twice.
    """
    if not now + MARGIN < kickoff <= now + WINDOW:
        return False
    local = now.tz_convert(EASTERN)
    if is_early(kickoff):
        today = local.date()
        if kickoff.tz_convert(EASTERN).date() != today or local.time() < EARLY_FROM:
            return False
        return last_saved is None or last_saved.tz_convert(EASTERN).date() != today
    if local.time() < OTHERS_FROM:
        return False
    return last_saved is None or now - last_saved >= RECENTLY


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
