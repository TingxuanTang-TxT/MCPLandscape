from __future__ import annotations

import json
import os
import shutil
import tempfile
from datetime import datetime, timezone
from pathlib import Path
import uuid

from .classification_reuse import (
    SEED_RECORD_TYPE,
    SEED_SCHEMA_VERSION,
    taxonomy_fingerprint,
)
from .postgres_database import connect


def resolve_version(conn, version: str | None):
    if version and version != "latest":
        # Resolve human-readable names without asking PostgreSQL to cast them to
        # UUID. The old `id=%s OR name=%s` query failed before evaluating the
        # name branch whenever values such as "test-python" were supplied.
        row = conn.execute(
            "SELECT * FROM taxonomy_versions WHERE name=%s ORDER BY created_at DESC LIMIT 1",
            (version,),
        ).fetchone()
        if not row:
            try:
                version_id = uuid.UUID(str(version))
            except ValueError:
                version_id = None
            if version_id is not None:
                row = conn.execute(
                    "SELECT * FROM taxonomy_versions WHERE id=%s", (version_id,)
                ).fetchone()
    else:
        row = conn.execute("SELECT * FROM taxonomy_versions ORDER BY created_at DESC LIMIT 1").fetchone()
    if not row:
        raise ValueError("taxonomy version not found")
    return row


def taxonomy_document(conn, version_id) -> dict:
    version = conn.execute("SELECT * FROM taxonomy_versions WHERE id=%s", (version_id,)).fetchone()
    rows = conn.execute("""
      SELECT id,parent_id,category_key,name,definition,depth,status,splitting_dimension,
        dimension_definition,semantic_rank,tool_count
      FROM taxonomy_nodes WHERE version_id=%s ORDER BY depth,name,id
    """, (version_id,)).fetchall()
    if not rows:
        raise ValueError("taxonomy has no nodes")
    nodes = {}
    root = None
    for row in rows:
        item = {
            "id": str(row["id"]), "category_key": row["category_key"], "name": row["name"],
            "definition": row["definition"], "depth": row["depth"], "status": row["status"],
            "splitting_dimension": row["splitting_dimension"],
            "dimension_definition": row["dimension_definition"],
            "semantic_rank": row["semantic_rank"], "tool_count": row["tool_count"], "children": [],
        }
        nodes[row["id"]] = item
        if row["parent_id"] is None:
            root = item
    for row in rows:
        if row["parent_id"] is not None and row["parent_id"] in nodes:
            nodes[row["parent_id"]]["children"].append(nodes[row["id"]])
    for item in nodes.values():
        item["children"].sort(key=lambda child: (-child["tool_count"], child["name"]))
    return {
        "version_id": str(version_id), "name": version["name"], "status": version["status"],
        "semantic_ranks": version["semantic_ranks"] or [], "root": root,
    }


def summary_document(conn, version_id) -> dict:
    version = conn.execute("SELECT * FROM taxonomy_versions WHERE id=%s", (version_id,)).fetchone()
    counts = conn.execute("""
      SELECT (SELECT tool_count FROM taxonomy_nodes WHERE version_id=%s AND parent_id IS NULL) AS tool_count,
        (SELECT count(*) FROM tools) AS database_tool_count,
        (SELECT count(DISTINCT server_name) FROM tools WHERE server_name IS NOT NULL) AS server_count,
        (SELECT count(*) FROM excluded_tools) AS excluded_count,
        (SELECT count(*) FROM taxonomy_data_quality_buffer WHERE version_id=%s) AS data_quality_excluded_count,
        (SELECT count(*) FROM taxonomy_nodes WHERE version_id=%s) AS node_count,
        -- A leaf is a physical tree property, not a workflow status.  For
        -- example, a completed or frozen category with no children still
        -- renders as a leaf on the website and must be counted as one.
        (SELECT count(*) FROM taxonomy_nodes n WHERE n.version_id=%s
          AND NOT EXISTS(
            SELECT 1 FROM taxonomy_nodes child
            WHERE child.version_id=n.version_id AND child.parent_id=n.id
          )) AS leaf_count,
        (SELECT count(*) FROM taxonomy_drift_buffer WHERE version_id=%s) AS human_review_count,
        (SELECT count(DISTINCT tool_id) FROM assignments
          WHERE version_id=%s AND source='verified_reuse') AS reused_tool_count
    """, (version_id, version_id, version_id, version_id, version_id, version_id)).fetchone()
    usage = conn.execute("""
      SELECT coalesce(sum(prompt_tokens),0) AS prompt_tokens,
        coalesce(sum(cached_prompt_tokens),0) AS cached_prompt_tokens,
        coalesce(sum(completion_tokens),0) AS completion_tokens,
        coalesce(sum(estimated_cost_usd),0) AS estimated_cost_usd
      FROM api_usage WHERE version_id=%s
    """, (version_id,)).fetchone()
    end = version["completed_at"] or datetime.now(timezone.utc)
    elapsed = max(0, (end - version["created_at"]).total_seconds())
    return {
        "version_id": str(version_id), "name": version["name"], "status": version["status"],
        **dict(counts), **{**dict(usage), "estimated_cost_usd": float(usage["estimated_cost_usd"])},
        "started_at": version["created_at"].isoformat(),
        "completed_at": version["completed_at"].isoformat() if version["completed_at"] else None,
        "elapsed_seconds": elapsed,
    }


def export_version(version: str | None, output: str | Path, full_assignments: bool = True) -> dict:
    output = Path(output).resolve()
    output.mkdir(parents=True, exist_ok=True)
    with connect() as conn:
        selected = resolve_version(conn, version)
        version_id = selected["id"]
        taxonomy = taxonomy_document(conn, version_id)
        summary = summary_document(conn, version_id)
        _json(output / "taxonomy.json", taxonomy)
        _json(output / "run_summary.json", summary)
        _stream_excluded(conn, output / "excluded_input_tools.jsonl")
        _stream_excluded(
            conn,
            output / "excluded_missing_description.jsonl",
            ["missing_description", "missing_signature_and_description"],
        )
        _stream_excluded(
            conn,
            output / "excluded_missing_signature.jsonl",
            ["missing_signature", "missing_signature_and_description"],
        )
        _stream_data_quality(conn, version_id, output / "insufficient_description.jsonl")
        _stream_reviews(conn, version_id, output / "human_review.jsonl")
        reusable_assignment_count = _stream_reusable_assignments(
            conn,
            version_id,
            taxonomy,
            output / "reusable_assignments.jsonl",
        )
        if full_assignments:
            _stream_assignments(conn, version_id, taxonomy, output / "assignments.jsonl")
    return {
        "output": str(output),
        "reusable_assignment_count": reusable_assignment_count,
        **summary,
    }


def sync_website(export_dir: str | Path, website: str | Path) -> list[str]:
    """Atomically replace only taxonomy assets; all marketplace/site data stays untouched."""
    export_dir, website = Path(export_dir).resolve(), Path(website).resolve()
    data = website / "data"
    if not data.is_dir():
        raise ValueError(f"website data directory not found: {data}")
    mapping = {
        "taxonomy.json": "tool_taxonomy.json",
        "run_summary.json": "taxonomy_run_summary.json",
    }
    changed = []
    for source_name, destination_name in mapping.items():
        source, destination = export_dir / source_name, data / destination_name
        if not source.is_file():
            raise ValueError(f"missing export file: {source}")
        temp = data / f".{destination_name}.tmp"
        shutil.copyfile(source, temp)
        os.replace(temp, destination)
        changed.append(str(destination))
    # The browser must not download a million-row assignment file. Search is served by the API.
    assignment_file = data / "tool_assignments.jsonl"
    with tempfile.NamedTemporaryFile("w", dir=data, prefix=".assignments-", delete=False) as handle:
        temp_name = handle.name
    os.replace(temp_name, assignment_file)
    changed.append(str(assignment_file))
    # Keep the website lightweight at million-tool scale while still making
    # every published leaf inspectable. The full assignment file remains in
    # the export; the browser receives only a bounded sample per leaf.
    sample_file = data / "leaf_tool_samples.json"
    # Website exports intentionally omit the full million-row assignments file.
    # Read a bounded sample from PostgreSQL instead of producing empty samples
    # when ``--no-full-assignments`` is used.
    taxonomy = json.loads((export_dir / "taxonomy.json").read_text(encoding="utf-8"))
    with connect() as conn:
        _write_leaf_tool_samples_from_database(
            conn,
            taxonomy["version_id"],
            taxonomy,
            sample_file,
            sample_size=10,
        )
    changed.append(str(sample_file))
    return changed


def _write_leaf_tool_samples(assignments_path: str | Path,
                             taxonomy_path: str | Path,
                             destination: str | Path,
                             sample_size: int = 10) -> None:
    """Write at most ``sample_size`` deterministic tool labels for each leaf."""
    if sample_size < 1:
        raise ValueError("sample_size must be positive")
    assignments_path = Path(assignments_path)
    taxonomy_path = Path(taxonomy_path)
    destination = Path(destination)
    taxonomy = json.loads(taxonomy_path.read_text(encoding="utf-8"))
    leaf_ids: set[str] = set()

    def visit(node: dict) -> None:
        children = node.get("children") or []
        if children:
            for child in children:
                visit(child)
        else:
            leaf_ids.add(str(node["id"]))

    visit(taxonomy["root"])
    samples: dict[str, list[dict]] = {leaf_id: [] for leaf_id in leaf_ids}
    if assignments_path.is_file():
        with assignments_path.open(encoding="utf-8") as handle:
            for line in handle:
                if not line.strip():
                    continue
                assignment = json.loads(line)
                leaf_id = str(assignment.get("leaf_node_id") or "")
                bucket = samples.get(leaf_id)
                if bucket is None or len(bucket) >= sample_size:
                    continue
                tool_id = str(assignment.get("tool_id") or "")
                bucket.append({
                    "tool_id": tool_id,
                    "tool_name": str(assignment.get("tool_name") or tool_id),
                })
    _json(destination, {
        "version_id": taxonomy.get("version_id"),
        "sample_size": sample_size,
        "nodes": samples,
    })


def _write_leaf_tool_samples_from_database(conn, version_id, taxonomy: dict,
                                           destination: str | Path,
                                           sample_size: int = 10) -> None:
    """Publish a small deterministic sample for each leaf without exporting all assignments."""
    if sample_size < 1:
        raise ValueError("sample_size must be positive")
    destination = Path(destination)
    leaf_ids: set[str] = set()

    def visit(node: dict) -> None:
        children = node.get("children") or []
        if children:
            for child in children:
                visit(child)
        else:
            leaf_ids.add(str(node["id"]))

    visit(taxonomy["root"])
    samples: dict[str, list[dict]] = {leaf_id: [] for leaf_id in leaf_ids}
    # A membership at a physical leaf is the final taxonomy placement. Sorting
    # makes the displayed examples stable across repeated website exports.
    with conn.cursor(name="leaf_tool_sample_export") as cursor:
        cursor.execute("""
          SELECT DISTINCT m.node_id,m.tool_id,t.name,t.server_name,t.marketplace
          FROM node_memberships m
          JOIN tools t ON t.id=m.tool_id
          WHERE m.version_id=%s AND m.node_id=ANY(%s)
          ORDER BY m.node_id,t.name NULLS LAST,m.tool_id
        """, (version_id, list(leaf_ids)))
        for row in cursor:
            leaf_id = str(row["node_id"])
            bucket = samples[leaf_id]
            if len(bucket) >= sample_size:
                continue
            tool_id = str(row["tool_id"])
            bucket.append({
                "tool_id": tool_id,
                "tool_name": str(row["name"] or tool_id),
                "server_name": str(row["server_name"] or ""),
                "marketplace": str(row["marketplace"] or ""),
            })
    _json(destination, {
        "version_id": taxonomy.get("version_id"),
        "sample_size": sample_size,
        "nodes": samples,
    })


def _json(path: Path, value: dict) -> None:
    temp = path.with_suffix(path.suffix + ".tmp")
    temp.write_text(json.dumps(value, ensure_ascii=False, indent=2, default=str) + "\n", encoding="utf-8")
    os.replace(temp, path)


def _stream_excluded(conn, path: Path, reasons: list[str] | None = None) -> None:
    with path.open("w", encoding="utf-8") as handle:
        with conn.cursor(name="excluded_export") as cursor:
            if reasons is None:
                cursor.execute("SELECT id,raw_record,reason,source_file FROM excluded_tools ORDER BY id")
            else:
                cursor.execute(
                    "SELECT id,raw_record,reason,source_file FROM excluded_tools WHERE reason=ANY(%s) ORDER BY id",
                    (reasons,),
                )
            for row in cursor:
                handle.write(json.dumps(dict(row), ensure_ascii=False, default=str) + "\n")


def _stream_reviews(conn, version_id, path: Path) -> None:
    with path.open("w", encoding="utf-8") as handle:
        with conn.cursor(name="review_export") as cursor:
            cursor.execute("""
              SELECT d.tool_id,t.name,t.function_signature,t.description,d.node_id,d.reason,d.confidence
              FROM taxonomy_drift_buffer d JOIN tools t ON t.id=d.tool_id
              WHERE d.version_id=%s ORDER BY d.created_at,d.tool_id
            """, (version_id,))
            for row in cursor:
                handle.write(json.dumps(dict(row), ensure_ascii=False, default=str) + "\n")


def _stream_data_quality(conn, version_id, path: Path) -> None:
    with path.open("w", encoding="utf-8") as handle:
        with conn.cursor(name="data_quality_export") as cursor:
            cursor.execute("""
              SELECT q.tool_id,t.name,t.function_signature,t.description,q.reason
              FROM taxonomy_data_quality_buffer q JOIN tools t ON t.id=q.tool_id
              WHERE q.version_id=%s ORDER BY q.tool_id
            """, (version_id,))
            for row in cursor:
                handle.write(json.dumps(dict(row), ensure_ascii=False, default=str) + "\n")


def _stream_assignments(conn, version_id, taxonomy: dict, path: Path) -> None:
    parent = {}
    names = {}
    def visit(node, parent_id=None):
        parent[node["id"]] = parent_id
        names[node["id"]] = node["name"]
        for child in node.get("children", []):
            visit(child, node["id"])
    visit(taxonomy["root"])
    with path.open("w", encoding="utf-8") as handle:
        with conn.cursor(name="assignment_export") as cursor:
            cursor.execute("""
              SELECT DISTINCT ON (m.tool_id) m.tool_id,t.name,n.id AS node_id,n.name AS node_name,n.depth,
                EXISTS(SELECT 1 FROM taxonomy_drift_buffer d WHERE d.version_id=m.version_id AND d.tool_id=m.tool_id) AS unresolved
              FROM node_memberships m JOIN taxonomy_nodes n ON n.id=m.node_id JOIN tools t ON t.id=m.tool_id
              WHERE m.version_id=%s ORDER BY m.tool_id,n.depth DESC
            """, (version_id,))
            for row in cursor:
                node_id = str(row["node_id"])
                path_ids = []
                while node_id:
                    path_ids.append(node_id)
                    node_id = parent.get(node_id)
                path_ids.reverse()
                value = {
                    "tool_id": row["tool_id"], "tool_name": row["name"] or row["tool_id"],
                    "leaf_node_id": str(row["node_id"]), "leaf_node_name": row["node_name"],
                    "path_node_ids": path_ids, "path_names": [names[item] for item in path_ids],
                    "unresolved": row["unresolved"],
                }
                handle.write(json.dumps(value, ensure_ascii=False) + "\n")


def _stream_reusable_assignments(conn, version_id, taxonomy: dict, path: Path) -> int:
    """Export resolved tools whose exact content can safely reuse one leaf path."""
    paths: dict[str, list[str]] = {}

    def visit(node: dict, parent_path: list[str] | None = None) -> None:
        node_path = [*(parent_path or []), str(node["category_key"])]
        paths[str(node["id"])] = node_path
        for child in node.get("children", []):
            visit(child, node_path)

    visit(taxonomy["root"])
    count = 0
    with path.open("w", encoding="utf-8") as handle:
        metadata = {
            "record_type": SEED_RECORD_TYPE,
            "schema_version": SEED_SCHEMA_VERSION,
            "taxonomy_fingerprint": taxonomy_fingerprint(taxonomy["root"]),
            "source_version_id": str(version_id),
            "source_version_name": taxonomy.get("name"),
            "source_version_status": taxonomy.get("status"),
        }
        handle.write(json.dumps(metadata, ensure_ascii=False) + "\n")
        with conn.cursor(name="reusable_assignment_export") as cursor:
            cursor.execute("""
              WITH leaf_memberships AS (
                SELECT m.tool_id,t.content_hash,n.id AS node_id,
                  count(*) OVER(PARTITION BY m.tool_id) AS leaf_count
                FROM node_memberships m
                JOIN taxonomy_nodes n ON n.id=m.node_id
                JOIN tools t ON t.id=m.tool_id
                WHERE m.version_id=%s
                  AND NOT EXISTS(
                    SELECT 1 FROM taxonomy_nodes child
                    WHERE child.version_id=m.version_id AND child.parent_id=n.id
                  )
                  AND NOT EXISTS(
                    SELECT 1 FROM taxonomy_drift_buffer d
                    WHERE d.version_id=m.version_id AND d.tool_id=m.tool_id
                  )
              )
              SELECT tool_id,content_hash,node_id FROM leaf_memberships
              WHERE leaf_count=1 ORDER BY tool_id
            """, (version_id,))
            for row in cursor:
                node_path = paths.get(str(row["node_id"]))
                if not node_path:
                    continue
                handle.write(json.dumps({
                    "record_type": "assignment",
                    "tool_id": row["tool_id"],
                    "content_hash": row["content_hash"],
                    "category_path": node_path,
                }, ensure_ascii=False) + "\n")
                count += 1
    return count
