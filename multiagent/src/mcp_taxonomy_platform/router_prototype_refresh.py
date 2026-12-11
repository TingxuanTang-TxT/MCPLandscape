"""Refresh router category prototypes from completed high-confidence assignments."""

from __future__ import annotations

from .bfs_orchestration_engine import _refresh_category_prototypes
from .platform_settings import Settings
from .postgres_database import connect
from .taxonomy_exporter import resolve_version


def refresh_category_prototypes(version: str | None, settings: Settings) -> dict:
    """Blend frozen definitions with trusted LLM assignment centroids.

    This is an additive routing optimisation.  It changes category vectors only;
    it never changes a taxonomy node, a tool assignment, or review state.
    """
    with connect() as conn:
        selected = resolve_version(conn, version)
        version_id = selected["id"]
        nodes = conn.execute("""
          SELECT n.id,n.design
          FROM taxonomy_nodes n
          WHERE n.version_id=%s AND n.design IS NOT NULL
            AND EXISTS(SELECT 1 FROM category_vectors cv WHERE cv.node_id=n.id)
          ORDER BY n.depth,n.id
        """, (version_id,)).fetchall()
        updated = 0
        for index, node in enumerate(nodes, start=1):
            updated += _refresh_category_prototypes(
                conn,
                {"version_id": version_id},
                node["id"],
                dict(node["design"] or {}),
                settings,
                assignment_source="llm",
            )
            if index % 100 == 0:
                conn.commit()
        conn.commit()
        return {
            "version_id": str(version_id),
            "name": selected["name"],
            "nodes_considered": len(nodes),
            "category_prototypes_refreshed": updated,
            "assignment_source": "llm",
        }
