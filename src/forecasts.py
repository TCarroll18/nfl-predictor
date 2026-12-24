"""Wind forecasts that were public before kickoff.

They come from the free archive at Iowa State University, which keeps the US
National Weather Service's airport forecasts (GFS MOS) with the time each was
issued. Past and upcoming games use the same source and the same rule.

These forecasts are only for the stage 9 signals. No model uses them.
"""

import time
from pathlib import Path

import pandas as pd
import requests

FORECAST_LOG = Path("predictions/forecast_log.csv")
URL = "https://mesonet.agron.iastate.edu/api/1/mos.json"

# Forecasts are issued at midnight and noon UTC, and take about 5 hours to come out.
# Using one from at least 8 hours before kickoff means it was always public in time.
ISSUED_EVERY = pd.Timedelta(hours=12)
ISSUED_BEFORE = pd.Timedelta(hours=8)
MIDDLE_OF_GAME = pd.Timedelta(minutes=90)
STEP = pd.Timedelta(hours=3)  # each forecast has a value every 3 hours

WAITS = (5, 15, 30)  # seconds to wait before each new try

# The nearest airport with forecasts for the whole period since 2006, by distance.
AIRPORTS = {
    "BAL00": "KBWI", "BOS00": "KOWD", "BUF00": "KBUF", "CAR00": "KCLT",
    "CHI98": "KMDW", "CIN00": "KLUK", "CLE00": "KBKL", "DAL99": "KDAL",
    "DEN00": "KBKF", "GNB00": "KGRB", "JAX00": "KNIP", "KAN00": "KMKC",
    "LAX97": "KHHR", "LAX99": "KCQT", "MIA00": "KHWO", "MIN98": "KMSP",
    "NAS00": "KBNA", "NYC00": "KTEB", "NYC01": "KTEB", "OAK00": "KOAK",
    "PHI00": "KPHL", "PIT00": "KAGC", "SDG00": "KMYF", "SEA00": "KBFI",
    "SFO00": "KSFO", "SFO01": "KSJC", "TAM00": "KTPA", "WAS00": "KADW",
}  # fmt: skip


def find_airport(game):
    """Return the airport for an outdoor game in the US, or None.

    Stadiums with a roof that opens don't count, because nobody knows before
    kickoff whether it will be open. The schedule once lists a London game under
    a US stadium's code, so check the name too.
    """
    if game["roof"] != "outdoors" or "Tottenham" in str(game["stadium"]):
        return None
    return AIRPORTS.get(game["stadium_id"])


def issue_time(kickoff):
    """The last midnight or noon UTC that is at least 8 hours before kickoff."""
    return (kickoff - ISSUED_BEFORE).floor(ISSUED_EVERY)


def download_forecast(airport, issued, waits=None):
    """Return the forecast's rows, or an empty list if the archive doesn't have it.

    If the archive can't be reached, wait and try again, up to three times. Each wait is
    taken off the `waits` list, so games that share a list also share its three tries.
    """
    waits = list(WAITS) if waits is None else waits
    while True:
        try:
            return try_download(airport, issued)
        except requests.RequestException:
            if not waits:
                raise
            time.sleep(waits.pop(0))


def try_download(airport, issued):
    answer = requests.get(
        URL,
        params={"station": airport, "model": "GFS", "runtime": f"{issued:%Y-%m-%dT%H:%MZ}"},
        timeout=15,
    )
    if answer.status_code == 404:  # how the archive says it has no such forecast
        return []
    answer.raise_for_status()
    return answer.json()["data"]


def wind_during_game(rows, kickoff):
    """Return (time, knots) for the value nearest the middle of the game, or None.

    When two times are equally near, use the earlier one.
    """
    middle = kickoff + MIDDLE_OF_GAME
    values = [
        (abs(moment - middle), moment, row["wsp"])
        for row in rows
        if row["wsp"] is not None and row["wsp"] < 99  # 99 means missing
        for moment in [pd.Timestamp(row["ftime"], tz="UTC")]
    ]
    if not values:
        return None
    gap, moment, knots = min(values)
    return None if gap > STEP / 2 else (moment, int(knots))
