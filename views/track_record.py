"""How the picks have done: live ones first, then the test on past seasons."""

import pandas as pd
import streamlit as st

from src.record import (
    FEW_GAMES,
    count_by_label,
    count_live,
    count_past,
    finished_live_picks,
)
from src.style import draw_panel, draw_table
from views.common import (
    FOLDER,
    load_log,
    load_scores_or_warn,
    read_json,
    show_last_updated,
)

log = load_log()
teams = read_json("outputs/teams.json")
scores = {}
for season in sorted(log["season"].unique()):
    scores |= load_scores_or_warn(int(season))

st.title("Track record")
show_last_updated()

# --- Live picks ---

st.subheader("Live picks, logged before kickoff")
finished = finished_live_picks(log, teams, scores, pd.Timestamp.now(tz="UTC"))
if not finished:
    first = pd.to_datetime(log["kickoff_utc"], utc=True).min().tz_convert("America/New_York")
    st.html(
        draw_panel(
            '<p class="big">No results yet</p>',
            f"<p>{log['game_id'].nunique()} picks are logged. The first game is on "
            f"{first:%A, %B} {first.day}, and results will show here once it ends.</p>",
        )
    )
else:
    live = count_live(finished)
    parts = [
        f'<p class="big">{live["right"]} right, {live["games"] - live["right"]} wrong</p>'
    ]
    if live["ties"]:
        parts.append(f"<p>Ties, which count for neither: {live['ties']}</p>")
    if live["market_games"]:
        parts.append(
            f"<p>In the {live['market_games']} games with a betting favorite, the "
            f"favorite won {live['market_right']} and the model was right in "
            f"{live['model_right_same_games']}.</p>"
        )
    if live["games"] < FEW_GAMES:
        parts.append(
            f'<p class="note">With fewer than {FEW_GAMES} games, this is mostly luck.</p>'
        )
    words = {"right": "✓ Right", "wrong": "✗ Wrong", "tie": "Tie"}
    rows = [
        (
            f"{pick.kickoff:%b} {pick.kickoff.day}",
            f"{pick.away.nick} {pick.score[0]}, {pick.home.nick} {pick.score[1]}",
            f"{pick.pick.nick} {pick.pick.chance}%",
            words[pick.result],
        )
        for pick in finished
    ]
    parts.append(draw_table(["Date", "Final score", "Pick", "Result"], rows, (0, 1, 2)))
    st.html(draw_panel(*parts))

# --- Past seasons ---

st.subheader("Test on past seasons, 2023 to 2026")
past = pd.read_csv(FOLDER / "outputs" / "stage5_test_predictions.csv")
total, seasons = count_past(past)
better = "more" if total["model"] > total["market"] else "less"
rows = [
    (row["season"], row["games"], f"{row['model']:.0%}", f"{row['market']:.0%}", f"{row['home']:.0%}")
    for row in seasons
]
rows.append(
    ("All", f"{total['games']:,}", f"{total['model']:.1%}", f"{total['market']:.1%}",
     f"{total['home']:.1%}")
)  # fmt: skip
st.html(
    draw_panel(
        f'<p class="big">{total["model"]:.0%} right</p>',
        f"<p>The model picked {total['right']:,} of {total['games']:,} winners. That is "
        f"better than always picking the home team, but slightly {better} often right "
        "than the betting favorite.</p>",
        draw_table(["Season", "Games", "Model", "Betting favorite", "Home team"], rows),
        '<p class="note">These weren’t live picks. The model learned from 2016 to 2022, '
        "then was tested on later games. Ties and neutral-site games are left out, and "
        "2026 runs through December 21.</p>",
    )
)

st.subheader("Does more confident mean more often right?")
bars = "".join(
    f'<div class="row"><div class="top"><span><strong>{row["label"]}</strong>, '
    f'{row["games"]} games</span><strong>{row["right"]:.0%} right</strong></div>'
    f'<div class="meter" aria-hidden="true"><span style="width:{row["right"]:.1%}"></span></div>'
    f'<p class="note">The model expected {row["expected"]:.0%}. Likely range: '
    f'{row["low"]:.0%} to {row["high"]:.0%}.</p></div>'
    for row in count_by_label(past)
)
st.html(draw_panel("<p>The same past games, grouped by the label each pick would get.</p>", bars))
