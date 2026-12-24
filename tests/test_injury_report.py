"""Tests for the injury report on the game cards. They use made-up players."""

import pandas as pd
import pytest

from src.cards import draw_card
from src.details import find_first_out, list_missing, missing_points
from src.live import load_settings
from src.picks import picks_for_week
from tests.test_picks import BEFORE, NOW, PARTS, TEAMS, make_picks, make_row

FINISHED = pd.DataFrame(
    {"game_id": ["g8", "g9"], "season": 2026, "week": [14, 15], "home_team": "BEE",
     "away_team": "ANT"}
)  # fmt: skip
SHARES = {"star": 0.9, "back": 0.44, "deep": 0.1, "doubt": 0.8}
PEOPLE = {player: (player.title(), "RB") for player in SHARES}
SNAPS = pd.DataFrame(
    [
        {"game_id": game, "team": "BEE", "player_id": player, "share": share}
        for game in ["g8", "g9"]
        for player, share in SHARES.items()
    ]
)
LOGGED = "2026-12-24T17:00:00Z"


def find(statuses, reports=None, **options):
    options = {"logged_at": LOGGED} | options
    found = list_missing("BEE", FINISHED, SNAPS, statuses, reports or {}, PEOPLE, 16, **options)
    return {player["name"]: player for player in found}


def test_players_under_half_the_snaps_are_listed_but_not_counted():
    found = find({"star": 1.0, "back": 1.0, "deep": 1.0, "doubt": 0.3}, {"doubt": "Questionable"})
    assert {name: player["counted"] for name, player in found.items()} == {
        "Star": 1.0, "Doubt": 0.3, "Back": 0.0,
    }  # fmt: skip
    assert found["Doubt"]["first_out_at_utc"] is None  # Questionable isn't out


def test_new_means_not_out_for_the_last_game():
    found = find({"star": 1.0, "back": 1.0}, last_statuses={"star": 1.0, "back": 0.0})
    assert found["Star"]["first_out_at_utc"] is None
    assert found["Back"]["first_out_at_utc"] == LOGGED


@pytest.mark.parametrize(
    "earlier, expected",
    [
        ([], LOGGED),
        ([{"name": "Star", "status": "Out", "first_out_at_utc": "earlier"}], "earlier"),
        # Saved before this was recorded, so it isn't known.
        ([{"name": "Star", "status": "On a reserve list"}], None),
        # He was only in doubt before, so being out is new.
        ([{"name": "Star", "status": "Questionable"}], LOGGED),
    ],
)
def test_a_later_update_keeps_the_first_time(earlier, expected):
    assert find_first_out("Star", False, earlier, LOGGED) == expected


def test_each_teams_points_add_up_to_the_spread():
    settings = load_settings()
    game = {"home_team": "BEE", "away_team": "ANT", "home_missing_change": 0.10,
            "away_missing_change": -0.05}  # fmt: skip
    points = missing_points(game, settings)
    assert points["BEE"] < 0 < points["ANT"]  # missing more than usual costs points
    values = settings["chosen"]["inputs"]["missing_regulars"]
    log_odds = 0.15 / values["typical_change"] * values["weight"]
    margin = log_odds * settings["points_per_log_odds"]
    assert points["BEE"] - points["ANT"] == pytest.approx(margin, abs=0.011)


def make_player(name, **changes):
    return {"name": name, "position": "RB", "status": "Out", "usual_share": 0.9, "counted": 1.0,
            "last_season": 2026, "last_week": 15, "first_out_at_utc": None} | changes  # fmt: skip


def draw(players, **changes):
    row = make_row()
    saved = {"logged_at_utc": BEFORE, "log_odds_parts": PARTS,
             "missing": {row["home_team"]: players, row["away_team"]: []}} | changes  # fmt: skip
    return draw_card(make_picks(row, details={"g1": saved})[0])


def test_the_new_mark_lasts_24_hours_and_comes_first():
    hours_ago = lambda hours: (NOW - pd.Timedelta(hours=hours)).isoformat()  # noqa: E731
    card = draw([
        make_player("Old", first_out_at_utc=hours_ago(25)),
        make_player("Fresh", first_out_at_utc=hours_ago(23), counted=0.0),
    ])  # fmt: skip
    assert "Injury report (1 newly out)" in card and card.count("New</span>") == 1
    assert card.index("Fresh") < card.index("Old")
    assert "Not counted: he plays under half the snaps" in card


def test_points_and_update_times_are_shown():
    row = make_row()
    card = draw(
        [make_player("Al")],
        missing_points={row["home_team"]: -0.64, row["away_team"]: 0.05},
        injury_updated_at_utc="2026-12-24T07:01:29Z",
        roster_updated_at_utc="2026-12-24T07:04:44Z",
    )
    assert "−0.6 points" in card and "almost none" in card and "+0" not in card
    assert "Injury reports updated Thu, Dec 24 at 2:01 AM ET" in card
    assert "Rosters updated Thu, Dec 24 at 2:04 AM ET" in card


def test_entries_saved_before_this_change_still_show():
    old = {k: v for k, v in make_player("Al").items() if k not in ["counted", "first_out_at_utc"]}
    card = draw([old, old | {"name": "Bo", "status": "Questionable"}])
    assert "Counted." in card and "Counted at 30%" in card
    assert "Effect on their spread" not in card and "newly out" not in card


def pick_after_update(before=0.418, now=0.445, margins=(-2.3147, -1.5462), **changes):
    """The home team's chance goes from `before` to `now` in two logged predictions."""
    later = "2026-12-24T17:00:00Z"
    log = pd.DataFrame([make_row(home_prob=before), make_row(home_prob=now, logged_at_utc=later, **changes)])
    scores = pd.DataFrame(
        {"game_id": "g1", "win_logged_at_utc": [BEFORE, later], "home_margin": margins}
    )
    return picks_for_week(log, 2026, 16, TEAMS, {}, {}, NOW, score_log=scores)[0]


def test_the_change_is_shown_for_each_team():
    pick = pick_after_update()
    start = "Since Wed 2:00 PM ET: "
    assert pick.away.change == f"{start}win chance 58.2% → 55.5%, spread −2.3 → −1.5."
    assert pick.home.change == f"{start}win chance 41.8% → 44.5%, spread +2.3 → +1.5."
    assert pick_after_update(0.6, 0.6).home.change == f"{start}no change in win chance or spread."
    assert make_picks(make_row())[0].home.change == ""  # the first prediction


def test_a_prediction_after_kickoff_is_not_an_update():
    late = make_row(home_prob=0.1, logged_at_utc="2026-12-27T20:00:00Z")
    assert make_picks(make_row(), late)[0].home.change == ""


@pytest.mark.parametrize(
    "counted, new, explained", [(1.0, True, True), (1.0, False, False), (0.0, True, False)]
)
def test_a_small_effect_despite_new_absences_is_explained(counted, new, explained):
    first_out = LOGGED if new else None
    player = make_player("Al", counted=counted, first_out_at_utc=first_out)
    points = {make_row()["home_team"]: 0.05}
    logged_now = pd.Timestamp(LOGGED) + pd.Timedelta(hours=1)
    saved = {"logged_at_utc": BEFORE, "log_odds_parts": PARTS, "missing_points": points,
             "missing": {make_row()["home_team"]: [player]}}  # fmt: skip
    card = draw_card(make_picks(make_row(), details={"g1": saved}, now=logged_now)[0])
    assert ("This team was already missing players in recent games" in card) == explained


@pytest.mark.parametrize(
    "times, expected",
    [
        # The last one at least 24 hours before the newest, even if later ones exist.
        (["23T16:30", "23T17:00", "23T23:07", "24T16:30", "24T17:20"], "Wed 12:00 PM ET"),
        (["23T16:30", "23T17:20", "24T17:20"], "Wed 12:20 PM ET"),  # exactly 24 hours
        (["23T19:31", "23T21:15", "24T17:20"], "Wed 2:31 PM ET"),  # none, so the first
    ],
)
def test_the_change_covers_24_hours(times, expected):
    rows = [make_row(home_prob=0.5 + n / 100, logged_at_utc=f"2026-12-{time}:00Z")
            for n, time in enumerate(times)]  # fmt: skip
    assert make_picks(*rows)[0].home.change.startswith(f"Since {expected}: win chance")


def test_a_new_assumed_qb_is_mentioned_for_his_own_team():
    pick = pick_after_update(home_qb="Cy")
    assert pick.home.change.endswith("The assumed QB changed from Bo to Cy.")
    assert "QB" not in pick.away.change
    same_chance = pick_after_update(0.6, 0.6, home_qb="<b>Cy").home
    assert "no change in win chance or spread. The assumed QB changed" in same_chance.change
    row = [make_row(), make_row(home_qb="<b>Cy", logged_at_utc="2026-12-24T17:00:00Z")]
    saved = {"logged_at_utc": row[1]["logged_at_utc"], "log_odds_parts": PARTS, "missing": {}}
    card = draw_card(make_picks(*row, details={"g1": saved})[0])
    assert "changed from Bo to &lt;b&gt;Cy" in card and "not only injuries" in card
