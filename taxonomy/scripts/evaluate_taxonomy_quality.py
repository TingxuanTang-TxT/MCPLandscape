#!/usr/bin/env python3
"""Reproducible taxonomy quality evaluation for the paper.

The primary sample is uniform over tools assigned to structural leaves that
contain at least two tools.  Singleton leaves are excluded only because the
same-leaf comparability question requires a distinct comparison tool.  The
script records every sampled item, prompt input, judgement, and aggregate so
that the evaluation can be audited or re-judged with another model family.
"""

from __future__ import annotations

import argparse
import csv
import io
import json
import os
from pathlib import Path
import random
import subprocess
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen


SYSTEM_PROMPT = """You are an independent evaluator of a functional taxonomy of MCP tools.
Judge only from the supplied tool specifications and taxonomy path.

Assignment correctness: answer yes only when the focal tool's primary user-facing
function belongs in the assigned leaf, including the operation and target implied by
the path. Merely sharing a topic or resource is insufficient.

Functional comparability: answer yes when the two tools perform the same primary
user-level function and compatible action family, so a user seeking that function
could consider them candidate practical alternatives. Allow ordinary adaptation of
argument names, authentication, provider identifiers, input/output formatting,
implementation, and data source. Do not require identical parameters or providers.
Answer no when they perform different operations, act on materially different target
types, or produce outcomes serving different primary goals.

Use uncertain only when the supplied specifications genuinely do not permit a
decision. Be conservative and do not infer capabilities absent from the text.
Return exactly one JSON object with a results array. Each result must contain:
sample_id, assignment (yes|no|uncertain), assignment_confidence (0..1),
comparability (yes|no|uncertain), comparability_confidence (0..1),
error_type (none|wrong_operation|wrong_target|wrong_domain|overbroad_leaf|insufficient_evidence|other),
and a concise rationale."""


def load_env(path: Path) -> None:
    if not path.exists():
        return
    for line in path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        os.environ.setdefault(key, value)


def taxonomy_index(root: dict) -> tuple[dict[str, dict], set[str]]:
    nodes: dict[str, dict] = {}
    leaves: set[str] = set()

    def visit(node: dict) -> None:
        nodes[node["id"]] = node
        children = node.get("children") or []
        if not children:
            leaves.add(node["id"])
        for child in children:
            visit(child)

    visit(root)
    return nodes, leaves


def scan_assignments(path: Path, leaf_ids: set[str]) -> tuple[dict[str, int], dict]:
    leaf_sizes: dict[str, int] = {}
    stats = {"eligible": 0, "at_structural_leaf": 0, "unresolved": 0}
    with path.open(encoding="utf-8") as handle:
        for line in handle:
            row = json.loads(line)
            stats["eligible"] += 1
            if row.get("unresolved"):
                stats["unresolved"] += 1
            leaf_id = row.get("leaf_node_id")
            if leaf_id in leaf_ids and not row.get("unresolved"):
                stats["at_structural_leaf"] += 1
                leaf_sizes[leaf_id] = leaf_sizes.get(leaf_id, 0) + 1
    return leaf_sizes, stats


def sample_assignments(path: Path, leaf_sizes: dict[str, int], sample_size: int,
                       seed: int, excluded_tool_ids: set[str] | None = None) -> list[dict]:
    rng = random.Random(seed)
    excluded_tool_ids = excluded_tool_ids or set()
    reservoir: list[dict] = []
    eligible_seen = 0
    with path.open(encoding="utf-8") as handle:
        for line in handle:
            row = json.loads(line)
            if str(row.get("tool_id")) in excluded_tool_ids:
                continue
            leaf_id = row.get("leaf_node_id")
            if row.get("unresolved") or leaf_sizes.get(leaf_id, 0) < 2:
                continue
            eligible_seen += 1
            if len(reservoir) < sample_size:
                reservoir.append(row)
            else:
                pos = rng.randrange(eligible_seen)
                if pos < sample_size:
                    reservoir[pos] = row
    if len(reservoir) != sample_size:
        raise RuntimeError(f"Only {len(reservoir)} eligible records for sample of {sample_size}")
    return reservoir


def fixed_assignments(path: Path, leaf_sizes: dict[str, int], sample_path: Path) -> list[dict]:
    prior = json.loads(sample_path.read_text(encoding="utf-8"))
    ordered_ids = [str(case["audit"]["focal_tool_id"]) for case in prior["cases"]]
    wanted = set(ordered_ids)
    current: dict[str, dict] = {}
    with path.open(encoding="utf-8") as handle:
        for line in handle:
            row = json.loads(line)
            if row.get("tool_id") in wanted:
                current[str(row["tool_id"])] = row
    return [current[tool_id] for tool_id in ordered_ids
            if tool_id in current and not current[tool_id].get("unresolved")
            and leaf_sizes.get(current[tool_id].get("leaf_node_id"), 0) >= 2]


def select_mates(assignments_path: Path, sample: list[dict], seed: int) -> list[str]:
    rng = random.Random(seed + 1)
    by_leaf: dict[str, list[int]] = {}
    for index, row in enumerate(sample):
        by_leaf.setdefault(row["leaf_node_id"], []).append(index)
    chosen: list[str | None] = [None] * len(sample)
    seen = [0] * len(sample)
    with assignments_path.open(encoding="utf-8") as handle:
        for line in handle:
            row = json.loads(line)
            indices = by_leaf.get(row.get("leaf_node_id"))
            if not indices or row.get("unresolved"):
                continue
            for index in indices:
                if row["tool_id"] == sample[index]["tool_id"]:
                    continue
                seen[index] += 1
                if rng.randrange(seen[index]) == 0:
                    chosen[index] = row["tool_id"]
    if any(value is None for value in chosen):
        raise RuntimeError("Failed to choose a distinct same-leaf comparison tool")
    return [str(value) for value in chosen]


def sql_literal(value: str) -> str:
    return "'" + value.replace("'", "''") + "'"


def fetch_tools(tool_ids: list[str]) -> dict[str, dict]:
    values = ",".join(sql_literal(value) for value in sorted(set(tool_ids)))
    query = (
        "COPY (SELECT id,name,function_signature,description,coalesce(server_name,''),"
        "coalesce(marketplace,'') FROM tools WHERE id IN (" + values + ") ORDER BY id) "
        "TO STDOUT WITH (FORMAT CSV, HEADER TRUE)"
    )
    command = [
        "docker", "compose", "exec", "-T", "postgres", "psql",
        "-U", os.environ.get("POSTGRES_USER", "mcp_taxonomy"),
        "-d", os.environ.get("POSTGRES_DB", "mcp_taxonomy"),
        "-c", query,
    ]
    completed = subprocess.run(command, check=True, capture_output=True, text=True)
    rows: dict[str, dict] = {}
    for row in csv.DictReader(io.StringIO(completed.stdout)):
        rows[row["id"]] = row
    missing = set(tool_ids) - set(rows)
    if missing:
        raise RuntimeError(f"Database is missing {len(missing)} sampled tools")
    return rows


def clipped(value: str, limit: int = 3500) -> str:
    value = value or ""
    return value if len(value) <= limit else value[:limit] + "…"


def build_cases(sample: list[dict], mates: list[str], tools: dict[str, dict],
                nodes: dict[str, dict]) -> list[dict]:
    cases = []
    for index, (assignment, mate_id) in enumerate(zip(sample, mates), start=1):
        path = []
        for node_id in assignment.get("path_node_ids") or []:
            node = nodes.get(node_id) or {}
            path.append({
                "name": node.get("name", ""),
                "definition": clipped(node.get("definition", ""), 900),
                "splitting_dimension": node.get("splitting_dimension"),
            })
        focal = tools[assignment["tool_id"]]
        mate = tools[mate_id]
        cases.append({
            "sample_id": index,
            "focal_tool": {
                "name": focal["name"],
                "description": clipped(focal["description"]),
                "function_signature": clipped(focal["function_signature"]),
            },
            "assigned_path": path,
            "comparison_tool_from_same_leaf": {
                "name": mate["name"],
                "description": clipped(mate["description"]),
                "function_signature": clipped(mate["function_signature"]),
            },
            "audit": {
                "focal_tool_id": assignment["tool_id"],
                "comparison_tool_id": mate_id,
                "leaf_node_id": assignment["leaf_node_id"],
                "leaf_node_name": assignment["leaf_node_name"],
            },
        })
    return cases


def request_openai(model: str, cases: list[dict]) -> tuple[list[dict], dict]:
    body = {
        "model": model,
        "messages": [
            {"role": "developer", "content": SYSTEM_PROMPT},
            {"role": "user", "content": json.dumps({"cases": cases}, ensure_ascii=False)},
        ],
        "response_format": {"type": "json_object"},
        "reasoning_effort": "none",
        "verbosity": "low",
        "max_completion_tokens": 5000,
    }
    request = Request(
        "https://api.openai.com/v1/chat/completions",
        data=json.dumps(body, ensure_ascii=False).encode(),
        headers={"Authorization": f"Bearer {os.environ['OPENAI_API_KEY']}",
                 "Content-Type": "application/json"},
        method="POST",
    )
    error: Exception | None = None
    for attempt in range(5):
        try:
            with urlopen(request, timeout=180) as response:
                raw = json.loads(response.read())
            content = raw["choices"][0]["message"]["content"]
            parsed = json.loads(content)
            return parsed["results"], raw.get("usage") or {}
        except (HTTPError, URLError, TimeoutError, OSError, KeyError,
                json.JSONDecodeError) as exc:
            error = exc
            time.sleep(min(2 ** attempt, 16))
    raise RuntimeError(f"Judge request failed after retries: {error}")


def judge_all(model: str, cases: list[dict], batch_size: int, workers: int,
              checkpoint: Path) -> tuple[list[dict], dict]:
    existing: dict[int, dict] = {}
    usage = {"prompt_tokens": 0, "completion_tokens": 0, "cached_tokens": 0}
    if checkpoint.exists():
        saved = json.loads(checkpoint.read_text(encoding="utf-8"))
        existing = {int(row["sample_id"]): row for row in saved.get("results", [])}
        usage.update(saved.get("usage") or {})
    batches = [
        [case for case in cases[start:start + batch_size]
         if case["sample_id"] not in existing]
        for start in range(0, len(cases), batch_size)
    ]
    batches = [batch for batch in batches if batch]
    with ThreadPoolExecutor(max_workers=workers) as pool:
        futures = {pool.submit(request_openai, model, batch): batch for batch in batches}
        for future in as_completed(futures):
            rows, batch_usage = future.result()
            for row in rows:
                existing[int(row["sample_id"])] = row
            usage["prompt_tokens"] += int(batch_usage.get("prompt_tokens") or 0)
            usage["completion_tokens"] += int(batch_usage.get("completion_tokens") or 0)
            details = batch_usage.get("prompt_tokens_details") or {}
            usage["cached_tokens"] += int(details.get("cached_tokens") or 0)
            checkpoint.write_text(json.dumps({
                "model": model, "results": list(existing.values()), "usage": usage,
            }, ensure_ascii=False, indent=2), encoding="utf-8")
            print(f"judged {len(existing)}/{len(cases)}", flush=True)
    return [existing[i] for i in sorted(existing)], usage


def wilson(successes: int, total: int) -> list[float]:
    if total == 0:
        return [0.0, 0.0]
    z = 1.959963984540054
    p = successes / total
    denominator = 1 + z * z / total
    centre = (p + z * z / (2 * total)) / denominator
    radius = z * ((p * (1 - p) / total + z * z / (4 * total * total)) ** 0.5) / denominator
    return [100 * (centre - radius), 100 * (centre + radius)]


def aggregate(results: list[dict], stats: dict, leaf_sizes: dict[str, int]) -> dict:
    def metric(field: str) -> dict:
        counts = {value: sum(row.get(field) == value for row in results)
                  for value in ("yes", "no", "uncertain")}
        decided = counts["yes"] + counts["no"]
        return {
            "counts": counts,
            "strict_percentage": 100 * counts["yes"] / len(results),
            "decided_percentage": 100 * counts["yes"] / decided if decided else 0,
            "wilson_95_strict": wilson(counts["yes"], len(results)),
        }
    return {
        "eligible_tools": stats["eligible"],
        "tools_reaching_structural_leaf": stats["at_structural_leaf"],
        "leaf_reach_percentage": 100 * stats["at_structural_leaf"] / stats["eligible"],
        "unresolved_tools": stats["unresolved"],
        "nonempty_structural_leaves": len(leaf_sizes),
        "sample_size": len(results),
        "sample_population": "uniform over resolved tools in structural leaves of size >=2",
        "assignment_precision": metric("assignment"),
        "leaf_comparability": metric("comparability"),
        "error_types": {
            key: sum(row.get("error_type") == key for row in results)
            for key in sorted({str(row.get("error_type")) for row in results})
        },
    }


def write_blinded_author_sheet(cases: list[dict], output: Path, seed: int,
                               subset_size: int = 100) -> None:
    selected = list(cases)
    random.Random(seed + 2).shuffle(selected)
    selected = selected[:min(subset_size, len(selected))]
    columns = [
        "sample_id", "focal_tool_name", "focal_description", "focal_signature",
        "assigned_path", "comparison_tool_name", "comparison_description",
        "comparison_signature", "assignment_yes_no_uncertain",
        "comparability_yes_no_uncertain", "error_type", "notes",
    ]
    with output.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=columns)
        writer.writeheader()
        for case in selected:
            focal = case["focal_tool"]
            comparison = case["comparison_tool_from_same_leaf"]
            writer.writerow({
                "sample_id": case["sample_id"],
                "focal_tool_name": focal["name"],
                "focal_description": focal["description"],
                "focal_signature": focal["function_signature"],
                "assigned_path": " > ".join(node["name"] for node in case["assigned_path"]),
                "comparison_tool_name": comparison["name"],
                "comparison_description": comparison["description"],
                "comparison_signature": comparison["function_signature"],
                "assignment_yes_no_uncertain": "",
                "comparability_yes_no_uncertain": "",
                "error_type": "",
                "notes": "",
            })


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--export", default="exports/classifier-only-large-scale-tools")
    parser.add_argument("--output", default="exports/taxonomy-quality-evaluation")
    parser.add_argument("--sample-size", type=int, default=300)
    parser.add_argument("--seed", type=int, default=20261002)
    parser.add_argument("--model", default="gpt-5.6-terra")
    parser.add_argument("--batch-size", type=int, default=5)
    parser.add_argument("--workers", type=int, default=8)
    parser.add_argument("--fixed-sample", help="reuse focal tool IDs from an earlier evaluation_sample.json")
    parser.add_argument(
        "--fixed-sample-limit", type=int,
        help="use only the first N cases from the seeded order in --fixed-sample",
    )
    parser.add_argument("--exclude-sample", help="exclude focal tool IDs from an earlier evaluation_sample.json")
    args = parser.parse_args()

    project = Path(__file__).resolve().parents[1]
    os.chdir(project)
    load_env(project / ".env")
    export = project / args.export
    output = project / args.output
    output.mkdir(parents=True, exist_ok=True)
    taxonomy = json.loads((export / "taxonomy.json").read_text(encoding="utf-8"))
    nodes, leaf_ids = taxonomy_index(taxonomy["root"])
    assignments_path = export / "assignments.jsonl"
    leaf_sizes, stats = scan_assignments(assignments_path, leaf_ids)
    excluded_tool_ids: set[str] = set()
    if args.exclude_sample:
        excluded = json.loads(Path(args.exclude_sample).read_text(encoding="utf-8"))
        excluded_tool_ids = {
            str(case["audit"]["focal_tool_id"]) for case in excluded.get("cases", [])
        }
    sample = (
        fixed_assignments(assignments_path, leaf_sizes, Path(args.fixed_sample))
        if args.fixed_sample else
        sample_assignments(
            assignments_path, leaf_sizes, args.sample_size, args.seed, excluded_tool_ids
        )
    )
    if args.fixed_sample_limit is not None:
        sample = sample[:args.fixed_sample_limit]
    mates = select_mates(assignments_path, sample, args.seed)
    tools = fetch_tools([row["tool_id"] for row in sample] + mates)
    cases = build_cases(sample, mates, tools, nodes)
    (output / "evaluation_sample.json").write_text(json.dumps({
        "seed": args.seed,
        "sampling_frame": "resolved tool assignments to structural leaves with >=2 tools",
        "cases": cases,
    }, ensure_ascii=False, indent=2), encoding="utf-8")
    write_blinded_author_sheet(cases, output / "author_1_blinded_labels.csv", args.seed)
    write_blinded_author_sheet(cases, output / "author_2_blinded_labels.csv", args.seed)
    results, usage = judge_all(
        args.model, cases, args.batch_size, args.workers, output / "judge_results.json"
    )
    by_id = {case["sample_id"]: case for case in cases}
    evidence = []
    for result in results:
        evidence.append({**by_id[int(result["sample_id"])], "judgement": result})
    (output / "evaluation_evidence.jsonl").write_text(
        "".join(json.dumps(row, ensure_ascii=False) + "\n" for row in evidence),
        encoding="utf-8",
    )
    summary = aggregate(results, stats, leaf_sizes)
    if args.fixed_sample:
        original = json.loads(Path(args.fixed_sample).read_text(encoding="utf-8"))
        cohort_size = (
            min(len(original.get("cases", [])), args.fixed_sample_limit)
            if args.fixed_sample_limit is not None
            else len(original.get("cases", []))
        )
        assignment_yes = sum(row.get("assignment") == "yes" for row in results)
        comparability_yes = sum(row.get("comparability") == "yes" for row in results)
        summary["fixed_cohort"] = {
            "seeded_cohort_size": cohort_size,
            "resolved_tools_with_distinct_same_leaf_mate": len(results),
            "tools_without_an_evaluable_current_same_leaf_pair": cohort_size - len(results),
            "conservative_assignment_precision_percentage": (
                100 * assignment_yes / cohort_size if cohort_size else 0
            ),
            "conservative_leaf_comparability_percentage": (
                100 * comparability_yes / cohort_size if cohort_size else 0
            ),
            "denominator_policy": (
                "All tools in the original seeded cohort remain in the denominator; "
                "tools that are unresolved or lack a distinct current same-leaf mate "
                "are not credited as successes."
            ),
        }
    summary.update({"judge_model": args.model, "seed": args.seed, "usage": usage})
    (output / "summary.json").write_text(
        json.dumps(summary, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    print(json.dumps(summary, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
