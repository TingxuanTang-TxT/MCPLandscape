#!/usr/bin/env python3
"""Retry failed whole-leaf quality repairs with design then batched classification."""

from __future__ import annotations

import argparse
import importlib.util
import json
import os
from pathlib import Path

import psycopg
from psycopg.rows import dict_row


def load_module(path: Path):
    spec = importlib.util.spec_from_file_location("broad_quality_refiner", path)
    if spec is None or spec.loader is None:
        raise RuntimeError(f"cannot import {path}")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def main() -> None:
    parser = argparse.ArgumentParser()
    source = parser.add_mutually_exclusive_group(required=True)
    source.add_argument("--reviews")
    source.add_argument(
        "--evidence",
        help=("taxonomy-quality evaluation_evidence.jsonl; selects unique leaves "
              "whose focal assignment is correct but same-leaf comparability failed"),
    )
    parser.add_argument("--output", required=True)
    parser.add_argument("--run", default="large-scale-tools")
    parser.add_argument("--model", default="gpt-5.6-luna")
    parser.add_argument("--maximum-tools", type=int, default=100)
    parser.add_argument("--minimum-tools", type=int, default=2)
    parser.add_argument("--design-sample-limit", type=int, default=180)
    parser.add_argument("--list-only", action="store_true")
    parser.add_argument("--apply", action="store_true")
    args = parser.parse_args()

    here = Path(__file__).resolve().parent
    broad = load_module(here / "refine_broad_quality_leaves.py")
    output = Path(args.output)
    output.mkdir(parents=True, exist_ok=True)
    if args.evidence:
        evidence = [json.loads(line) for line in Path(args.evidence).read_text().splitlines()
                    if line.strip()]
        unique: dict[str, dict] = {}
        for row in evidence:
            judgement = row.get("judgement") or {}
            if judgement.get("assignment") == "yes" and judgement.get("comparability") != "yes":
                leaf_id = str(row["audit"]["leaf_node_id"])
                unique.setdefault(leaf_id, {
                    "leaf_node_id": leaf_id,
                    "review_valid": False,
                    "quality_rationale": judgement.get("rationale"),
                })
        targets = list(unique.values())
    else:
        reviews = [json.loads(line) for line in Path(args.reviews).read_text().splitlines()
                   if line.strip()]
        targets = [row for row in reviews if not row.get("review_valid")]
    report = []

    with psycopg.connect(os.environ["DATABASE_URL"], row_factory=dict_row) as conn:
        version = conn.execute(
            "SELECT id FROM taxonomy_versions WHERE name=%s", (args.run,)
        ).fetchone()
        if not version:
            raise ValueError("taxonomy version not found")
        version_id = version["id"]
        for position, target in enumerate(targets, start=1):
            node_id = str(target["leaf_node_id"])
            node = conn.execute(
                "SELECT * FROM taxonomy_nodes WHERE id=%s AND version_id=%s", (node_id, version_id)
            ).fetchone()
            if not node:
                continue
            child_count = conn.execute(
                "SELECT count(*) AS n FROM taxonomy_nodes WHERE parent_id=%s", (node_id,)
            ).fetchone()["n"]
            if child_count:
                report.append({"node_id": node_id, "status": "already_split"})
                continue
            tools = conn.execute(
                """SELECT t.id,t.name,t.description,t.function_signature
                   FROM node_memberships m JOIN tools t ON t.id=m.tool_id
                   WHERE m.node_id=%s ORDER BY t.id""", (node_id,)
            ).fetchall()
            if args.list_only:
                report.append({"node_id": node_id, "name": node["name"],
                               "status": "listed", "tools": len(tools)})
                continue
            if not args.minimum_tools <= len(tools) <= args.maximum_tools:
                report.append({"node_id": node_id, "status": "size_out_of_scope", "tools": len(tools)})
                continue
            maximum = min(12, max(4, round(len(tools) ** 0.5 / 2)))
            config = {
                "name": node["name"],
                "definition": node["definition"],
                "dimension": "Core interchangeable function",
                "minimum": 2,
                "maximum": maximum,
            }
            try:
                # Category design needs a representative view of a large leaf, while
                # classification still covers every member. Even spacing is deterministic
                # and avoids silently changing the fixed evaluation cohort.
                if len(tools) > args.design_sample_limit:
                    step = len(tools) / args.design_sample_limit
                    design_tools = [tools[min(int(i * step), len(tools) - 1)]
                                    for i in range(args.design_sample_limit)]
                else:
                    design_tools = tools
                categories = broad.design(args.model, node, design_tools, config)
                assignments = broad.classify(args.model, tools, categories)
                plan = {"node_id": node_id, "config": config, "categories": categories,
                        "assignments": assignments}
                (output / f"{node_id}-plan.json").write_text(
                    json.dumps(plan, ensure_ascii=False, indent=2), encoding="utf-8"
                )
                if args.apply:
                    item = broad.apply_split(
                        conn, version_id, node, config, categories, assignments
                    )
                    conn.commit()
                    item["status"] = "applied"
                else:
                    item = {"node_id": node_id, "status": "planned", "tools": len(tools)}
                report.append(item)
            except Exception as exc:
                conn.rollback()
                report.append({"node_id": node_id, "status": "error", "error": str(exc)})
            print(f"processed {position}/{len(targets)}", flush=True)

    summary = {
        "targets": len(targets),
        "applied": sum(row.get("status") == "applied" for row in report),
        "errors": sum(row.get("status") == "error" for row in report),
        "report": report,
    }
    (output / "summary.json").write_text(
        json.dumps(summary, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    print(json.dumps({k: v for k, v in summary.items() if k != "report"}, indent=2))


if __name__ == "__main__":
    main()
