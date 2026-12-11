#!/usr/bin/env python3
"""Generate alternative publication figures for terminal-depth analysis."""

from pathlib import Path

import matplotlib.pyplot as plt
import numpy as np
import pandas as pd
from matplotlib.colors import Normalize
from matplotlib.lines import Line2D


ROOT = Path(__file__).resolve().parents[1]
INPUT = ROOT / "exports" / "paper-final-assets" / "leaf_level_statistics.csv"
OUTPUT = ROOT / "exports" / "paper-final-assets" / "depth-options"

BLUE = ["#D9EAF7", "#91BFE3", "#4F91C7", "#0B4F8A"]
DEPTH_BLUE = plt.get_cmap("Blues")
TEXT = "#263746"
GRID = "#E4E9ED"


def prepare() -> tuple[pd.DataFrame, pd.DataFrame]:
    leaves = pd.read_csv(INPUT)
    leaves["depth_bin"] = leaves["depth"].clip(upper=8)
    grouped = (
        leaves.groupby(["r0", "depth_bin"], as_index=False)["tools"].sum()
        .pivot(index="r0", columns="depth_bin", values="tools")
        .reindex(columns=range(1, 9), fill_value=0)
        .fillna(0)
    )
    shares = grouped.div(grouped.sum(axis=1), axis=0) * 100

    rows = []
    for domain, frame in leaves.groupby("r0"):
        weights = frame["tools"].to_numpy()
        depths = frame["depth"].to_numpy()
        total = int(weights.sum())
        order = np.argsort(depths)
        ordered_depths = depths[order]
        ordered_weights = weights[order]
        median = int(ordered_depths[np.searchsorted(np.cumsum(ordered_weights), total / 2)])
        depth_totals = frame.groupby("depth")["tools"].sum()
        rows.append(
            {
                "domain": domain,
                "tools": total,
                "mean_depth": float(np.average(depths, weights=weights)),
                "median_depth": median,
                "peak_depth": int(depth_totals.idxmax()),
                "d8_share": float(weights[depths >= 8].sum() / total * 100),
            }
        )
    stats = pd.DataFrame(rows).set_index("domain")
    return shares, stats


def save(fig: plt.Figure, stem: str, output: Path = OUTPUT) -> None:
    output.mkdir(parents=True, exist_ok=True)
    fig.savefig(output / f"{stem}.png", dpi=350, bbox_inches="tight")
    fig.savefig(output / f"{stem}.pdf", bbox_inches="tight")
    plt.close(fig)


def option_a(shares: pd.DataFrame, stats: pd.DataFrame) -> None:
    bands = pd.DataFrame(
        {
            "D1–D3 (shallow)": shares[[1, 2, 3]].sum(axis=1),
            "D4–D5 (moderate)": shares[[4, 5]].sum(axis=1),
            "D6–D7 (deep)": shares[[6, 7]].sum(axis=1),
            "D8+ (very deep)": shares[[8]].sum(axis=1),
        }
    ).loc[stats.sort_values("mean_depth").index]

    fig, ax = plt.subplots(figsize=(10.8, 9.2))
    y = np.arange(len(bands))
    left = np.zeros(len(bands))
    for index, (label, color) in enumerate(zip(bands.columns, BLUE)):
        values = bands[label].to_numpy()
        ax.barh(y, values, left=left, height=0.68, color=color, edgecolor="white", linewidth=0.8, label=label)
        for row, (start, value) in enumerate(zip(left, values)):
            if value >= 7:
                ax.text(start + value / 2, row, f"{value:.0f}%", ha="center", va="center",
                        fontsize=8, fontweight="bold", color=TEXT if index < 2 else "white")
        left += values

    labels = [f"{domain}  ({stats.loc[domain, 'tools'] / 1000:.1f}k)" for domain in bands.index]
    ax.set_yticks(y, labels)
    ax.set_xlim(0, 100)
    ax.set_xlabel("Share of tools (%)")
    ax.set_ylabel("")
    ax.xaxis.grid(True, color=GRID, linewidth=0.7)
    ax.set_axisbelow(True)
    ax.spines[["top", "right", "left"]].set_visible(False)
    ax.tick_params(axis="y", labelsize=8.5, length=0)
    ax.legend(ncol=4, loc="upper center", bbox_to_anchor=(0.5, -0.08), frameon=False, fontsize=8.5)
    save(fig, "option_a_all_domains_binned_stacked")


def option_b(shares: pd.DataFrame, stats: pd.DataFrame) -> None:
    selected = [
        "Healthcare", "Education", "Mathematics", "Software Development",
        "Productivity", "Artificial Intelligence", "Data",
    ]
    exact = shares.loc[selected]
    colors = [DEPTH_BLUE(value) for value in np.linspace(0.25, 0.95, 8)]

    fig, ax = plt.subplots(figsize=(11.2, 5.8))
    y = np.arange(len(exact))
    left = np.zeros(len(exact))
    for column, color in zip(range(1, 9), colors):
        values = exact[column].to_numpy()
        label = f"D{column}" if column < 8 else "D8+"
        ax.barh(y, values, left=left, height=0.62, color=color, edgecolor="white", linewidth=0.8, label=label)
        for row, (start, value) in enumerate(zip(left, values)):
            if value >= 5:
                ax.text(start + value / 2, row, f"{value:.0f}%", ha="center", va="center",
                        fontsize=8, fontweight="bold", color="white" if column >= 5 else TEXT)
        left += values

    labels = [f"{domain}  ({stats.loc[domain, 'tools'] / 1000:.1f}k)" for domain in exact.index]
    ax.set_yticks(y, labels)
    ax.set_xlim(0, 100)
    ax.set_xlabel("Share of tools (%)")
    ax.xaxis.grid(True, color=GRID, linewidth=0.7)
    ax.set_axisbelow(True)
    ax.spines[["top", "right", "left"]].set_visible(False)
    ax.tick_params(axis="y", length=0)
    ax.legend(ncol=8, loc="upper center", bbox_to_anchor=(0.5, -0.14), frameon=False, fontsize=8.5)
    save(fig, "option_b_representative_domains_exact_depth")


def option_c(shares: pd.DataFrame, stats: pd.DataFrame) -> None:
    ordered = stats.sort_values("mean_depth")
    y = np.arange(len(ordered))
    sizes = 35 + 260 * np.sqrt(ordered["tools"] / ordered["tools"].max())
    norm = Normalize(vmin=0, vmax=max(25, ordered["d8_share"].max()))

    fig, ax = plt.subplots(figsize=(10.5, 9.2))
    ax.hlines(y, 4.5, ordered["mean_depth"], color="#B9C7D3", linewidth=1.2, zorder=1)
    points = ax.scatter(
        ordered["mean_depth"], y, s=sizes, c=ordered["d8_share"], cmap="Blues", norm=norm,
        edgecolor="white", linewidth=0.8, zorder=3,
    )
    ax.scatter(ordered["median_depth"], y, marker="|", s=115, color="#20384F", linewidth=1.7,
               zorder=4, label="Median depth")
    for row, (domain, values) in enumerate(ordered.iterrows()):
        ax.text(values["mean_depth"] + 0.04, row, f"{values['mean_depth']:.2f}", va="center", fontsize=7.5, color=TEXT)

    ax.set_yticks(y, [f"{domain}  ({ordered.loc[domain, 'tools'] / 1000:.1f}k)" for domain in ordered.index])
    ax.set_xlim(4.45, 6.65)
    ax.set_xlabel("Tool-weighted mean terminal depth")
    ax.xaxis.grid(True, color=GRID, linewidth=0.7)
    ax.set_axisbelow(True)
    ax.spines[["top", "right", "left"]].set_visible(False)
    ax.tick_params(axis="y", labelsize=8.5, length=0)
    colorbar = fig.colorbar(points, ax=ax, fraction=0.025, pad=0.02)
    colorbar.set_label("Tools at D8+ (%)")
    median_handle = Line2D([0], [0], marker="|", color="#20384F", linestyle="None", markersize=10,
                           markeredgewidth=1.8, label="Median terminal depth")
    bubble_handle = Line2D([0], [0], marker="o", color="none", markerfacecolor="#4F91C7",
                           markeredgecolor="white", markersize=9, label="Bubble size = # of tools")
    ax.legend(handles=[median_handle, bubble_handle], ncol=2, loc="upper center",
              bbox_to_anchor=(0.5, -0.08), frameon=False, fontsize=8.5)
    save(fig, "option_c_depth_profile_bubble_dot")


def option_d(shares: pd.DataFrame, stats: pd.DataFrame) -> None:
    bands = pd.DataFrame(
        {
            "D1–D3": shares[[1, 2, 3]].sum(axis=1),
            "D4–D5": shares[[4, 5]].sum(axis=1),
            "D6–D7": shares[[6, 7]].sum(axis=1),
            "D8+": shares[[8]].sum(axis=1),
        }
    )
    ordered = stats.sort_values("mean_depth", ascending=False)
    rows = []
    for domain, values in ordered.iterrows():
        rows.append([
            domain,
            f"{values['tools'] / 1000:.1f}k",
            f"{values['mean_depth']:.2f}",
            f"D{int(values['median_depth'])}",
            f"D{int(values['peak_depth'])}",
            *[f"{bands.loc[domain, column]:.1f}%" for column in bands.columns],
        ])
    columns = ["Domain", "Tools", "Mean", "Median", "Peak", "D1–D3", "D4–D5", "D6–D7", "D8+"]

    fig, ax = plt.subplots(figsize=(11.5, 8.6))
    ax.axis("off")
    table = ax.table(cellText=rows, colLabels=columns, cellLoc="center", colLoc="center", loc="center")
    table.auto_set_font_size(False)
    table.set_fontsize(8.5)
    table.scale(1, 1.35)
    for (row, column), cell in table.get_celld().items():
        cell.set_edgecolor("#DDE4E9")
        cell.set_linewidth(0.55)
        if row == 0:
            cell.set_facecolor("#D9EAF7")
            cell.set_text_props(weight="bold", color=TEXT)
        elif column == 0:
            cell.set_text_props(ha="left", color=TEXT)
        elif column >= 5:
            value = float(rows[row - 1][column].rstrip("%"))
            cell.set_facecolor(DEPTH_BLUE(0.12 + 0.70 * min(value / 70, 1)))
            cell.set_text_props(color="white" if value >= 35 else TEXT)
        else:
            cell.set_facecolor("white")
            cell.set_text_props(color=TEXT)
    table.auto_set_column_width(col=list(range(len(columns))))
    save(fig, "option_d_depth_profile_table")


def option_e(stats: pd.DataFrame) -> None:
    selected = [
        "Artificial Intelligence", "Web", "Data", "Productivity",
        "Software Development", "Mathematics", "Healthcare", "Lifestyle",
        "Research", "Tooling",
    ]
    ordered = stats.loc[selected].sort_values("mean_depth")
    y = np.arange(len(ordered))
    sizes = 70 + 460 * np.sqrt(ordered["tools"] / ordered["tools"].max())
    norm = Normalize(vmin=0, vmax=max(25, ordered["d8_share"].max()))

    fig, ax = plt.subplots(figsize=(12.4, 8.0))
    ax.hlines(
        y,
        np.minimum(ordered["mean_depth"], ordered["median_depth"]),
        np.maximum(ordered["mean_depth"], ordered["median_depth"]),
        color="#9EB4C6", linewidth=1.8, zorder=1,
    )
    points = ax.scatter(
        ordered["mean_depth"], y, s=sizes, c=ordered["d8_share"], cmap="Blues", norm=norm,
        edgecolor="white", linewidth=1.0, zorder=3,
    )
    ax.scatter(
        ordered["median_depth"], y, marker="|", s=165, color="#20384F",
        linewidth=2.0, zorder=4,
    )
    for row, (_, values) in enumerate(ordered.iterrows()):
        mean = float(values["mean_depth"])
        median = float(values["median_depth"])
        ax.text(
            max(mean, median) + 0.065, row,
            f"Mean: {mean:.2f}  |  D8+: {values['d8_share']:.1f}%",
            ha="left", va="center", fontsize=11,
            fontweight="bold", color=TEXT,
        )

    ax.set_yticks(
        y,
        list(ordered.index),
    )
    ax.set_xlim(4.55, 7.05)
    ax.set_xlabel("Tool-weighted mean terminal depth", fontsize=12)
    ax.xaxis.grid(True, color=GRID, linewidth=0.8)
    ax.set_axisbelow(True)
    ax.spines[["top", "right", "left"]].set_visible(False)
    ax.tick_params(axis="x", labelsize=11)
    ax.tick_params(axis="y", labelsize=11, length=0)
    colorbar = fig.colorbar(points, ax=ax, fraction=0.035, pad=0.025)
    colorbar.set_label("Tools at D8+ (%)", fontsize=12)
    colorbar.ax.tick_params(labelsize=11)
    median_handle = Line2D(
        [0], [0], marker="|", color="#20384F", linestyle="None", markersize=11,
        markeredgewidth=2.0, label="Median terminal depth",
    )
    bubble_handle = Line2D(
        [0], [0], marker="o", color="none", markerfacecolor="#4F91C7",
        markeredgecolor="white", markersize=10, label="Bubble size = # of tools",
    )
    ax.legend(
        handles=[median_handle, bubble_handle], ncol=2, loc="upper center",
        bbox_to_anchor=(0.5, -0.14), frameon=False, fontsize=11,
    )
    save(
        fig,
        "figure_3_functional_specialization_depth",
        ROOT / "exports" / "paper-final-assets",
    )


def main() -> None:
    shares, stats = prepare()
    option_a(shares, stats)
    option_b(shares, stats)
    option_c(shares, stats)
    option_d(shares, stats)
    option_e(stats)
    print(f"Wrote depth figure options to {OUTPUT}")


if __name__ == "__main__":
    main()
