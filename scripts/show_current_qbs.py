"""Show the best and worst rated QBs right now, in the 2026 season.

For display only. It makes no predictions, scores nothing, and must never be
used to choose settings, because 2023-2026 are the test seasons.
Run from the project folder: python -m scripts.show_current_qbs
"""

import nflreadpy as nfl

from scripts.show_qb_ratings import print_lists, rank_qbs
from src.data import SEASONS, load_games
from src.qb import FIRST_HISTORY_SEASON, list_starts, load_qb_plays, summarize_qb_games

CURRENT_SEASON = SEASONS[-1]


def last_completed_week(season):
    """Return the latest week before the first week with an unplayed game."""
    schedule = nfl.load_schedules([season]).to_pandas()
    unplayed = schedule[schedule["home_score"].isna()]
    if unplayed.empty:
        return int(schedule["week"].max())
    return int(unplayed["week"].min()) - 1


def main():
    week = last_completed_week(CURRENT_SEASON)
    games = load_games(list(range(FIRST_HISTORY_SEASON, CURRENT_SEASON + 1)))
    is_later = (games["season"] == CURRENT_SEASON) & (games["week"] > week)
    games = games[~is_later]

    this_season = games[games["season"] == CURRENT_SEASON]
    eligible_ids = list_starts(this_season)["qb_id"].unique()
    qb_games = summarize_qb_games(
        load_qb_plays(range(FIRST_HISTORY_SEASON, CURRENT_SEASON + 1))
    )

    print(f"QB ratings through week {week} of {CURRENT_SEASON}")
    print(f"Last game: {games['kickoff'].max().date()}")
    print_lists(rank_qbs(games, qb_games, eligible_ids))


if __name__ == "__main__":
    main()
