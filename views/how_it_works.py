"""How the model works and how well it was tested, including the technical parts."""

import altair as alt
import pandas as pd
import streamlit as st

from src.style import draw_panel, draw_table, one_line
from views.common import read_json
from views.layout import show_header

final = read_json("outputs/stage5_test_results.json")
market = read_json("outputs/stage6_results.json")
earlier = market["periods"]["2018-2022"]
later = market["periods"]["2023-2026"]
blend = market["blend"]

NAMES = {
    "Betting favorite": "Betting market",
    "Stage 4 challenger": "Injury-focused model",
    "Chosen: logistic, all inputs": "Main model (used for picks)",
    "Default: Elo + QB": "Simpler model",
    "Original Elo": "Results only (Elo)",
    "Always home": "Always the home team",
}
# Chart columns need plain names: Vega reads quotes and brackets as code.
CHANCE, ACTUAL = "predicted", "won"
CHANCE_TITLE = "Favorite's predicted chance (%)"
ACTUAL_TITLE = "How often the favorite won (%)"


def show_range(gap):
    text = f"{gap['gain']:+.4f} (95% range {gap['low']:+.4f} to {gap['high']:+.4f})"
    return text.replace("-", "−")


show_header("How it works")

st.subheader("What goes into a pick")
st.html(
    draw_panel(
        "<p>The model gives each team a chance of winning, using only what is known "
        "before kickoff. It never uses betting lines.</p><ul>"
        "<li><strong>Past results:</strong> a rating (Elo) that rises with wins and falls "
        "with losses. This matters most, and includes home advantage.</li>"
        "<li><strong>Quarterback:</strong> how this week’s starter compares with who the "
        "team has been playing.</li>"
        "<li><strong>Missing players:</strong> how much of the usual lineup is out.</li>"
        "<li><strong>Offense and defense:</strong> how much each play helped or hurt, "
        "called expected points added (EPA).</li>"
        "<li><strong>Running game:</strong> each team’s rushing against the other’s "
        "run defense.</li>"
        "<li><strong>Rest:</strong> days since each team last played.</li></ul>"
        "<p>A logistic regression weighs these seven inputs (offense and defense count "
        "separately). It was compared with three XGBoost models, which did worse.</p>"
        "<p>We also tested rating each missing player by how good he is. It didn’t beat the "
        "current model on 2018 to 2022, so we don’t use it.</p>",
    )
)

st.subheader("How it was tested")
st.html(
    draw_panel(
        "<ol><li>The model learned from the 2016 to 2022 seasons.</li>"
        "<li>Every choice was made on seasons before 2023.</li>"
        f"<li>It was then frozen and scored once on {final['games_scored']:,} games from "
        "2023 to December 21, 2026.</li></ol>"
        '<p class="note">It wasn’t a completely untouched test: two earlier, simpler '
        "models had already been scored on those seasons.</p>",
    )
)

st.subheader("Log loss: how good are the chances?")
scores = sorted(final["overall"].items(), key=lambda item: item[1]["log_loss"])
main_gain = final["main_comparison_chosen_vs_original_elo"]
st.html(
    draw_panel(
        "<p>Log loss scores the win chances, not only the picks. Being confident and wrong "
        "costs the most. <strong>Lower is better</strong>, and calling every game 50–50 "
        "scores 0.693.</p>",
        draw_table(
            ["2023 to 2026", "Log loss", "Winners picked"],
            [(NAMES[name], f"{s['log_loss']:.4f}", f"{s['accuracy']:.1%}") for name, s in scores],
        ),
        f"<p>The main model’s gain over results only was {show_range(main_gain)}. It was "
        "chosen before this test, so it stays the main model even though the "
        "injury-focused one scored almost the same.</p>",
    )
)

st.subheader("Calibration: does 70% mean 70%?")
points = pd.DataFrame(
    [
        {"Source": label, "Group": row["group"], "Games": row["games"],
         CHANCE: 100 * row["predicted"], "place": 100 * row["predicted"] + shift, ACTUAL: 100 * row["actual"],
         "low": 100 * row["low"], "high": 100 * row["high"]}
        for key, label, shift in [("model", "Model", -0.4), ("market", "Betting market", 0.4)]
        for row in later["calibration"][key]
    ]
)  # fmt: skip
source = alt.Color(
    "Source:N", sort=["Model", "Betting market"],
    scale=alt.Scale(domain=["Model", "Betting market"], range=["#338ced", "#e76624"]),
    legend=alt.Legend(orient="top", title=None),
)  # fmt: skip
y_scale = alt.Scale(domain=[45, 95], zero=False)
x = alt.X(f"{CHANCE}:Q", title=CHANCE_TITLE, scale=alt.Scale(domain=[50, 90]))
perfect = (
    alt.Chart(pd.DataFrame({CHANCE: [50, 90], ACTUAL: [50, 90]}))
    .mark_line(color="#808080", strokeWidth=1)
    .encode(x=x, y=alt.Y(f"{ACTUAL}:Q", title=ACTUAL_TITLE, scale=y_scale))
)
chart = alt.Chart(points).encode(
    x=alt.X("place:Q", title=CHANCE_TITLE, scale=alt.Scale(domain=[50, 90])), color=source
)
ranges = chart.mark_rule(strokeWidth=2).encode(
    y=alt.Y("low:Q", title=ACTUAL_TITLE, scale=y_scale), y2="high:Q"
)
dots = chart.mark_point(size=110, filled=True, opacity=1).encode(
    y=alt.Y(f"{ACTUAL}:Q", title=ACTUAL_TITLE, scale=y_scale),
    shape=alt.Shape("Source:N", sort=["Model", "Betting market"],
                    scale=alt.Scale(domain=["Model", "Betting market"], range=["circle", "square"])),
    tooltip=["Source", "Group", "Games", alt.Tooltip(CHANCE, title="Predicted (%)", format=".1f"),
             alt.Tooltip(ACTUAL, title="Won (%)", format=".1f")],
)  # fmt: skip
st.write(
    "If the chances are right, the marks sit on the gray line. The vertical lines "
    "show 95% ranges, and all of the model's reach the gray line. Marks are moved "
    "slightly sideways so they don't overlap."
)
st.altair_chart((perfect + ranges + dots).properties(height=380), width="stretch")
with st.expander("Show these numbers as a table"):
    st.html(
        draw_panel(
            draw_table(
                ["Source", "Favorite's chance", "Games", "Predicted", "Won"],
                [
                    (row["Source"], row["Group"].replace("-", "–"), row["Games"],
                     f"{row[CHANCE]:.1f}%", f"{row[ACTUAL]:.1f}%")
                    for row in points.to_dict("records")
                ],
                (0, 1),
            )  # fmt: skip
        )
    )

st.subheader("Compared with the betting market")
st.html(
    draw_panel(
        "<p>The market was the better forecaster in both periods, though the 2023 to 2026 "
        "gap could be chance.</p>",
        draw_table(
            ["Seasons", "Games", "Model log loss", "Market log loss"],
            [
                (one_line(name), f"{p['games']:,}", f"{p['model']['log_loss']:.4f}",
                 f"{p['market']['log_loss']:.4f}")
                for name, p in [("2018–2022", earlier), ("2023–2026", later)]
            ],
        ),  # fmt: skip
        f"<p>Mixing {blend['model_share']:.0%} model with {1 - blend['model_share']:.0%} market "
        "was the best blend on 2018 to 2022. On 2023 to 2026 its gain over the market alone was "
        f"{show_range(blend['gain_over_market_2023_2026'])}, which is effectively nothing.</p>"
        "<p><strong>This isn’t betting advice.</strong> Nothing here shows that anyone could "
        "make money betting.</p>",
    )
)

st.subheader("Margins, totals and scores")
tested = read_json("outputs/stage8_test_results.json")
LABELS = [("model", "Ours"), ("all_earlier", "Average of all earlier seasons"),
          ("recent_267", "Average of previous 267 games"), ("market", "Betting line")]  # fmt: skip
total_gains = tested["total"]["model_gain_over"]
if tested["total_beat_both_simple_averages"]:
    verdict = (
        "Our total beat both simple averages, but only slightly: its gain over all earlier "
        f"seasons was {total_gains['all_earlier']['gain']:.2f} points a game (95% range "
        f"{total_gains['all_earlier']['low']:.2f} to {total_gains['all_earlier']['high']:.2f})."
    )
else:
    verdict = "<strong>Our total did no better than the simple averages.</strong>"
margin_inside = tested["margin"]["likely_range"]["share_inside"]
total_inside = tested["total"]["likely_range"]["share_inside"]
newer = read_json("outputs/stage12_results.json")["versions"]["together"]["all_games"]
injuries = read_json("outputs/stage18_results.json")["versions"]["together"]["all_games"]
st.html(
    draw_panel(
        "<p>The margin comes from the win chance, so it always favors the pick. The total "
        "starts from recent league scoring and adjusts for both teams’ scoring, offense, "
        "defense and pace, and for indoor stadiums. The score combines the two.</p>",
        draw_table(
            ["Average miss in points", "Margin", "Total"],
            [
                (label, f"{tested['margin']['average_miss'][name]:.2f}",
                 f"{tested['total']['average_miss'][name]:.2f}")
                for name, label in LABELS
            ],
        ),  # fmt: skip
        f"<p>Lower is better. This is one test on {tested['total']['games']:,} games from 2023 "
        f"to December 21, 2026. {verdict} The betting lines were more accurate than ours for "
        "both.</p>"
        "<p>The likely ranges are meant to hold 8 games in 10. In the test they held "
        f"{margin_inside:.0%} of margins and {total_inside:.0%} of totals.</p>"
        "<p><strong>Weather and quarterback changes.</strong> The table above tested our earlier "
        "total. The next one added three things to it: forecast wind above 10 mph, the "
        "forecast chance of rain, and how each starting quarterback compares with his team’s recent "
        f"ones. On 2018 to 2022 it cut the average miss from {newer['stage_8_miss']:.2f} to "
        f"{newer['new_miss']:.2f} points and was better in {newer['seasons_won']} of 5 seasons. The "
        "market’s was 10.60. It hasn’t been tested on 2023 to 2026. Forecasts come out about a day "
        "and a half before kickoff, and until then it assumes average weather. Snow and cold aren’t "
        "counted, because there were too few games to learn from. The winner and spread don’t use "
        "weather.</p>"
        "<p><strong>Missing players: failed our test, used anyway.</strong> We tested counting players "
        "who are newly missing from either team’s offense or defense, each by his usual share of the "
        f"snaps. On 2018 to 2022 the average miss fell by only {injuries['gain']:.2f} points a game (95% "
        f"range −{abs(injuries['low']):.2f} to +{injuries['high']:.2f}), and it was better in "
        f"{injuries['seasons_won']} of 5 seasons. The range includes zero, so the gain could be luck, and "
        "our rule said not to use it. The site’s owner chose to use it anyway on December 26, 2026. The "
        "rule and the result haven’t changed. We still log the previous total, and the Track record page "
        "compares the two. If the injury version has the higher average miss after 100 live games, we "
        "switch back. The winner and spread don’t use it.</p>"
        "<p>A game’s total moves up when more defenders than usual are newly missing, or fewer offensive "
        "players, and down for the opposite. An absence counts less with each game he misses, because "
        "his team’s results already show it.</p>",
    )
)

st.subheader("Quick picks")
st.html(
    draw_panel(
        "<p>The first page ranks numbers from the other pages. It isn’t a new model. A gap from the "
        "market is divided by how far that kind of number usually missed on 2018 to 2022, so yards "
        "and points can be compared. Gaps the site calls Toss-up or Small are left out.</p>"
        "<p>A big gap isn’t evidence that we’re right: in our testing, bigger spread and total gaps "
        "weren’t right more often. The ranking rule was set before the first list, and results never "
        "change it. The Track record page grades the last Today list saved before each game.</p>"
    )
)

st.subheader("Player props")
props = read_json("outputs/stage10_results.json")
volume = read_json("outputs/stage14_results.json")
newest = {
    name: r["ideas"]["Recent trends"]["final"]["after"] for name, r in volume.items() if r["passed"]
}
experience = read_json("outputs/stage16_results.json")["receiving_yards"]
role = read_json("outputs/stage17_results.json")
backs = read_json("outputs/stage23_results.json")
newer = read_json("outputs/stage19_results.json")
matchups = read_json("outputs/stage10_matchups.json")
corners = read_json("outputs/corner_boost.json")
top = read_json("outputs/top_receiver.json")["changes"]
kept = sum(len(result["kept"]) for result in matchups.values())
tests = sum(len(result["ideas"]) for result in matchups.values())
players_total = read_json("outputs/stage10_total_results.json")["average_miss"]
digits = {"receptions": 2}
st.html(
    draw_panel(
        "<p>Each projection is <strong>volume times efficiency</strong>: how many runs, throws "
        "or passes we expect, and what he gains on each. Volume is the team’s expected plays "
        "times his usual share, plus work left by teammates who are out. Efficiency is his own, "
        "pulled toward average, then adjusted for the opponent. Our own spread and total and the "
        "wind forecast also count. Prop lines are never used.</p>",
        draw_table(
            ["Average miss, 2018–2022", "Ours", "Last 8 average", "Last 8 median", "Passed"],
            [
                (r["label"], *(f"{r['main_group']['final'][name]:.{digits.get(market, 1)}f}"
                               for name in ["model", "last8_average", "last8_median"]),
                 "Yes" if r["passed"] else "No")
                for market, r in props.items()
            ],
        ),  # fmt: skip
        "<p>Lower is better. To pass, a projection had to beat both, in at least 4 of 5 seasons, "
        "with a 95% range that excludes zero. Each season was predicted from earlier ones.</p>"
        f"<p><strong>Matchup ideas: {kept} of {tests} tests passed.</strong> We tried defensive "
        "styles, yards allowed by position, head coach habits, new coaches and head-to-head "
        "history. None that failed is used.</p>"
        "<p><strong>Better volume: 2 of 4 stats passed.</strong> We projected a little too much for "
        "players with small roles and too little for stars. We tried pulling players less toward "
        "average if their record is long and steady, then recent trends in snaps and workload, then "
        "the quality of their chances. The first two helped receiving yards and catches, and those "
        f"now use them. The gains are small: {props['receiving_yards']['main_group']['final']['model']:.2f} "
        f"to {newest['receiving_yards']:.2f} yards and "
        f"{props['receptions']['main_group']['final']['model']:.3f} to {newest['receptions']:.3f} catches on "
        "2018 to 2022, the same seasons where we found the problem, so the real gain may be smaller. "
        "Stars still beat our number slightly more than half the time. Nothing in that test helped rushing or passing "
        "yards enough, and the quality of chances helped no stat, so none of that is used. The table "
        "above shows the version before this change.</p>"
        "<p><strong>Young receivers: 1 of 2 stats passed.</strong> We projected too little for "
        "receivers in their first two seasons. Counting their experience passed for receiving yards, "
        f"from {experience['final']['before']:.2f} to {experience['final']['after']:.2f} yards on "
        f"average, and players in years 1 and 2 went from beating our number "
        f"{experience['years_1_2']['before']['beat_us']:.1%} of the time to "
        f"{experience['years_1_2']['after']['beat_us']:.1%}. It failed for catches, which don’t use "
        "it. The pattern was found on the same seasons that tested it, so the real gain may be "
        "smaller. The <strong>Rising young receiver</strong> tag is information only.</p>"
        "<p><strong>Role Score: passed for receiving yards and catches.</strong> It predicts a "
        "receiver’s targets from his share of targets and snaps in his last game, last 3 and last 8, "
        "how often he is targeted, his recent yards, his experience and his team’s usual targets. Its "
        "weights come from 2013 to 2017 only. On 2018 to 2022 the average miss went from "
        f"{role['receiving_yards']['A']['final']['before']:.2f} to "
        f"{role['receiving_yards']['A']['final']['after']:.2f} yards and from "
        f"{role['receptions']['A']['final']['before']:.3f} to "
        f"{role['receptions']['A']['final']['after']:.3f} catches. An earlier version was tried on those "
        "same seasons, so the real gain may be smaller. If he <strong>left his last game "
        "injured</strong>, that game is left out of his score. This didn’t help those players in "
        "testing, so be careful with their numbers. A factor for teams out of the race failed and "
        "isn’t used.</p>"
        "<p><strong>Role Score for running backs: passed for rushing yards.</strong> It works the same way, "
        "with carries in place of targets. On 2018 to 2022 the average miss went from "
        f"{backs['main_group']['before']:.2f} to {backs['main_group']['after']:.2f} yards. When a team’s lead "
        f"back was out, the next back’s went from {backs['next_back']['before']:.2f} to "
        f"{backs['next_back']['after']:.2f}. He still beat our number {backs['next_back']['new']['beat_us']:.0%} of "
        "the time, so we may still be a little low on him. We had already studied backups on those same seasons, "
        "so the real gain may be smaller.</p>"
        "<p><strong>Missing cornerbacks: the owner’s decision, not a pass.</strong> When an opponent is missing two "
        "or more starting cornerbacks, WR and TE projections go up by "
        f"{corners['boosts']['receiving_yards']:.1%} for yards and {corners['boosts']['receptions']:.1%} for catches. "
        "That is half of the extra those players gained on 2018 to 2022, from only "
        f"{corners['details']['receiving_yards']['boosted']['games']} games. <strong>It hasn’t passed our usual "
        "test.</strong> The idea came from an outside check covering these same seasons, so they can’t confirm it. "
        "Both numbers are logged and graded on the Track record page, and reviewed after 50 player games.</p>"
        "<p><strong>Top receiver out: the owner’s decision, not a pass.</strong> When a team’s top receiver, with 7 or "
        "more targets a game, has just gone out, his teammates’ numbers change: "
        f"{top['receiving_yards']['main']:+.1%} yards and {top['receptions']['main']:+.1%} catches for main group WRs and "
        f"TEs, {top['receiving_yards']['expanded role']:+.1%} and {top['receptions']['expanded role']:+.1%} for expanded "
        f"role ones, and −{abs(top['passing_yards']['main']):.1%} passing yards for the quarterback. That is half of what "
        "we measured on 2018 to 2022, and every one of those effects could be zero. <strong>It hasn’t passed our usual "
        "test.</strong> Two related ideas, a bigger bump when a star is out and a boost for replacements, were tested "
        "and failed, and these seasons have been studied many times before. Both numbers are logged and graded, and "
        "reviewed after 50 player games. If the cornerback boost also applies, the two are multiplied.</p>"
        "<p><strong>Not enough history: a display choice, not a proven line.</strong> An expanded role receiver or tight "
        "end with fewer than 8 targets in his last 8 games, or under one a game if he has played fewer, shows “Not "
        "enough history” from games on December 31, 2026 on. We picked 8 on 2018 to 2022, but only after a first test was "
        "thrown out: it compared averages with a number that aims for the middle result, and gave a cutoff of 24. In the second "
        "test, our number didn’t beat a player’s last-8 average below 8 targets, and did from 8 up. The hidden numbers are still "
        "logged, and don’t count on the Track record page. We’ll check the cutoff after the season.</p>"
        "<p><strong>Three newer stats: all passed.</strong> Running backs use the same method, with "
        "their recent snaps and our spread added. A quarterback’s rushing is projected in three parts: "
        "designed runs, scrambles and kneel-downs, which count as rushing yards.</p>",
        draw_table(
            ["Average miss, 2018–2022", "Ours", "Last 8 average", "Last 8 median", "Players beat it"],
            [
                (r["label"], *(f"{r['misses'][name]:.{2 if stat == 'rb_receptions' else 1}f}"
                               for name in ["model", "last8_average", "last8_median"]),
                 f"{r['beat_our_number']:.0%}")
                for stat, r in newer.items()
            ],
        ),  # fmt: skip
        "<p><strong>These run slightly high.</strong> Players beat them about 46% of the time, where a "
        "true middle estimate would be 50%. The quarterback test ran twice: a bug made the first run use "
        "the wrong formula, and it failed. The fix didn’t change the method. A quarterback who isn’t "
        "confirmed gets no rushing projection. All three are graded for games from December 26, 2026 on, "
        "a date set before that night’s 8:00 PM kickoff. Bengals at Colts, earlier that day, doesn’t count, "
        "because its projections were never logged. They stay out of Quick picks until they have 100 graded results.</p>"
        "<p><strong>A game total built from the players</strong> missed by "
        f"{players_total['players']:.2f} points on average, against {players_total['stage8']:.2f} "
        "for our main total. It is logged, but not used.</p>"
        "<p><strong>Matchup labels</strong> show how much the opponent changes a projection. We "
        "run the same model twice, with an average defense and with the real one, and take the "
        "difference as a share of the projection. The cutoffs are the top and bottom 10% and 25% "
        "of players on 2018 to 2022. <strong>What drives it</strong> does the same for injuries, "
        "game script and wind, in a fixed order, so the numbers add up to the projection. "
        "Neither changes a projection or a pick, and the labels haven’t been tested on their "
        "own.</p>"
        "<p><strong>Stars</strong> rank how strong the case is for one side of a prop line. We took how far our "
        "projections missed on 2018 to 2022 to work out each player’s likely range, then see how far the line is into "
        "it. We tested a version that also uses the game and the player, such as the expected margin, the opponent and "
        "missing teammates. It was slightly better only for rushing yards and QB rushing yards, and that could be luck. "
        "There are no past prop lines to test on, so the test used stand-in lines. "
        "The strongest passing yards cases ran about 4 points too confident, and QB rushing yards 5 to 6, so "
        "QB rushing yards aren’t rated. The matchup half star was the owner’s decision. Stars haven’t been proven "
        "against real lines, and the Track record page grades them.</p>"
        "<p>None of this has been tested on 2023 to 2026. Live projections are graded against real "
        "prop lines on the Track record page, from December 24, 2026 on. For past "
        "quarterbacks, the test used the one who really started, so live results may be a little "
        "worse.</p>",
    )
)

st.subheader("Known limits")
st.html(
    draw_panel(
        "<ul><li>It doesn’t know when a team plans to rest its starters, which is common in "
        "the last week of the season.</li>"
        "<li>Weather is left out, because the past data only has conditions recorded during "
        "games.</li>"
        "<li>Starting quarterbacks can change after a pick is logged.</li>"
        "<li>The weight on defense points the wrong way. It is small, and probably overlaps "
        "with past results.</li>"
        "<li>For 2025 and 2026, the injury data doesn’t say when it was posted, so some of it "
        "may have come after kickoff.</li>"
        "<li>In 2018 to 2022, 13 of 2,735 listed starting quarterbacks weren’t the first to "
        "play, so a few of those test predictions used information from after kickoff.</li></ul>",
    )
)
