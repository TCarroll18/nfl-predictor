"""Stage 12: download the rain forecasts for past outdoor games, 2006-2022.

Each is the same forecast that stage 9 used for wind, so it was public before kickoff. No
results are loaded, and nothing from 2023 on.

Run once from the project folder: python -m scripts.save_past_rain
"""

from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import nflreadpy as nfl
import pandas as pd

from scripts.run_stage9 import FORECASTS as WINDS
from src.data import clean_games
from src.forecasts import download_forecast, rain_during_game, wind_during_game
from src.live import add_utc_kickoff, format_utc

PAST_RAIN = Path("outputs/stage12_forecasts.csv")
LAST_SEASON = 2022


def get_rain(game):
    rows = download_forecast(game["airport"], pd.Timestamp(game["issued_utc"]))
    wind = wind_during_game(rows, game["kickoff_utc"])
    if (wind[1] if wind else None) != (None if pd.isna(game["wind_knots"]) else game["wind_knots"]):
        raise ValueError(f"The wind for {game['game_id']} isn't the one stage 9 used.")
    rain = rain_during_game(rows, game["kickoff_utc"]) or {}
    ends = rain.get("period_ends_utc")
    return {
        "game_id": game["game_id"],
        "issued_utc": game["issued_utc"],
        "period_ends_utc": format_utc(ends) if ends is not None else None,
        **{name: rain.get(name) for name in ["chance", "least_inches", "kind", "temperature"]},
    }


def main():
    winds = pd.read_csv(WINDS)
    winds = winds[winds["game_id"].str[:4].astype(int) <= LAST_SEASON]
    seasons = sorted(winds["game_id"].str[:4].astype(int).unique())
    games = add_utc_kickoff(clean_games(nfl.load_schedules(seasons).to_pandas()))
    winds = winds.merge(games[["game_id", "kickoff_utc"]], on="game_id", validate="1:1")
    with ThreadPoolExecutor(8) as pool:
        table = pd.DataFrame(pool.map(get_rain, winds.to_dict("records")))
    table.to_csv(PAST_RAIN, index=False)
    print(f"Saved {len(table)} forecasts. Missing: {table['chance'].isna().sum()}.")


if __name__ == "__main__":
    main()
