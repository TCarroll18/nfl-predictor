"""Draw the stage 6 charts and tables from the saved results. Nothing is scored.

Run from the project folder: python -m scripts.plot_market
"""

import json

import matplotlib

matplotlib.use("Agg")  # draw to files, without opening a window
import matplotlib.pyplot as plt
import pandas as pd

from scripts.compare_market import BLEND, RESULTS
from scripts.compare_stage5 import OUTPUTS

COLORS = {"model": "#257de0", "market": "#f47230"}
LABELS = {"model": "Model", "market": "Betting market"}
INK, GRAY, GRID = "#191919", "#666666", "#e3e3e3"


def style(ax):
    ax.spines[["top", "right"]].set_visible(False)
    ax.spines[["left", "bottom"]].set_color(GRID)
    ax.tick_params(colors=GRAY, length=0)
    ax.set_axisbelow(True)


def draw_calibration(periods):
    fig, axes = plt.subplots(1, 2, figsize=(10, 5.2), sharey=True)
    for ax, (period, report) in zip(axes, periods.items()):
        ax.plot([50, 90], [50, 90], color=GRAY, linewidth=1)
        ax.text(69, 66, "Perfect", color=GRAY, fontsize=9)
        for name, table in report["calibration"].items():
            table = pd.DataFrame(table)
            # Shift the two sources slightly apart so their ranges don't overlap.
            x = table["predicted"] * 100 + (-0.5 if name == "model" else 0.5)
            y = table["actual"] * 100
            errors = [y - table["low"] * 100, table["high"] * 100 - y]
            ax.errorbar(x, y, yerr=errors, fmt="o", color=COLORS[name], markersize=8,
                        markeredgecolor="white", linewidth=2, label=LABELS[name])  # fmt: skip
        ax.set_title(f"{period} ({report['games']:,} games)", color=INK, loc="left")
        ax.set_xlabel("Favorite's predicted chance (%)", color=GRAY)
        ax.set_xlim(50, 90)
        ax.grid(color=GRID, linewidth=0.8)
        style(ax)
    axes[0].set_ylabel("How often the favorite won (%)", color=GRAY)
    axes[0].legend(frameon=False, loc="upper left")
    fig.suptitle("How often favorites won, compared with their predicted chance",
                 color=INK, x=0.01, ha="left", fontsize=14)  # fmt: skip
    fig.text(0.01, 0.01, "Lines show 95% ranges. Dots are moved half a point sideways so they don't overlap.",
             color=GRAY, fontsize=9)  # fmt: skip
    fig.tight_layout(rect=(0, 0.03, 1, 1))
    fig.savefig(OUTPUTS / "stage6_calibration.png", dpi=150)


def draw_gaps(periods):
    fig, axes = plt.subplots(1, 2, figsize=(10, 4.4), sharex=True)
    for ax, (period, report) in zip(axes, periods.items()):
        table = pd.DataFrame(report["by_gap"])
        places = range(len(table))
        errors = [table["gain"] - table["low"], table["high"] - table["gain"]]
        ax.axvline(0, color=GRAY, linewidth=1)
        ax.errorbar(table["gain"], places, xerr=errors, fmt="o", color=COLORS["model"],
                    markersize=8, markeredgecolor="white", linewidth=2)  # fmt: skip
        ax.set_yticks(places, [f"{r.group} points\n{r.games} games" for r in table.itertuples()])
        ax.set_ylim(len(table) - 0.5, -0.5)
        ax.set_title(period, color=INK, loc="left")
        ax.text(-0.002, -0.35, "← Market closer", color=GRAY, ha="right", fontsize=9)
        ax.text(0.002, -0.35, "Model closer →", color=GRAY, fontsize=9)
        ax.set_xlim(-0.08, 0.03)
        ax.set_xlabel("Difference in log loss", color=GRAY)
        ax.grid(axis="x", color=GRID, linewidth=0.8)
        style(ax)
    fig.suptitle("Which was closer to the truth, by how far apart their chances were",
                 color=INK, x=0.01, ha="left", fontsize=14)  # fmt: skip
    fig.text(0.01, 0.01, "Lines show 95% ranges.", color=GRAY, fontsize=9)
    fig.tight_layout(rect=(0, 0.04, 1, 1))
    fig.savefig(OUTPUTS / "stage6_disagreement_size.png", dpi=150)


def save_tables(results, frozen):
    blends = {
        "2018-2022": frozen["blend_2018_2022"],
        "2023-2026": results["blend"]["score_2023_2026"],
    }
    overall, groups, calibration = [], [], []
    for period, report in results["periods"].items():
        scores = {**{k: report[k] for k in LABELS}, "blend": blends[period]}
        for name, values in scores.items():
            overall.append({"seasons": period, "games": report["games"],
                            "source": name, **values})  # fmt: skip
        groups += [{"seasons": period, **row} for row in report["by_gap"]]
        for name, table in report["calibration"].items():
            calibration += [{"seasons": period, "source": name, **row} for row in table]
    tables = {"comparison": overall, "by_gap": groups, "calibration": calibration}
    for name, rows in tables.items():
        path = OUTPUTS / f"stage6_{name}.csv"
        pd.DataFrame(rows).round(4).to_csv(path, index=False)


def main():
    results = json.loads(RESULTS.read_text())
    draw_calibration(results["periods"])
    draw_gaps(results["periods"])
    save_tables(results, json.loads(BLEND.read_text()))
    print("Saved two charts and three tables to outputs/")


if __name__ == "__main__":
    main()
