"""Fast, conservative routing from a frozen taxonomy to terminal nodes.

The normal classifier traverses a supplied taxonomy one parent at a time.  On
million-tool inputs that is deliberately accurate but expensive: a tool can
reach the model once for every rank.  This module adds an *opt-in* data-plane
shortcut.  It embeds each complete root-to-leaf definition once, retrieves the
nearest leaves with pgvector/HNSW, and writes the entire ancestry path only
when the nearest leaf clears conservative similarity and margin thresholds.

Anything ambiguous is intentionally left untouched.  When the ordinary queue
is resumed it follows the existing classifier/LLM path, so the shortcut never
turns an uncertain vector match into a forced category.
"""

from __future__ import annotations

import hashlib
from collections import defaultdict

import numpy as np

from .bfs_orchestration_engine import _enqueue, _float32_vector
from .model_api_client import LLM
from .postgres_database import audit, connect, record_usage
from .platform_settings import Settings
from .taxonomy_exporter import resolve_version


def _leaf_rows(conn, version_id):
    return conn.execute("""
      SELECT n.id,n.parent_id,n.category_key,n.name,n.definition,n.depth,
        n.splitting_dimension,n.dimension_definition
      FROM taxonomy_nodes n
      WHERE n.version_id=%s
        AND NOT EXISTS(SELECT 1 FROM taxonomy_nodes child WHERE child.parent_id=n.id)
      ORDER BY n.depth,n.id
    """, (version_id,)).fetchall()


def _paths(conn, leaf_ids: list[str]) -> dict[str, list[dict]]:
    if not leaf_ids:
        return {}
    rows = conn.execute("""
      WITH RECURSIVE ancestry AS (
        SELECT n.id AS leaf_id,n.id,n.parent_id,n.category_key,n.name,n.definition,
          n.depth,n.splitting_dimension,n.dimension_definition
        FROM taxonomy_nodes n WHERE n.id=ANY(%s)
        UNION ALL
        SELECT a.leaf_id,p.id,p.parent_id,p.category_key,p.name,p.definition,
          p.depth,p.splitting_dimension,p.dimension_definition
        FROM ancestry a JOIN taxonomy_nodes p ON p.id=a.parent_id
      )
      SELECT * FROM ancestry ORDER BY leaf_id,depth,id
    """, (leaf_ids,)).fetchall()
    grouped: dict[str, list[dict]] = defaultdict(list)
    for row in rows:
        grouped[str(row["leaf_id"])].append(dict(row))
    return grouped


def _path_embedding_text(path: list[dict]) -> str:
    pieces = ["Frozen MCP-tool taxonomy terminal category."]
    for node in path:
        if node["parent_id"] is None:
            continue
        pieces.append(f"Level {node['depth']}: {node['name']}")
        if node.get("definition"):
            pieces.append(f"Boundary: {node['definition']}")
        if node.get("splitting_dimension"):
            pieces.append(f"Split dimension: {node['splitting_dimension']}")
    return "\n".join(pieces)[:24000]


def prepare_leaf_vectors(version: str | None, settings: Settings) -> dict:
    """Embed missing terminal paths and derive trusted local leaf prototypes.

    This does not touch assignments, review records, or queued jobs.  It is
    safe to run while the taxonomy is active; routing itself is deliberately a
    separate opt-in step.
    """
    llm = LLM(settings.api_base_url, settings.model, settings.embedding_model)
    with connect() as conn:
        selected = resolve_version(conn, version)
        version_id = selected["id"]
        leaves = [dict(row) for row in _leaf_rows(conn, version_id)]
        leaf_ids = [str(row["id"]) for row in leaves]
        present = {
            str(row["leaf_node_id"])
            for row in conn.execute("""
              SELECT leaf_node_id FROM leaf_vectors
              WHERE version_id=%s AND vector_kind='definition'
            """, (version_id,)).fetchall()
        }
        missing = [row for row in leaves if str(row["id"]) not in present]
        ancestry = _paths(conn, [str(row["id"]) for row in missing])
        added = 0
        for start in range(0, len(missing), settings.embedding_batch_size):
            batch = missing[start:start + settings.embedding_batch_size]
            vectors = llm.embed(
                [_path_embedding_text(ancestry[str(row["id"])]) for row in batch],
                "leaf_path_embedding",
            )
            if len(vectors) != len(batch):
                raise RuntimeError("leaf-path embedding response count mismatch")
            with conn.cursor() as cursor:
                cursor.executemany("""
                  INSERT INTO leaf_vectors(version_id,leaf_node_id,vector_kind,embedding)
                  VALUES(%s,%s,'definition',%s)
                  ON CONFLICT(version_id,leaf_node_id,vector_kind)
                  DO UPDATE SET embedding=excluded.embedding,created_at=now()
                """, [(version_id, row["id"], vector) for row, vector in zip(batch, vectors)])
            added += len(batch)
            record_usage(conn, llm.drain_usage(), version_id=version_id, settings=settings)
            conn.commit()

        # A centroid is a zero-cost second signal built from existing trusted
        # terminal assignments.  It is optional: leaves without examples still
        # retain their definition vector.
        trusted = conn.execute("""
          WITH leaf_samples AS (
            SELECT n.id AS leaf_node_id,t.embedding,
              row_number() OVER(PARTITION BY n.id ORDER BY md5(t.id)) AS sample_position
            FROM taxonomy_nodes n
            JOIN assignments a ON a.parent_node_id=n.parent_id AND a.category_key=n.category_key
            JOIN tools t ON t.id=a.tool_id
            WHERE n.version_id=%s AND n.parent_id IS NOT NULL
              AND NOT EXISTS(SELECT 1 FROM taxonomy_nodes child WHERE child.parent_id=n.id)
              AND a.confidence >= %s AND t.embedding IS NOT NULL
              AND a.source NOT IN ('vector','direct_leaf_vector')
          )
          SELECT leaf_node_id,embedding FROM leaf_samples
          WHERE sample_position <= %s ORDER BY leaf_node_id,sample_position
        """, (version_id, settings.low_confidence_threshold,
              settings.category_prototype_max_tools)).fetchall()
        samples: dict[str, list] = defaultdict(list)
        for row in trusted:
            samples[str(row["leaf_node_id"])].append(row["embedding"])
        prototypes = 0
        for leaf_id, vectors in samples.items():
            matrix = np.asarray([_float32_vector(vector) for vector in vectors], dtype=np.float32)
            centroid = matrix.mean(axis=0)
            norm = float(np.linalg.norm(centroid))
            if norm == 0:
                continue
            conn.execute("""
              INSERT INTO leaf_vectors(version_id,leaf_node_id,vector_kind,embedding)
              VALUES(%s,%s,'prototype',%s)
              ON CONFLICT(version_id,leaf_node_id,vector_kind)
              DO UPDATE SET embedding=excluded.embedding,created_at=now()
            """, (version_id, leaf_id, centroid / norm))
            prototypes += 1
        root = conn.execute(
            "SELECT id FROM taxonomy_nodes WHERE version_id=%s AND parent_id IS NULL", (version_id,)
        ).fetchone()
        if root:
            audit(conn, version_id, root["id"], "direct_leaf_router", "leaf_vectors_prepared", {
                "leaf_nodes": len(leaves), "definition_vectors_added": added,
                "definition_vectors_existing": len(present), "prototype_vectors": prototypes,
            })
        conn.commit()
        return {
            "version_id": str(version_id), "name": selected["name"], "leaf_nodes": len(leaves),
            "definition_vectors_added": added, "definition_vectors_existing": len(present),
            "prototype_vectors": prototypes,
        }


def pause_hierarchical_classification(version: str | None) -> dict:
    """Pause queued classifier jobs while in-flight jobs drain.

    It changes only ``available_at`` for queued jobs; it never cancels a job or
    changes an assignment.  The paired resume command restores them after the
    direct vector pass, so ambiguous tools retain their ordinary LLM fallback.
    """
    with connect() as conn:
        selected = resolve_version(conn, version)
        cursor = conn.execute("""
          UPDATE jobs SET available_at='infinity',updated_at=now()
          WHERE version_id=%s AND type='classify' AND status='queued'
        """, (selected["id"],))
        running = conn.execute("""
          SELECT count(*) AS n FROM jobs WHERE version_id=%s AND type='classify' AND status='running'
        """, (selected["id"],)).fetchone()["n"]
        conn.commit()
        return {"version_id": str(selected["id"]), "paused_jobs": cursor.rowcount, "running_jobs": int(running)}


def resume_hierarchical_classification(version: str | None) -> dict:
    with connect() as conn:
        selected = resolve_version(conn, version)
        cursor = conn.execute("""
          UPDATE jobs SET available_at=now(),updated_at=now()
          WHERE version_id=%s AND type='classify' AND status='queued' AND available_at='infinity'
        """, (selected["id"],))
        conn.commit()
        return {"version_id": str(selected["id"]), "resumed_jobs": cursor.rowcount}


def enqueue_direct_leaf_jobs(version: str | None, settings: Settings) -> dict:
    """Queue direct routes after queued hierarchical work has been paused.

    Refusing to run while classifier jobs are leased prevents legacy workers
    from racing a direct path write.  Queued jobs stay paused and later serve
    only the ambiguous tools, because new classifier code skips route markers.
    """
    with connect() as conn:
        selected = resolve_version(conn, version)
        version_id = selected["id"]
        running = conn.execute("""
          SELECT count(*) AS n FROM jobs WHERE version_id=%s AND type='classify' AND status='running'
        """, (version_id,)).fetchone()["n"]
        if running:
            raise ValueError(
                f"{running} classifier jobs are still running; pause and let them drain before direct leaf routing"
            )
        leaf_count = conn.execute("""
          SELECT count(*) AS n FROM leaf_vectors WHERE version_id=%s AND vector_kind='definition'
        """, (version_id,)).fetchone()["n"]
        expected = len(_leaf_rows(conn, version_id))
        if leaf_count != expected:
            raise ValueError(f"leaf vectors incomplete: {leaf_count}/{expected}; run prepare-leaf-vectors first")
        with conn.cursor(name="direct_leaf_source") as reader:
            reader.execute("""
              SELECT t.id,t.content_hash FROM tools t
              WHERE t.embedding IS NOT NULL
                AND NOT EXISTS(SELECT 1 FROM taxonomy_drift_buffer d
                               WHERE d.version_id=%s AND d.tool_id=t.id)
                AND NOT EXISTS(SELECT 1 FROM direct_leaf_routes r
                               WHERE r.version_id=%s AND r.tool_id=t.id)
                AND NOT EXISTS(
                  SELECT 1 FROM node_memberships m JOIN taxonomy_nodes n ON n.id=m.node_id
                  WHERE m.version_id=%s AND m.tool_id=t.id
                    AND NOT EXISTS(SELECT 1 FROM taxonomy_nodes c WHERE c.parent_id=n.id)
                )
              ORDER BY t.id
            """, (version_id, version_id, version_id))
            created = 0
            candidates = 0
            while True:
                batch = reader.fetchmany(settings.direct_leaf_batch_size)
                if not batch:
                    break
                ids = [str(row["id"]) for row in batch]
                digest = hashlib.sha256("|".join(ids).encode()).hexdigest()[:24]
                created += int(_enqueue(
                    conn, version_id, None, "direct_leaf", {"tool_ids": ids},
                    f"direct-leaf:{digest}",
                ))
                candidates += len(ids)
        conn.commit()
        return {"version_id": str(version_id), "candidate_tools": candidates, "direct_leaf_jobs": created}


def _nearest_leaf_candidates(conn, version_id, embedding) -> list[dict]:
    # Request extra rows because a leaf may appear once as a definition and once
    # as a prototype.  We then compare the two best *distinct* leaves.
    conn.execute("SET LOCAL hnsw.ef_search = 96")
    rows = conn.execute("""
      SELECT leaf_node_id,vector_kind,1-(embedding <=> %s) AS similarity
      FROM leaf_vectors
      WHERE version_id=%s
      ORDER BY embedding <=> %s
      LIMIT 24
    """, (embedding, version_id, embedding)).fetchall()
    best: dict[str, dict] = {}
    for row in rows:
        key = str(row["leaf_node_id"])
        candidate = {"leaf_node_id": key, "vector_kind": str(row["vector_kind"]),
                     "similarity": float(row["similarity"])}
        if key not in best or candidate["similarity"] > best[key]["similarity"]:
            best[key] = candidate
    return sorted(best.values(), key=lambda row: (-row["similarity"], row["leaf_node_id"]))


def _write_direct_path(conn, version_id, tool_id: str, leaf_id: str, paths: dict[str, list[dict]],
                       similarity: float, margin: float, vector_kind: str) -> None:
    # This command is only enabled after all leased classifier jobs have
    # drained.  Deleting non-root provisional state lets a direct route replace
    # a partially traversed branch without changing already final/reviewed tools.
    conn.execute("""
      DELETE FROM node_memberships m USING taxonomy_nodes n
      WHERE m.version_id=%s AND m.tool_id=%s AND m.node_id=n.id AND n.parent_id IS NOT NULL
    """, (version_id, tool_id))
    conn.execute("DELETE FROM assignments WHERE version_id=%s AND tool_id=%s", (version_id, tool_id))
    reason = f"leaf_cosine_similarity={similarity:.4f}; leaf_cosine_margin={margin:.4f}; vector={vector_kind}"
    for node in paths[leaf_id]:
        if node["parent_id"] is None:
            continue
        conn.execute("""
          INSERT INTO assignments(version_id,parent_node_id,tool_id,category_key,confidence,source,reason)
          VALUES(%s,%s,%s,%s,%s,'direct_leaf_vector',%s)
          ON CONFLICT(parent_node_id,tool_id) DO UPDATE SET
            category_key=excluded.category_key,confidence=excluded.confidence,
            source=excluded.source,reason=excluded.reason,created_at=now()
        """, (version_id, node["parent_id"], tool_id, node["category_key"], max(.55, similarity), reason))
        conn.execute("""
          INSERT INTO node_memberships(version_id,node_id,tool_id) VALUES(%s,%s,%s)
          ON CONFLICT(node_id,tool_id) DO NOTHING
        """, (version_id, node["id"], tool_id))
    conn.execute("""
      INSERT INTO direct_leaf_routes(version_id,tool_id,leaf_node_id,similarity,margin,vector_kind)
      VALUES(%s,%s,%s,%s,%s,%s)
      ON CONFLICT(version_id,tool_id) DO NOTHING
    """, (version_id, tool_id, leaf_id, similarity, margin, vector_kind))


def route_direct_leaf_job(conn, job: dict, settings: Settings) -> None:
    """Route one batch; below-threshold tools are retained for LLM fallback."""
    version_id = job["version_id"]
    ids = [str(value) for value in job["payload"].get("tool_ids", [])]
    if not ids:
        return
    rows = conn.execute("""
      SELECT t.id,t.embedding FROM tools t
      WHERE t.id=ANY(%s) AND t.embedding IS NOT NULL
        AND NOT EXISTS(SELECT 1 FROM taxonomy_drift_buffer d
                       WHERE d.version_id=%s AND d.tool_id=t.id)
        AND NOT EXISTS(SELECT 1 FROM direct_leaf_routes r
                       WHERE r.version_id=%s AND r.tool_id=t.id)
        AND NOT EXISTS(
          SELECT 1 FROM node_memberships m JOIN taxonomy_nodes n ON n.id=m.node_id
          WHERE m.version_id=%s AND m.tool_id=t.id
            AND NOT EXISTS(SELECT 1 FROM taxonomy_nodes c WHERE c.parent_id=n.id)
        )
      ORDER BY array_position(%s::text[],t.id)
    """, (ids, version_id, version_id, version_id, ids)).fetchall()
    paths: dict[str, list[dict]] | None = None
    direct = 0
    ambiguous = 0
    for row in rows:
        candidates = _nearest_leaf_candidates(conn, version_id, row["embedding"])
        if len(candidates) < 2:
            ambiguous += 1
            continue
        top, second = candidates[:2]
        margin = top["similarity"] - second["similarity"]
        if top["similarity"] < settings.direct_leaf_min_similarity or margin < settings.direct_leaf_min_margin:
            ambiguous += 1
            continue
        if paths is None:
            # All current taxonomy leaves; cached once per direct-router job.
            paths = _paths(conn, [str(node["id"]) for node in _leaf_rows(conn, version_id)])
        _write_direct_path(conn, version_id, str(row["id"]), top["leaf_node_id"], paths,
                           top["similarity"], margin, top["vector_kind"])
        direct += 1
    root = conn.execute(
        "SELECT id FROM taxonomy_nodes WHERE version_id=%s AND parent_id IS NULL", (version_id,)
    ).fetchone()
    if root:
        audit(conn, version_id, root["id"], "direct_leaf_router", "batch_routed", {
            "job_id": job["id"], "tools_considered": len(rows), "direct_leaf_routes": direct,
            "ambiguous_llm_fallback": ambiguous,
            "minimum_similarity": settings.direct_leaf_min_similarity,
            "minimum_margin": settings.direct_leaf_min_margin,
        })

