#!/usr/bin/env python3
"""Revert applied existing-leaf moves recorded by a quality repair report."""

from __future__ import annotations

import argparse
import importlib.util
import json
import os
from pathlib import Path

import psycopg
from psycopg.rows import dict_row


def load_repair_module(path: Path):
    spec = importlib.util.spec_from_file_location("quality_repair", path)
    module = importlib.util.module_from_spec(spec)
    assert spec and spec.loader
    spec.loader.exec_module(module)
    return module


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--taxonomy", required=True)
    parser.add_argument("--report", required=True)
    parser.add_argument("--run", default="large-scale-tools")
    args = parser.parse_args()

    project = Path(__file__).resolve().parents[1]
    repair = load_repair_module(project / "scripts/refine_quality_evaluation_sample.py")
    taxonomy = json.loads(Path(args.taxonomy).read_text(encoding="utf-8"))
    _nodes, paths, leaves = repair.taxonomy_index(taxonomy["root"])
    rows = [json.loads(line) for line in Path(args.report).read_text(encoding="utf-8").splitlines()]
    rows = [row for row in rows if row.get("applied_action") in {"rehome", "forced_rehome"}]

    reverted = 0
    with psycopg.connect(os.environ["DATABASE_URL"], row_factory=dict_row) as conn:
        version = conn.execute(
            "SELECT id FROM taxonomy_versions WHERE name=%s", (args.run,)
        ).fetchone()
        if not version:
            raise ValueError(f"taxonomy version not found: {args.run}")
        version_id = version["id"]
        for row in reversed(rows):
            tool_id = str(row["tool_id"])
            original = str(row["source_leaf_id"])
            current = repair.source_leaf(conn, version_id, tool_id, leaves)
            if current is None or original not in leaves or current == original:
                continue
            repair.move_tool(
                conn, version_id, tool_id, current, original, paths, 1.0,
                "reverted quality-evaluation rehome after fixed-cohort regression",
            )
            reverted += 1
        conn.execute("""
          UPDATE taxonomy_nodes n SET tool_count=coalesce(c.cnt,0)
          FROM (SELECT n2.id,count(m.tool_id)::bigint AS cnt FROM taxonomy_nodes n2
                LEFT JOIN node_memberships m ON m.node_id=n2.id
                WHERE n2.version_id=%s GROUP BY n2.id) c
          WHERE n.id=c.id AND n.version_id=%s
        """, (version_id, version_id))
        conn.commit()
    print(json.dumps({"recorded_moves": len(rows), "reverted_moves": reverted}, indent=2))


if __name__ == "__main__":
    main()
