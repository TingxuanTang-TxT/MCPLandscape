#!/usr/bin/env python3
"""Generate publication-ready, data-dense assets for RQ1.

The script reads the live PostgreSQL taxonomy through the project's Docker
PostgreSQL service. It never changes database state. Outputs are written to
exports/paper-rq-assets by default.
"""

from __future__ import annotations

import argparse
import csv
import io
import subprocess
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.lines import Line2D
from matplotlib.ticker import FuncFormatter
import numpy as np
import pandas as pd


VERSION_SQL = """
SELECT id::text AS id, name
FROM taxonomy_versions
WHERE status = 'completed'
ORDER BY completed_at DESC NULLS LAST, created_at DESC
LIMIT 1
"""

LEAF_SQL = """
WITH RECURSIVE nodes AS MATERIALIZED (
  SELECT id,parent_id,name,definition,depth
  FROM taxonomy_nodes
  WHERE version_id='{version}'::uuid
), parent_nodes AS MATERIALIZED (
  SELECT DISTINCT parent_id AS id FROM nodes WHERE parent_id IS NOT NULL
), leaves AS MATERIALIZED (
  SELECT n.id,n.name,n.definition,n.depth,n.parent_id
  FROM nodes n LEFT JOIN parent_nodes p ON p.id=n.id
  WHERE p.id IS NULL
), ancestors AS (
  SELECT l.id AS leaf_id,l.id AS node_id,l.parent_id,l.name,l.depth
  FROM leaves l
  UNION ALL
  SELECT a.leaf_id,p.id,p.parent_id,p.name,p.depth
  FROM ancestors a JOIN nodes p ON p.id=a.parent_id
), r0_names AS MATERIALIZED (
  SELECT leaf_id, MAX(name) FILTER (WHERE depth=1) AS r0
  FROM ancestors GROUP BY leaf_id
), member_stats AS MATERIALIZED (
  SELECT m.node_id,
         COUNT(DISTINCT m.tool_id)::bigint AS tools,
         COUNT(DISTINCT NULLIF(t.server_name,''))::bigint AS servers,
         COUNT(DISTINCT NULLIF(t.marketplace,''))::bigint AS marketplaces
  FROM node_memberships m
  JOIN leaves l ON l.id=m.node_id
  LEFT JOIN tools t ON t.id=m.tool_id
  WHERE m.version_id='{version}'::uuid
  GROUP BY m.node_id
)
SELECT l.id::text AS leaf_id,
       l.name AS leaf_name,
       l.definition AS definition,
       l.depth,
       COALESCE(r.r0, 'Unspecified') AS r0,
       COALESCE(s.tools,0)::bigint AS tools,
       COALESCE(s.servers,0)::bigint AS servers,
       COALESCE(s.marketplaces,0)::bigint AS marketplaces
FROM leaves l
LEFT JOIN r0_names r ON r.leaf_id=l.id
LEFT JOIN member_stats s ON s.node_id=l.id
ORDER BY tools DESC, leaf_name
"""

NODE_DEPTH_SQL = """
WITH leaves AS (
  SELECT n.id,n.depth
  FROM taxonomy_nodes n
  WHERE n.version_id='{version}'::uuid
    AND NOT EXISTS (SELECT 1 FROM taxonomy_nodes c WHERE c.parent_id=n.id)
)
SELECT n.depth, COUNT(*)::bigint AS nodes,
       COUNT(l.id)::bigint AS leaves
FROM taxonomy_nodes n
LEFT JOIN leaves l ON l.id=n.id
WHERE n.version_id='{version}'::uuid
GROUP BY n.depth
ORDER BY n.depth
"""

TOTAL_SQL = """
SELECT COUNT(DISTINCT tool_id)::bigint AS eligible_tools
FROM node_memberships
WHERE version_id='{version}'::uuid
"""

BUCKETS = [
    ("1", 1, 1),
    ("2–5", 2, 5),
    ("6–10", 6, 10),
    ("11–30", 11, 30),
    ("31–100", 31, 100),
    ("101–500", 101, 500),
    ("501+", 501, np.inf),
]
SERVER_BINS = [
    ("No server metadata", 0, 0),
    ("1 server", 1, 1),
    ("2 servers", 2, 2),
    ("3–5 servers", 3, 5),
    ("6–20 servers", 6, 20),
    ("21+ servers", 21, np.inf),
]

PALETTE = {
    "blue": "#1D5FA7",
    "light_blue": "#A7C9F4",
    "orange": "#D98324",
    "light_orange": "#F1C99B",
    "green": "#2E7D5A",
    "gray": "#6D747A",
    "light_gray": "#D9DDE1",
    "dark": "#22272B",
}


def run_psql(workdir: Path, sql: str) -> pd.DataFrame:
    command = [
        "docker", "compose", "exec", "-T", "postgres", "psql",
        "-U", "mcp_taxonomy", "-d", "mcp_taxonomy", "--csv", "-c", sql,
    ]
    result = subprocess.run(command, cwd=workdir, text=True, capture_output=True, check=True)
    return pd.read_csv(io.StringIO(result.stdout))


def label(value: str, limit: int = 26) -> str:
    value = str(value)
    return value if len(value) <= limit else f"{value[:limit - 1]}…"


def style_axes(ax: plt.Axes) -> None:
    ax.spines[["top", "right"]].set_visible(False)
    ax.grid(axis="x", color="#E7EAED", linewidth=0.7)
    ax.set_axisbelow(True)
    ax.tick_params(labelsize=8, colors="#3D454C")


def percent_formatter(value: float, _: object = None) -> str:
    return f"{value:.0f}%"


def bucket_table(frame: pd.DataFrame, value: str, buckets: list[tuple[str, float, float]]) -> pd.DataFrame:
    rows = []
    total_leaves = len(frame)
    total_tools = float(frame["tools"].sum())
    for name, low, high in buckets:
        selected = frame[(frame[value] >= low) & (frame[value] <= high)]
        rows.append({
            "group": name,
            "leaves": len(selected),
            "tools": int(selected["tools"].sum()),
            "leaf_share": 100 * len(selected) / total_leaves if total_leaves else 0,
            "tool_share": 100 * selected["tools"].sum() / total_tools if total_tools else 0,
        })
    return pd.DataFrame(rows)


def write_csv_and_tex(df: pd.DataFrame, path: Path, caption: str, label_name: str, columns: list[str]) -> None:
    selected = df.loc[:, columns].copy()
    selected.to_csv(path.with_suffix(".csv"), index=False)
    latex = selected.to_latex(index=False, escape=True, longtable=True, caption=caption, label=label_name)
    path.with_suffix(".tex").write_text(latex, encoding="utf-8")
    path.with_suffix(".md").write_text(markdown_table(selected), encoding="utf-8")


def markdown_table(frame: pd.DataFrame) -> str:
    """Write a small Markdown table without depending on pandas' tabulate extra."""
    headers = [str(column).replace("|", "\\|") for column in frame.columns]
    rows = ["| " + " | ".join(headers) + " |", "| " + " | ".join(["---"] * len(headers)) + " |"]
    for row in frame.itertuples(index=False, name=None):
        cells = [str(value).replace("|", "\\|").replace("\n", " ") for value in row]
        rows.append("| " + " | ".join(cells) + " |")
    return "\n".join(rows) + "\n"








def figure_functional_landscape(
    r0: pd.DataFrame, leaf_stats: pd.DataFrame, output: Path, depth_output: Path
) -> None:
    """Write separate landscape/alternatives and terminal-depth figures."""
    frame = r0.sort_values("tools", ascending=False).reset_index(drop=True)
    domain_order = frame["r0"].tolist()
    x = np.arange(len(frame))

    alternative_groups = ["No alternative\n(1 tool)", "1–4 alternatives\n(2–5 tools)",
                          "5–19 alternatives\n(6–20 tools)", "20–99 alternatives\n(21–100 tools)",
                          "100+ alternatives\n(101+ tools)"]
    alternative_colors = ["#DCE6F1", "#A9C7E6", "#6EA6D7", "#2F78B7", "#0B4F8A"]
    alternative_data = leaf_stats.copy()
    alternative_data["alternative_group"] = pd.cut(
        alternative_data["tools"], bins=[0, 1, 5, 20, 100, np.inf], labels=alternative_groups, include_lowest=True
    )
    alternative_counts = (
        alternative_data.groupby(["r0", "alternative_group"], observed=False)["tools"].sum()
        .unstack(fill_value=0)
        .reindex(index=domain_order, columns=alternative_groups, fill_value=0)
    )
    supply_groups = [
        "Tools in underserved leaf nodes (1–5 tools)",
        "Tools in moderately supplied leaf nodes (6–100 tools)",
        "Tools in redundant leaf nodes (>100 tools)",
    ]
    supply_colors = ["#B9D5EE", "#4F91C7", "#0B4F8A"]
    supply_counts = pd.DataFrame(
        {
            supply_groups[0]: alternative_counts[alternative_groups[:2]].sum(axis=1),
            supply_groups[1]: alternative_counts[alternative_groups[2:4]].sum(axis=1),
            supply_groups[2]: alternative_counts[alternative_groups[4]],
        },
        index=domain_order,
    )

    profiled = leaf_stats.copy()
    profiled["depth_bin"] = profiled["depth"].clip(upper=8)
    depths = list(range(1, 9))
    depth_share = (
        profiled.groupby(["r0", "depth_bin"], as_index=False)["tools"].sum()
        .assign(share=lambda values: values["tools"] / values.groupby("r0")["tools"].transform("sum") * 100)
    )
    depth_matrix = (
        depth_share.pivot(index="r0", columns="depth_bin", values="share")
        .reindex(index=domain_order, columns=depths, fill_value=0)
        .fillna(0)
    )
    heatmap_max = max(40, int(np.ceil(depth_matrix.to_numpy().max() / 5) * 5))
    heatmap_cmap = plt.get_cmap("Blues").copy()
    heatmap_cmap.set_under("#F6F9FC")

    fig, bar_ax = plt.subplots(figsize=(15.5, 8.3))
    fig.subplots_adjust(top=0.96, bottom=0.27, right=0.88)

    # Ecosystem-wide values are integrated into the legend and a compact
    # in-plot annotation, so readers need not decode a separate summary panel.
    alternative_overall_counts = alternative_counts.sum(axis=0)
    alternative_overall_total = int(alternative_overall_counts.sum())
    alternative_overall_share = alternative_overall_counts / alternative_overall_total * 100
    overall_with_alternative = 100 - float(alternative_overall_share.iloc[0])
    overall_with_twenty = float(alternative_overall_share.iloc[3:].sum())
    overall_with_zero_alternatives = float(alternative_overall_share.iloc[0])

    left = np.zeros(len(frame))
    bars = None
    for group, color in zip(supply_groups, supply_colors):
        bars = bar_ax.bar(x, supply_counts[group].to_numpy(), bottom=left, color=color, width=0.72,
                          edgecolor="white", linewidth=0.7, label=group)
        left += supply_counts[group].to_numpy()
    # Label each stacked segment for the ten largest domains. Percentages use
    # the corresponding domain's tool count as the denominator.
    for index in range(min(10, len(frame))):
        domain_total = float(supply_counts.iloc[index].sum())
        segment_bottom = 0.0
        for group_index, group in enumerate(supply_groups):
            segment_value = float(supply_counts.iloc[index][group])
            segment_share = segment_value / domain_total * 100 if domain_total else 0.0
            bar_ax.text(
                x[index], segment_bottom + segment_value / 2,
                f"{segment_share:.1f}%", ha="center", va="center",
                fontsize=6.8, fontweight="bold",
                color=PALETTE["dark"] if group_index == 0 else "white",
                zorder=4,
            )
            segment_bottom += segment_value
    for bar, row in zip(bars, frame.itertuples(index=False)):
        bar_ax.text(bar.get_x() + bar.get_width() / 2, row.tools + frame["tools"].max() * 0.012,
                    f"{row.tools / 1000:.1f}k\n({row.tool_share:.1f}%)", ha="center", va="bottom", fontsize=7.0,
                    color=PALETTE["dark"])
    bar_ax.set_xlim(-0.65, len(frame) - 0.35)
    bar_ax.set_ylim(0, frame["tools"].max() * 1.20)
    bar_ax.set_ylabel("# of tools in leaf nodes", fontsize=10)
    bar_ax.yaxis.set_major_formatter(FuncFormatter(lambda value, _: f"{value / 1000:.0f}k"))
    bar_ax.set_xticks(x, domain_order, rotation=25, ha="right", rotation_mode="anchor")
    bar_ax.tick_params(axis="x", labelsize=8.1, pad=4)
    bar_ax.tick_params(axis="y", labelsize=8.5)
    bar_ax.grid(axis="y", color="#E7EAED", linewidth=0.7)
    bar_ax.set_axisbelow(True)
    bar_ax.spines[["top", "right"]].set_visible(False)
    bar_ax.legend(
        ncol=3,
        loc="upper left",
        bbox_to_anchor=(0.0, -0.34, 1.0, 0.1),
        mode="expand",
        borderaxespad=0,
        frameon=False,
        fontsize=8.2,
        handlelength=2.1,
        handletextpad=0.55,
        columnspacing=1.2,
        title="Tools grouped by leaf-node supply category",
        title_fontsize=9,
    )

    alternative_ax = bar_ax.twinx()
    domain_totals_for_lines = alternative_counts.sum(axis=1).replace(0, np.nan)
    at_least_one_alternative = 100 * (
        1 - alternative_counts[alternative_groups[0]] / domain_totals_for_lines
    )
    at_least_twenty_alternatives = 100 * (
        alternative_counts[alternative_groups[3:]].sum(axis=1) / domain_totals_for_lines
    )
    zero_alternative_tool_rate = 100 * (
        alternative_counts[alternative_groups[0]] / domain_totals_for_lines
    )
    one_alternative_line, = alternative_ax.plot(
        x, at_least_one_alternative.to_numpy(), color="#173F6D", marker="o", markersize=4.2,
        linewidth=1.9, zorder=5, label="Tools with ≥1 alternative (%)",
    )
    twenty_alternatives_line, = alternative_ax.plot(
        x, at_least_twenty_alternatives.to_numpy(), color="#4F91C7", marker="D", markersize=3.7,
        linewidth=1.9, zorder=5, label="Tools with ≥20 alternatives (%)",
    )
    singleton_line, = alternative_ax.plot(
        x, zero_alternative_tool_rate.to_numpy(), color="#7A8792", marker="^", markersize=4.0,
        linewidth=1.6, linestyle=(0, (3, 2)), zorder=5,
        label="Tools with 0 alternatives (singleton nodes) (%)",
    )
    alternative_ax.axhline(overall_with_alternative, color="#173F6D", linewidth=1.0,
                           linestyle=(0, (4, 3)), alpha=0.8, zorder=2)
    alternative_ax.axhline(overall_with_twenty, color="#4F91C7", linewidth=1.0,
                           linestyle=(0, (4, 3)), alpha=0.9, zorder=2)
    alternative_ax.axhline(overall_with_zero_alternatives, color="#7A8792", linewidth=1.0,
                           linestyle=(0, (1.5, 2.5)), alpha=0.9, zorder=2)
    alternative_ax.annotate(
        f"Average: {overall_with_alternative:.2f}%",
        xy=(len(frame) - 0.38, overall_with_alternative), xytext=(-4, 3),
        textcoords="offset points", ha="right", va="bottom", fontsize=7.7,
        color="#173F6D", fontweight="bold",
    )
    alternative_ax.annotate(
        f"Average: {overall_with_twenty:.2f}%",
        xy=(len(frame) - 0.38, overall_with_twenty), xytext=(-4, 3),
        textcoords="offset points", ha="right", va="bottom", fontsize=7.7,
        color="#347DB5", fontweight="bold",
    )
    alternative_ax.annotate(
        f"Average: {overall_with_zero_alternatives:.2f}%",
        xy=(len(frame) - 0.38, overall_with_zero_alternatives), xytext=(-4, 3),
        textcoords="offset points", ha="right", va="bottom", fontsize=7.7,
        color="#687681", fontweight="bold",
    )
    alternative_ax.set_ylim(0, 102)
    alternative_ax.set_ylabel("Percentage of tools (%)", color="#173F6D", fontsize=10)
    alternative_ax.yaxis.set_major_formatter(FuncFormatter(lambda value, _: f"{value:.0f}%"))
    alternative_ax.tick_params(axis="y", labelsize=8.5, colors="#173F6D")
    alternative_ax.spines["top"].set_visible(False)
    alternative_ax.legend(
        handles=[one_alternative_line, twenty_alternatives_line, singleton_line],
        loc="upper center", bbox_to_anchor=(0.50, -0.185),
        ncol=3, frameon=False, fontsize=8.1, handlelength=2.8, columnspacing=2.2,
    )
    fig.savefig(output.with_suffix(".png"), dpi=350, bbox_inches="tight")
    fig.savefig(output.with_suffix(".pdf"), bbox_inches="tight")
    plt.close(fig)

    domain_totals = frame.set_index("r0")["tools"]
    domain_labels = [f"{domain}\n({domain_totals[domain] / 1000:.1f}k tools)" for domain in domain_order]
    depth_fig, heat_ax = plt.subplots(figsize=(10.5, 10.5))
    image = heat_ax.imshow(depth_matrix.to_numpy(), cmap=heatmap_cmap, vmin=0.01, vmax=heatmap_max, aspect="auto")
    for row in range(len(domain_order)):
        for column in range(len(depths)):
            value = float(depth_matrix.iloc[row, column])
            if value >= 5:
                color = "white" if value >= heatmap_max * 0.58 else PALETTE["dark"]
                heat_ax.text(column, row, f"{value:.0f}%", ha="center", va="center", fontsize=6.8, color=color)
    heat_ax.set_xticks(np.arange(len(depths)), ["D1", "D2", "D3", "D4", "D5", "D6", "D7", "D8+"])
    heat_ax.set_yticks(np.arange(len(domain_order)), domain_labels)
    heat_ax.set_xlabel("Depth", fontsize=10)
    heat_ax.tick_params(axis="x", labelsize=8.8)
    heat_ax.tick_params(axis="y", labelsize=7.8)
    for column in np.arange(-0.5, len(depths), 1):
        heat_ax.axvline(column, color="white", linewidth=0.9)
    for row in np.arange(-0.5, len(domain_order), 1):
        heat_ax.axhline(row, color="white", linewidth=0.9)
    depth_colorbar = depth_fig.colorbar(image, ax=heat_ax, fraction=0.027, pad=0.015)
    depth_colorbar.set_label("Share of tools (%)", fontsize=9)
    depth_colorbar.set_ticks(np.arange(0, heatmap_max + 1, 10))
    depth_colorbar.ax.tick_params(labelsize=8)
    depth_fig.savefig(depth_output.with_suffix(".png"), dpi=350, bbox_inches="tight")
    depth_fig.savefig(depth_output.with_suffix(".pdf"), bbox_inches="tight")
    plt.close(depth_fig)








def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, default=Path("exports/rq1-assets"))
    parser.add_argument("--version", default=None, help="Taxonomy UUID; defaults to the newest completed version.")
    args = parser.parse_args()
    workdir = Path(__file__).resolve().parents[1] / "multiagent"
    output = args.output if args.output.is_absolute() else workdir / args.output
    output.mkdir(parents=True, exist_ok=True)

    version = args.version
    if not version:
        latest = run_psql(workdir, VERSION_SQL)
        if latest.empty:
            raise SystemExit("No completed taxonomy version was found.")
        version = str(latest.loc[0, "id"])
        version_name = str(latest.loc[0, "name"])
    else:
        version_name = version

    leaf_stats = run_psql(workdir, LEAF_SQL.format(version=version))
    depth = run_psql(workdir, NODE_DEPTH_SQL.format(version=version))
    eligible_tools = int(run_psql(workdir, TOTAL_SQL.format(version=version)).loc[0, "eligible_tools"])
    for column in ("depth", "tools", "servers", "marketplaces"):
        leaf_stats[column] = pd.to_numeric(leaf_stats[column], errors="coerce").fillna(0).astype(int)
    for column in ("depth", "nodes", "leaves"):
        depth[column] = pd.to_numeric(depth[column], errors="coerce").fillna(0).astype(int)

    leaf_stats["server_group"] = pd.cut(
        leaf_stats["servers"], bins=[-1, 0, 1, 2, 5, 20, np.inf],
        labels=[item[0] for item in SERVER_BINS], right=True,
    )
    r0 = leaf_stats.groupby("r0", as_index=False).agg(
        tools=("tools", "sum"),
        leaves=("leaf_id", "count"),
        median_leaf_size=("tools", "median"),
        singleton_leaves=("tools", lambda values: int((values == 1).sum())),
    )
    r0["tool_share"] = r0["tools"] / r0["tools"].sum() * 100
    r0["singleton_leaf_share"] = r0["singleton_leaves"] / r0["leaves"] * 100
    r0 = r0.sort_values("tools", ascending=False).reset_index(drop=True)

    leaf_buckets = bucket_table(leaf_stats, "tools", BUCKETS)
    terminal_tools = int(leaf_stats["tools"].sum())
    totals = {
        "terminal_tools": terminal_tools,
        "leaf_count": len(leaf_stats),
        "eligible_tools": eligible_tools,
    }

    # Underlying RQ1 table retained as a machine-readable supplement; its key
    # statistics are already integrated into the single Figure 1 chart-table.
    rq1_table = r0.copy()
    rq1_table.insert(0, "Rank", np.arange(1, len(rq1_table) + 1))
    rq1_table = rq1_table.rename(columns={
        "r0": "Top-level domain", "tools": "Terminal-leaf tools", "tool_share": "Tool share (%)",
        "leaves": "Terminal leaves", "median_leaf_size": "Median tools/leaf",
        "singleton_leaf_share": "Singleton leaves (%)",
    })
    rq1_table["Tool share (%)"] = rq1_table["Tool share (%)"].round(2)
    rq1_table["Singleton leaves (%)"] = rq1_table["Singleton leaves (%)"].round(1)
    write_csv_and_tex(
        rq1_table,
        output / "table_rq1_functional_landscape",
        "Functional landscape by top-level MCP taxonomy domain.",
        "tab:rq1-functional-landscape",
        ["Rank", "Top-level domain", "Terminal-leaf tools", "Tool share (%)", "Terminal leaves", "Median tools/leaf", "Singleton leaves (%)"],
    )

    figure_functional_landscape(
        r0,
        leaf_stats,
        output / "figure_1_functional_landscape",
        output / "figure_2_taxonomic_depth_profile",
    )
    leaf_stats.to_csv(output / "leaf_level_statistics.csv", index=False)
    r0.to_csv(output / "r0_summary.csv", index=False)
    leaf_buckets.to_csv(output / "leaf_size_distribution.csv", index=False)
    (output / "README.md").write_text(
        f"""# Compact paper assets for RQ1

Source taxonomy version: `{version_name}` (`{version}`).

- `figure_1_functional_landscape.pdf/png`: domain volume, singleton-leaf fragmentation, and candidate functional alternatives.
- `figure_2_taxonomic_depth_profile.pdf/png`: a separate domain-by-depth heatmap of terminal-depth specialization.
- `table_rq1_functional_landscape.tex/csv/md`: supplementary source table for Figure 1.

The stacked-bar values are a **candidate-alternative proxy**: tools share a terminal leaf with at least one other tool. They should be described as candidate functional alternatives unless supported by a separate leaf-coherence audit.
""",
        encoding="utf-8",
    )
    print(f"Wrote publication assets to {output}")


if __name__ == "__main__":
    main()
