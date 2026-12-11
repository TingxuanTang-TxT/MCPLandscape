#!/usr/bin/env python3
"""Revert a recorded batch of additive quality-refinement leaf splits."""

import argparse
import json
import os

import psycopg


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--summary", required=True)
    parser.add_argument("--run", default="large-scale-tools")
    args = parser.parse_args()
    report = json.load(open(args.summary, encoding="utf-8"))["report"]
    node_ids = [row["node_id"] for row in report if row.get("status") == "applied"]
    with psycopg.connect(os.environ["DATABASE_URL"]) as conn:
        version_id = conn.execute(
            "SELECT id FROM taxonomy_versions WHERE name=%s", (args.run,)
        ).fetchone()[0]
        for node_id in node_ids:
            # All records attached to the additive children cascade with them.
            conn.execute(
                "DELETE FROM taxonomy_nodes WHERE version_id=%s AND parent_id=%s",
                (version_id, node_id),
            )
            conn.execute(
                "DELETE FROM assignments WHERE version_id=%s AND parent_node_id=%s "
                "AND source='quality_structural_refinement'",
                (version_id, node_id),
            )
            conn.execute(
                "UPDATE taxonomy_nodes SET status='terminal', splitting_dimension=NULL, "
                "dimension_definition=NULL WHERE version_id=%s AND id=%s",
                (version_id, node_id),
            )
        conn.commit()
    print(json.dumps({"reverted": len(node_ids)}))


if __name__ == "__main__":
    main()
