"""Stage 10: test five matchup ideas on 2018-2022, in a fixed order.

Each is added to what was kept before it, separately for each market. Every season is
predicted from earlier seasons, with the settings phase B chose from earlier seasons.
Nothing about an idea is tuned. Nothing after 2022 is loaded.

Run from the project folder, after compare_props:
    python -m scripts.compare_prop_matchups
"""

import json
from concurrent.futures import ProcessPoolExecutor

import nflreadpy as nfl
import pandas as pd

from scripts.compare_props import (
    LAST_SEASON,
    OUTPUTS,
    RESULTS,
    SEASONS_NEEDED,
    TEST_YEARS,
    build_tables,
    load_everything,
)
from src.prop_matchups import (
    IDEAS,
    add_inputs_for_market,
    add_matchup_columns,
    apply_corrections,
    describe_coaches,
    extra_inputs,
    fill_blanks,
    find_style_groups,
    fit_style_groups,
    lead_back_share,
    list_coaches,
    load_style_plays,
    rate_styles,
    summarize_style,
)
from src.prop_models import (
    MARKETS,
    Settings,
    bootstrap_games,
    expanded_group,
    fit_market,
    main_group,
    project,
)
from src.props import FIRST_HISTORY_SEASON

SAVED = OUTPUTS / "stage10_matchups.json"
REPORT = OUTPUTS / "stage10_matchups.md"


def build_matchup_tables():
    """Return phase B's tables with the matchup columns added."""
    data = load_everything()
    seasons = range(FIRST_HISTORY_SEASON, LAST_SEASON + 1)
    summary = fill_blanks(summarize_style(load_style_plays(seasons)), data["games"])
    coaches = describe_coaches(
        data["games"],
        list_coaches(nfl.load_schedules(list(seasons)).to_pandas()),
        summary,
        lead_back_share(data["player_games"]),
    )
    styles = rate_styles(data["games"], summary)
    return {
        weight: add_matchup_columns(table, styles, coaches)
        for weight, table in build_tables(data).items()
    }


def fit_season(tables, market, settings, season, extra):
    """Fit on earlier seasons. Return those rows and this season's, with projections."""
    table = tables[settings.share_weight]
    table = table[(table["season"] <= season) & table["position"].isin(market.positions)]
    table = table[main_group(table, market) | expanded_group(table, market)]
    table = add_inputs_for_market(table, market)
    training = table[table["season"] < season]
    model = fit_market(training, market, settings, extra=extra)
    rows = table.join(project(table, market, model))
    return rows.assign(style_group=find_style_groups(rows, fit_style_groups(training)))


def predict_season(tables, market, settings, season, ideas, fits):
    """Predict one season from earlier ones, using these ideas.

    `fits` keeps finished fits, because a correction doesn't change the model itself.
    """
    key = (season, extra_inputs(ideas))
    if key not in fits:
        fits[key] = fit_season(tables, market, settings, *key)
    rows = fits[key]
    is_past = rows["season"] < season
    factor = apply_corrections(
        rows, ideas, rows[f"actual_{market.name}"], rows["mean"][is_past].mean()
    )
    return rows.assign(projection=rows["projection"] * factor)[~is_past]


def predict_all(tables, market, chosen, ideas, fits):
    return pd.concat(
        predict_season(tables, market, Settings(**chosen[str(s)]), s, ideas, fits)
        for s in TEST_YEARS
    )


def judge(before, after, market):
    """Compare the average miss with and without an idea, for the main group."""
    use = main_group(before, market)
    actual = before[f"actual_{market.name}"][use]
    gain = (before["projection"][use] - actual).abs() - (after["projection"][use] - actual).abs()
    low, high = bootstrap_games(gain, before["game_id"][use])
    seasons = gain.groupby(before["season"][use]).mean()
    won = int((seasons > 0).sum())
    return {
        "gain": float(gain.mean()),
        "low": low,
        "high": high,
        "seasons_won": won,
        "gain_by_season": {str(s): float(v) for s, v in seasons.items()},
        "kept": bool(gain.mean() > 0 and won >= SEASONS_NEEDED and low > 0),
    }


def check_market(tables, market, chosen):
    kept, results, fits = [], {}, {}
    before = predict_all(tables, market, chosen, kept, fits)
    start = before
    for idea in IDEAS:
        after = predict_all(tables, market, chosen, [*kept, idea], fits)
        results[idea.name] = judge(before, after, market)
        if results[idea.name]["kept"]:
            kept.append(idea)
            before = after
    actual, use = start[f"actual_{market.name}"], main_group(start, market)
    return {
        "ideas": results,
        "kept": [idea.name for idea in kept],
        "average_miss_before": float((start["projection"] - actual)[use].abs().mean()),
        "average_miss_after": float((before["projection"] - actual)[use].abs().mean()),
    }


def write_report(results):
    kept = sum(len(result["kept"]) for result in results.values())
    lines = [
        "# Stage 10: which matchup ideas were kept",
        "",
        "Five ideas, tested in this order on 2018-2022 for each of the four markets. Every",
        "season is predicted from earlier seasons. An idea is kept only if it lowers the",
        "average miss, wins at least 4 of 5 seasons, and its 95% range excludes zero. Each is",
        "added to what was kept before it. Nothing about the ideas was tuned.",
        "",
        f"**{kept} of 20 tests passed.** With 20 tests, one could pass by luck.",
        "",
        "The gain is how much the average miss falls, in yards or receptions. Below zero means",
        "the idea made the projections worse.",
    ]
    for market in MARKETS:
        result = results[market.name]
        lines += [
            "", f"## {market.label}", "",
            f"Average miss {result['average_miss_before']:.3f} before, "
            f"{result['average_miss_after']:.3f} after.", "",
            "| Idea | Gain (95% range) | Seasons won | Result |", "|---|---|---|---|",
        ]  # fmt: skip
        for idea in IDEAS:
            r = result["ideas"][idea.name]
            lines.append(
                f"| {idea.label} | {r['gain']:+.3f} ({r['low']:+.3f} to {r['high']:+.3f}) "
                f"| {r['seasons_won']} of 5 | {'**Kept**' if r['kept'] else 'Dropped'} |"
            )
    REPORT.write_text("\n".join(lines) + "\n")


def main():
    phase_b = json.loads(RESULTS.read_text())
    markets = [market for market in MARKETS if phase_b[market.name]["passed"]]
    tables = build_matchup_tables()
    chosen = [phase_b[market.name]["settings_used"] for market in markets]
    with ProcessPoolExecutor(max_workers=len(MARKETS)) as pool:
        found = list(pool.map(check_market, [tables] * len(markets), markets, chosen))
    results = {market.name: result for market, result in zip(markets, found)}
    SAVED.write_text(json.dumps(results, indent=1) + "\n")
    write_report(results)
    print(REPORT.read_text())


if __name__ == "__main__":
    main()
