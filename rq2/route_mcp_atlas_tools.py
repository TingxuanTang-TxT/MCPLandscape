#!/usr/bin/env python3
"""Route newly ingested MCP-Atlas tools through an existing frozen taxonomy."""

from __future__ import annotations

import argparse
import json

from mcp_taxonomy_platform.agent_registry import TaxonomyAgents
from mcp_taxonomy_platform.bfs_orchestration_engine import _route_existing_subtree
from mcp_taxonomy_platform.model_api_client import LLM
from mcp_taxonomy_platform.platform_settings import Settings
from mcp_taxonomy_platform.postgres_database import connect
from mcp_taxonomy_platform.taxonomy_exporter import resolve_version


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--run", default="large-scale-tools")
    parser.add_argument("--config", default="/app/config.example.json")
    parser.add_argument("--marketplace", default="MCP-Atlas")
    args = parser.parse_args()
    settings = Settings.load(args.config)
    llm = LLM(
        settings.api_base_url,
        settings.model,
        settings.embedding_model,
        False,
        settings.batch_poll_seconds,
        settings.batch_timeout_seconds,
    )
    agents = TaxonomyAgents.from_llm(llm)
    with connect() as conn:
        version = resolve_version(conn, args.run)
        root = conn.execute(
            "SELECT id FROM taxonomy_nodes WHERE version_id=%s AND parent_id IS NULL",
            (version["id"],),
        ).fetchone()
        rows = conn.execute(
            """
            SELECT t.id,t.function_signature,t.description,(t.embedding IS NOT NULL) has_embedding
            FROM tools t
            WHERE t.marketplace=%s
              AND NOT EXISTS (
                SELECT 1 FROM node_memberships m JOIN taxonomy_nodes n ON n.id=m.node_id
                WHERE m.version_id=%s AND m.tool_id=t.id
                  AND NOT EXISTS (SELECT 1 FROM taxonomy_nodes c WHERE c.parent_id=n.id)
              )
            ORDER BY t.id
            """,
            (args.marketplace, version["id"]),
        ).fetchall()
        tools = [dict(row) for row in rows]
        _route_existing_subtree(
            conn, version["id"], root["id"], tools, agents, settings, synchronous=True
        )
        conn.commit()
        unresolved = conn.execute(
            """
            SELECT count(DISTINCT t.id) n FROM tools t
            WHERE t.marketplace=%s AND NOT EXISTS (
              SELECT 1 FROM node_memberships m JOIN taxonomy_nodes n ON n.id=m.node_id
              WHERE m.version_id=%s AND m.tool_id=t.id
                AND NOT EXISTS (SELECT 1 FROM taxonomy_nodes c WHERE c.parent_id=n.id)
            )
            """,
            (args.marketplace, version["id"]),
        ).fetchone()["n"]
    print(json.dumps({
        "version_id": str(version["id"]),
        "tools_considered": len(tools),
        "unresolved_after_routing": int(unresolved),
    }, indent=2))


if __name__ == "__main__":
    main()

