"""Backfill immutable router vectors for a frozen classifier-only taxonomy."""

from __future__ import annotations

from .embedding_semantics import routing_category_embedding_text
from .model_api_client import LLM
from .postgres_database import audit, connect, record_usage
from .platform_settings import Settings
from .taxonomy_exporter import resolve_version


def backfill_category_vectors(version: str | None, settings: Settings) -> dict:
    """Add missing category vectors without changing taxonomy or assignments.

    This is deliberately additive: existing vectors, existing assignments, and
    all queued/running classifier jobs are left intact.  It is safe to repeat;
    a later invocation only embeds categories that are still missing.
    """
    llm = LLM(settings.api_base_url, settings.model, settings.embedding_model)
    with connect() as conn:
        selected = resolve_version(conn, version)
        version_id = selected["id"]
        nodes = conn.execute("""
          SELECT id,name,definition,design
          FROM taxonomy_nodes
          WHERE version_id=%s AND design IS NOT NULL AND status <> 'terminal'
          ORDER BY depth,id
        """, (version_id,)).fetchall()
        present = {
            (str(row["node_id"]), str(row["category_key"]))
            for row in conn.execute("""
              SELECT cv.node_id,cv.category_key
              FROM category_vectors cv
              JOIN taxonomy_nodes n ON n.id=cv.node_id
              WHERE n.version_id=%s
            """, (version_id,)).fetchall()
        }

        missing: list[tuple[dict, dict]] = []
        for row in nodes:
            node = dict(row)
            design = dict(node.get("design") or {})
            for category in design.get("categories") or []:
                key = str(category.get("key") or "").strip()
                if key and (str(node["id"]), key) not in present:
                    missing.append((node, dict(category)))

        inserted = 0
        for start in range(0, len(missing), settings.embedding_batch_size):
            batch = missing[start:start + settings.embedding_batch_size]
            vectors = llm.embed(
                [routing_category_embedding_text(node, category) for node, category in batch],
                "category_router_backfill",
            )
            if len(vectors) != len(batch):
                raise RuntimeError("category-router backfill embedding response count mismatch")
            with conn.cursor() as cursor:
                cursor.executemany("""
                  INSERT INTO category_vectors(node_id,category_key,embedding)
                  VALUES(%s,%s,%s)
                  ON CONFLICT(node_id,category_key) DO NOTHING
                """, [
                    (node["id"], str(category["key"]), vector)
                    for (node, category), vector in zip(batch, vectors)
                ])
            inserted += len(batch)
            record_usage(conn, llm.drain_usage(), version_id=version_id, settings=settings)
            conn.commit()

        audit(conn, version_id, None, "router", "category_vectors_backfilled", {
            "nodes_considered": len(nodes),
            "category_vectors_added": inserted,
            "category_vectors_already_present": len(present),
        })
        conn.commit()
        return {
            "version_id": str(version_id),
            "name": selected["name"],
            "nodes_considered": len(nodes),
            "category_vectors_added": inserted,
            "category_vectors_already_present": len(present),
        }
