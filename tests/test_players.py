"""Tests for the missing-player inputs. They use made-up games."""

import pandas as pd
import pytest

from src.players import clean_snaps, combine_statuses, missing_shares, run_missing_players

# Two receivers, one of whom plays every snap.
LINEUP = {"star": ("receivers", 1.0), "backup": ("receivers", 0.25)}


def make_games(count=6):
    return pd.DataFrame(
        {
            "game_id": [f"g{number}" for number in range(count)],
            "season": 2016,
            "week": range(1, count + 1),
            "kickoff": pd.date_range("2016-09-11 13:00", periods=count, freq="7D"),
            "home_team": "A",
            "away_team": "B",
        }
    )


def make_snaps(games):
    """Team A uses the star and the backup. Team B always uses one receiver."""
    rows = []
    for game_id in games["game_id"]:
        rows.append((game_id, "A", "star", "receivers", 1.0))
        rows.append((game_id, "A", "backup", "receivers", 0.25))
        rows.append((game_id, "B", "other", "receivers", 1.0))
    return pd.DataFrame(rows, columns=["game_id", "team", "player_id", "group", "share"])


def make_statuses(games, star_out_weeks=()):
    statuses = {}
    for week in games["week"]:
        statuses[2016, week, "A"] = {"star": float(week in star_out_weeks), "backup": 0.0}
        statuses[2016, week, "B"] = {"other": 0.0}
    return statuses


def run(games, snaps, statuses):
    inputs = run_missing_players(games, snaps, statuses, window=8, regulars_only=False)
    return inputs["missing_groups_receivers"]


def test_no_data_leakage():
    """A game's snaps must not affect that game's inputs or earlier ones."""
    games = make_games()
    statuses = make_statuses(games, star_out_weeks=[3, 4])
    changed = make_snaps(games)
    changed.loc[(changed["game_id"] == "g2") & (changed["player_id"] == "backup"), "share"] = 1.0

    before = run(games, make_snaps(games), statuses)
    after = run(games, changed, statuses)
    assert list(before[:3]) == list(after[:3])
    assert before[3] != after[3]


def test_missing_share_uses_usual_playing_time():
    statuses = {"star": 1.0, "backup": 0.0}
    result = missing_shares([LINEUP, LINEUP], statuses, regulars_only=False)
    assert result["groups_receivers"] == pytest.approx(1.0 / 1.25)
    # The backup isn't a regular, so the star is all that counts.
    result = missing_shares([LINEUP], statuses, regulars_only=True)
    assert result["groups_receivers"] == 1.0


def test_an_absence_does_not_shrink_usual_playing_time():
    without_star = {"backup": ("receivers", 0.25)}
    result = missing_shares(
        [LINEUP, without_star, without_star], {"star": 1.0, "backup": 0.0}, False
    )
    assert result["groups_receivers"] == pytest.approx(1.0 / 1.25)


def test_players_who_left_the_team_do_not_count():
    result = missing_shares([LINEUP], {"backup": 0.0}, regulars_only=False)
    assert result["groups_receivers"] == 0


def test_long_absences_fade_and_returning_players_are_a_boost():
    games = make_games()
    change = run(games, make_snaps(games), make_statuses(games, [2, 3, 4, 5]))
    assert change[1] > change[2] > change[3] > change[4] > 0
    assert change[5] < 0  # the star is back


def test_statuses():
    games = make_games(count=1)
    rosters = pd.DataFrame(
        {
            "season": 2016,
            "week": 1,
            "team": "A",
            "gsis_id": ["active", "inactive", "reserve", "both", "cut", "late"],
            "status": ["ACT", "INA", "RES", "RES", "CUT", "ACT"],
        }
    )
    injuries = pd.DataFrame(
        {
            "season": 2016,
            "week": 1,
            "team": "A",
            "gsis_id": ["both", "late", "doubtful"],
            "report_status": ["Questionable", "Out", "Doubtful"],
            # The game kicks off at 13:00 Eastern, which is 17:00 UTC.
            "date_modified": pd.to_datetime(
                ["2016-09-09 20:00", "2016-09-11 17:30", "2016-09-09 20:00"], utc=True
            ),
        }
    )
    assert combine_statuses(rosters, injuries, games)[2016, 1, "A"] == {
        "active": 0.0,
        "inactive": 0.0,  # INA is only known near kickoff, so it's ignored
        "reserve": 1.0,
        "both": 0.30,  # the injury report overrides reserve status
        "late": 0.0,  # changed after kickoff, so it's ignored
        "doubtful": 1.0,
    }


def test_quarterbacks_and_kickers_are_left_out():
    snaps = pd.DataFrame(
        {
            "game_id": "g0",
            "team": "A",
            "player_id": ["qb", "kicker", "lineman", "corner"],
            "position": ["QB", "K", "C/G", "CB"],
            "offense_pct": [1.0, 0.0, 0.9, 0.0],
            "defense_pct": [0.0, 0.0, 0.0, 0.8],
        }
    )
    cleaned = clean_snaps(snaps)
    assert list(cleaned["player_id"]) == ["lineman", "corner"]
    assert list(cleaned["share"]) == [0.9, 0.8]
