"""Build model inputs from how many days each team has rested."""

BYE_REST_DAYS = 13  # a normal week is 7 days, so skipping one gives about 14


def add_rest_features(games):
    """Add the rest inputs. Both are the home team minus the away team."""
    # Every team is fresh in week 1, so nobody is coming off a bye.
    after_week_1 = games["week"] > 1
    home_bye = (games["home_rest"] >= BYE_REST_DAYS) & after_week_1
    away_bye = (games["away_rest"] >= BYE_REST_DAYS) & after_week_1
    return games.assign(
        rest_gap=games["home_rest"] - games["away_rest"],
        # 1 = only the home team had a bye, -1 = only the away team, 0 = equal
        bye_gap=home_bye.astype(int) - away_bye.astype(int),
    )
