"""Put the saved ratings into plain numbers, for the Ratings page."""

from src.elo import STARTING_RATING, win_probability

DROPBACKS_PER_GAME = 35  # about what a starter has in one game
LITTLE_HISTORY = 100  # recent dropbacks
ENDINGS = {1: "st", 2: "nd", 3: "rd"}


def ordinal(number):
    if 10 <= number % 100 <= 20:
        return f"{number}th"
    return f"{number}{ENDINGS.get(number % 10, 'th')}"


def rank(values, high_is_best=True):
    """Return each key's place, 1 for the best."""
    ordered = sorted(values, key=values.get, reverse=high_is_best)
    return {key: place for place, key in enumerate(ordered, start=1)}


def rank_teams(ratings):
    """Teams from strongest to weakest."""
    teams = ratings["teams"]
    places = rank({code: team["elo"] for code, team in teams.items()})
    offense = rank({code: team["offense"] for code, team in teams.items()})
    # Defense is measured by what opponents gain, so lower is better.
    defense = rank({code: team["defense"] for code, team in teams.items()}, False)
    return [
        {
            "team": code,
            "place": place,
            # Chance of beating an average team, with nobody at home.
            "chance": win_probability(teams[code]["elo"] - STARTING_RATING),
            "offense": ordinal(offense[code]),
            "defense": ordinal(defense[code]),
        }
        for code, place in places.items()
    ]


def rank_qbs(ratings):
    """Expected starters, from highest rated to lowest."""
    qbs = ratings["qbs"]
    places = rank({code: qb["rating"] for code, qb in qbs.items()})
    return [
        {
            "team": code,
            "place": place,
            "name": qbs[code]["name"],
            "points": qbs[code]["rating"] * DROPBACKS_PER_GAME,
            "little_history": qbs[code]["recent_dropbacks"] < LITTLE_HISTORY,
        }
        for code, place in places.items()
    ]
