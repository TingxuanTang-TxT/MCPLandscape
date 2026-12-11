#!/usr/bin/env python3
"""Prepare controlled MCP-Atlas conditions and score their tool-call traces."""

from __future__ import annotations

import argparse
import ast
import csv
import json
import math
from collections import defaultdict
from pathlib import Path
from statistics import mean
from typing import Any, Iterable

import pandas as pd


def parse_json_or_literal(raw: str) -> Any:
    try:
        return json.loads(raw)
    except json.JSONDecodeError:
        normalized = raw.replace("\r\n", "\n").replace("\r", "\n").replace("\n", "\\n")
        return ast.literal_eval(normalized)


def reference_tools(trajectory_raw: str) -> list[str]:
    result: list[str] = []
    for message in parse_json_or_literal(trajectory_raw):
        for call in message.get("tool_calls", []) or []:
            name = (call.get("function") or {}).get("name") or call.get("name")
            if name:
                result.append(name)
    return result


def load_mapping(path: Path | None) -> dict[str, str]:
    if path is None:
        return {}
    with path.open(newline="", encoding="utf-8") as handle:
        rows = list(csv.DictReader(handle))
    mapping = {row["tool_name"].strip(): row["taxonomy_path"].strip() for row in rows}
    if "" in mapping or any(not value for value in mapping.values()):
        raise ValueError("taxonomy mapping contains a blank tool name or path")
    return mapping


def tool_name(tool: Any) -> str:
    if isinstance(tool, str):
        return tool
    if isinstance(tool, dict) and tool.get("name"):
        return str(tool["name"])
    raise ValueError(f"Unsupported ENABLED_TOOLS entry: {tool!r}")


def prepare(dataset: Path, mapping_path: Path, output_dir: Path) -> None:
    frame = pd.read_parquet(dataset)
    mapping = load_mapping(mapping_path)
    output_dir.mkdir(parents=True, exist_ok=True)
    handles = {
        "baseline": (output_dir / "baseline.jsonl").open("w", encoding="utf-8"),
        "taxonomy": (output_dir / "taxonomy.jsonl").open("w", encoding="utf-8"),
    }
    try:
        for row in frame.itertuples(index=False):
            tools = parse_json_or_literal(row.ENABLED_TOOLS)
            names = [tool_name(tool) for tool in tools]
            base = {
                "task_id": row.TASK,
                "prompt": row.PROMPT,
                "enabled_tools": tools,
                "organization": [{"tool_name": name} for name in names],
            }
            tax = dict(base)
            tax["organization"] = [
                {"tool_name": name, "taxonomy_path": mapping.get(name, "UNMAPPED")}
                for name in names
            ]
            handles["baseline"].write(json.dumps(base, ensure_ascii=False) + "\n")
            handles["taxonomy"].write(json.dumps(tax, ensure_ascii=False) + "\n")
    finally:
        for handle in handles.values():
            handle.close()
    missing = sorted(
        {tool_name(tool) for raw in frame.ENABLED_TOOLS for tool in parse_json_or_literal(raw)}
        - mapping.keys()
    )
    (output_dir / "unmapped_tools.txt").write_text("\n".join(missing) + "\n", encoding="utf-8")
    print(f"Wrote paired manifests for {len(frame)} tasks; {len(missing)} tools are unmapped")


def normalize_call(call: Any) -> str:
    if isinstance(call, str):
        return call
    if isinstance(call, dict):
        return str((call.get("function") or {}).get("name") or call.get("name") or call.get("tool_name") or "")
    return ""


def load_results(path: Path) -> dict[str, dict[str, Any]]:
    records: dict[str, dict[str, Any]] = {}
    with path.open(encoding="utf-8") as handle:
        for line_number, line in enumerate(handle, start=1):
            if not line.strip():
                continue
            row = json.loads(line)
            task_id = str(row["task_id"])
            if task_id in records:
                raise ValueError(f"Duplicate task_id {task_id} in {path}:{line_number}")
            row["tool_calls"] = [name for call in row.get("tool_calls", []) if (name := normalize_call(call))]
            records[task_id] = row
    return records


def task_metrics(calls: list[str], required_sequence: list[str]) -> dict[str, float]:
    required = set(required_sequence)
    used_required = required.intersection(calls)
    correct_calls = sum(call in required for call in calls)
    first = next((index for index, call in enumerate(calls, start=1) if call in required), None)
    return {
        "discovery_precision": correct_calls / len(calls) if calls else 0.0,
        "discovery_recall": len(used_required) / len(required) if required else 1.0,
        "calls_to_first_correct": float(first) if first is not None else math.nan,
        "total_tool_calls": float(len(calls)),
    }


def score_condition(frame: pd.DataFrame, results: dict[str, dict[str, Any]], condition: str) -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    for datum in frame.itertuples(index=False):
        result = results.get(datum.TASK)
        if result is None:
            continue
        metrics = task_metrics(result["tool_calls"], reference_tools(datum.TRAJECTORY))
        claims_total = len(parse_json_or_literal(datum.GTFA_CLAIMS))
        coverage = result.get("claim_coverage")
        if coverage is None and "matched_claims" in result:
            coverage = float(result["matched_claims"]) / claims_total if claims_total else 1.0
        rows.append({"task_id": datum.TASK, "condition": condition, **metrics, "claim_coverage": coverage})
    return rows


def aggregate(rows: Iterable[dict[str, Any]]) -> dict[str, Any]:
    rows = list(rows)
    output: dict[str, Any] = {"n": len(rows)}
    for key in ("discovery_precision", "discovery_recall", "calls_to_first_correct", "total_tool_calls"):
        values = [float(row[key]) for row in rows if not math.isnan(float(row[key]))]
        output[key] = mean(values) if values else None
    coverage = [float(row["claim_coverage"]) for row in rows if row.get("claim_coverage") is not None]
    output["mean_claim_coverage"] = mean(coverage) if coverage else None
    output["pass_at_0.75"] = mean(value >= 0.75 for value in coverage) if coverage else None
    return output


def score(dataset: Path, baseline: Path, taxonomy: Path, output_dir: Path) -> None:
    frame = pd.read_parquet(dataset)
    all_rows = score_condition(frame, load_results(baseline), "baseline")
    all_rows += score_condition(frame, load_results(taxonomy), "taxonomy")
    grouped: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for row in all_rows:
        grouped[row["condition"]].append(row)
    summary = {condition: aggregate(rows) for condition, rows in grouped.items()}
    output_dir.mkdir(parents=True, exist_ok=True)
    pd.DataFrame(all_rows).to_csv(output_dir / "per_task_metrics.csv", index=False)
    (output_dir / "summary.json").write_text(json.dumps(summary, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(summary, indent=2))


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser()
    parser.add_argument("--dataset", type=Path, default=Path(__file__).resolve().parents[1] / "data" / "collected" / "mcp_atlas" / "MCP-Atlas.parquet")
    sub = parser.add_subparsers(dest="command", required=True)
    prep = sub.add_parser("prepare", help="Create paired, order-preserving experiment manifests")
    prep.add_argument("--mapping", type=Path, required=True)
    prep.add_argument("--output-dir", type=Path, default=Path("manifests"))
    scoring = sub.add_parser("score", help="Compare two JSONL tool-call result files")
    scoring.add_argument("--baseline-results", type=Path, required=True)
    scoring.add_argument("--taxonomy-results", type=Path, required=True)
    scoring.add_argument("--output-dir", type=Path, default=Path("results"))
    return parser


def main() -> None:
    args = build_parser().parse_args()
    if args.command == "prepare":
        prepare(args.dataset, args.mapping, args.output_dir)
    else:
        score(args.dataset, args.baseline_results, args.taxonomy_results, args.output_dir)


if __name__ == "__main__":
    main()
