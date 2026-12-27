"""Hand-set projections change what the Player props page shows, and nothing else."""

import pandas as pd
import pytest

from src.prop_cards import MARKET_NAMES, Prop, compare_with_line, draw_prop, filter_props
from src.prop_hand import COLUMNS, HAND_FILE, add_hand, read_hand
from tests.test_pages import open_page, page_text, props_folder  # noqa: F401


def make_prop(player, projection):
    return Prop(player, "SF", "WR", "receptions", projection, 1.8, 2.5, 5, False, "", game_id="g")


def make_table(**changes):
    row = {"season": 2026, "week": 16, "team": "SF", "player": "Al", "market": "receptions",
           "projection": 2.3, "reason": "Because <b>"} | changes  # fmt: skip
    return pd.DataFrame([row], columns=COLUMNS)


def test_a_hand_set_number_is_shown_beside_the_models():
    hand = read_hand(make_table(), 2026, 16)
    al, bo = make_prop("Al", 1.0), make_prop("Bo", 2.0)
    players = add_hand({"g": [bo, al]}, hand)["g"]
    assert [(p.player, p.shown, p.projection) for p in players] == [("Al", 2.3, 1.0), ("Bo", 2.0, 2.0)]
    html = draw_prop(players[0])
    assert '<strong class="number">2.3<' in html and "Set by hand. Model: 1.0" in html
    assert "Because &lt;b&gt;" in html and "the number we grade" in html
    assert "Set by hand" not in draw_prop(players[1])
    assert compare_with_line(players[0]) == ""
    assert [p.player for p in filter_props({"g": players}, "gap")] == ["Bo"]


@pytest.mark.parametrize(
    "change", [{"week": 15}, {"projection": "many"}, {"projection": -1}, {"reason": None}]
)
def test_other_weeks_and_mistakes_are_ignored(change):
    assert read_hand(make_table(**change), 2026, 16) == {}


def test_a_missing_or_wrong_file_changes_nothing():
    assert read_hand(None, 2026, 16) == {}
    assert read_hand(pd.DataFrame({"player": ["Al"]}), 2026, 16) == {}


def test_every_row_in_the_real_file_is_usable():
    table = pd.read_csv(HAND_FILE)
    used = sum(len(read_hand(table, *week)) for week in set(zip(table["season"], table["week"])))
    assert used == len(table) and set(table["market"]) <= set(MARKET_NAMES)


def test_the_page_shows_it_and_survives_a_damaged_file(props_folder, monkeypatch):  # noqa: F811
    log = pd.read_csv(props_folder / "predictions/props_log.csv").iloc[0]
    row = {"season": log["season"], "week": log["week"], "team": log["team"], "player": log["player"],
           "market": "rushing_yards", "projection": 93, "reason": "A test"}  # fmt: skip
    path = props_folder / HAND_FILE
    pd.DataFrame([row], columns=COLUMNS).to_csv(path, index=False)
    text = page_text(open_page("player_props", monkeypatch))
    assert ">93<" in text and "Set by hand. Model: 71" in text
    path.write_text('a,b\n"broken')
    app = open_page("player_props", monkeypatch)
    assert not app.exception and ">71<" in page_text(app)
