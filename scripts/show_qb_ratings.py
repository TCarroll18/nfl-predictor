"""Show the best and worst rated QBs entering the 2022 season.

For display only: it makes no predictions and chooses no settings.
Run from the project folder: python -m scripts.show_qb_ratings
"""

from src.data import load_games
from src.qb import (
    FIRST_HISTORY_SEASON,
    QbSettings,
    find_starting_value,
    list_starts,
    load_qb_plays,
    rating_from_history,
    run_qb_ratings,
    summarize_qb_games,
)

MINIMUM_STARTS = 16

# Example values for display, NOT tuned. Step 3 chooses the real settings.
EXAMPLE_SETTINGS = QbSettings(
    prior_dropbacks=300, half_life_games=32, team_update_weight=0.06
)


def rank_qbs(games, qb_games, eligible_ids):
    """Rate QBs after the last of `games`, best first."""
    starting_value = find_starting_value(games, qb_games)
    _, histories = run_qb_ratings(games, qb_games, starting_value, EXAMPLE_SETTINGS)

    starts = list_starts(games)
    table = starts.groupby("qb_id").agg(
        name=("qb_name", "last"), starts=("qb_name", "size")
    )
    is_eligible = table.index.isin(eligible_ids) & (table["starts"] >= MINIMUM_STARTS)
    table = table[is_eligible].copy()
    table["rating"] = [
        rating_from_history(histories.get(qb_id, (0, 0)), starting_value, EXAMPLE_SETTINGS)
        for qb_id in table.index
    ]
    return table.sort_values("rating", ascending=False).reset_index(drop=True)


def print_lists(table):
    """Print the 10 highest and 10 lowest rated QBs."""
    table.index = table.index + 1
    print(f"{len(table)} QBs qualify. Ratings are EPA per dropback above average.")
    print("\n10 highest:")
    print(table.head(10).round(3).to_string())
    print("\n10 lowest (the last one is the lowest):")
    print(table.tail(10).round(3).to_string())


def main():
    games = load_games(list(range(FIRST_HISTORY_SEASON, 2023)))
    # Ratings use games through 2021. The 2022 games are only used to see who
    # was still playing, so retired QBs aren't listed.
    past_games = games[games["season"] <= 2021]
    eligible_ids = list_starts(games[games["season"] == 2022])["qb_id"].unique()
    qb_games = summarize_qb_games(load_qb_plays(range(FIRST_HISTORY_SEASON, 2022)))

    print("QB ratings entering 2022")
    print_lists(rank_qbs(past_games, qb_games, eligible_ids))


if __name__ == "__main__":
    main()
