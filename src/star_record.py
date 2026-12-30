"""Grade the star ratings, and draw them on the Track record page.

The last rating saved before kickoff counts, against the line it was made from. Nothing is chosen
here, and no rule changes because of it. The rules are in outputs/star_rules.md.
"""

import math

import pandas as pd

from src.live_props import EXPANDED
from src.prop_new import MEASURED
from src.prop_record import DID_NOT_PLAY, PLAYED, count_sides
from src.prop_record_cards import draw_sides
from src.star_cards import STRONG, name_level
from src.stars import OVER, TAGS, UNDER, last_ratings
from src.style import draw_panel

COLUMNS = ["game_id", "player", "market", "group", "status", "side", "stars", "stars_plain", "tags", "ours", "line",
           "actual", "result", "break_even", "chance", "skip"]  # fmt: skip


def grade_ratings(log, results, new_results):
    """Return a row for each rated prop whose player's stats are out. Skip has no side to grade."""
    rows = []
    for (game, player, market), rating in last_ratings(log).items():
        players = (new_results if market in MEASURED else results).get(game, {})
        if player not in players or not rating["side"] or pd.isna(rating["stars"]):
            continue
        numbers = players[player]
        actual = None if numbers is None else numbers[MEASURED.get(market, market)]
        result = ""
        if actual is not None:
            is_over = rating["side"] == OVER
            result = "push" if actual == rating["line"] else "win" if (actual > rating["line"]) == is_over else "loss"
        rows.append((game, rating["player"], market, rating["group"], DID_NOT_PLAY if actual is None else PLAYED,
                     rating["side"], rating["stars"], rating["stars_plain"], rating["tags"], rating["projection"],
                     rating["line"], actual, result, rating["break_even"], rating["chance"], rating["skip"]))  # fmt: skip
    table = pd.DataFrame(rows, columns=COLUMNS)
    return table.astype(dict.fromkeys(["stars", "stars_plain", "ours", "line", "actual", "break_even", "chance"], float))


def count_by_stars(rows, column="stars"):
    whole = rows[column].map(math.floor) if len(rows) else rows[column]
    return {name_level(stars): count_sides(rows[whole == stars]) for stars in [5, 4, 3, 2, 1]}


def summarize_stars(rows):
    """Everything the page shows. Props that weren't rated and expanded roles never join the main numbers."""
    rows = rows[rows["skip"] == ""]
    main, expanded = rows[rows["group"] != EXPANDED], rows[rows["group"] == EXPANDED]
    tags = main["tags"].str.split("|")
    return {
        "all": count_sides(main), "top": count_sides(main[main["stars"] >= STRONG]), "stars": count_by_stars(main), "plain": count_by_stars(main, "stars_plain"),
        "sides": {name: count_sides(main[main["side"] == side]) for name, side in [("Overs", OVER), ("Unders", UNDER)]},
        "tags": {tag: count_sides(main[tags.map(lambda found, tag=tag: tag in found).astype(bool)]) for tag in TAGS},
        "expanded": count_sides(expanded), "did_not_play": int((main["status"] == DID_NOT_PLAY).sum()),
    }  # fmt: skip


def draw_star_record(summary):
    return draw_panel(
        "<h4>By stars</h4>",
        draw_sides([("Top picks (4★ and 5★)", summary["top"]), *summary["stars"].items(), ("All rated props", summary["all"]),
                    ("Expanded role, counted separately", summary["expanded"])]),  # fmt: skip
        "<h4>Overs and unders</h4>",
        draw_sides(list(summary["sides"].items())),
        "<h4>By tag</h4>",
        draw_sides(list(summary["tags"].items())),
        "<h4>By stars, without the matchup half star</h4>",
        draw_sides(list(summary["plain"].items())),
        f'<p class="note">Left out: {summary["all"]["pushes"]} pushes and {summary["did_not_play"]} props whose player '
        "didn’t play. Half stars go with the whole star below. Break-even is the rate that covers the prices saved for our "
        "side. Flipped side means his range leans the other way from our projection. Ranges treat the players in one game as linked. With this many groups, one can look good or bad by luck.</p>",
    )  # fmt: skip
