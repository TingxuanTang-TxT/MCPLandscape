"""Read-only, vector-first audit for small terminal taxonomy categories.

The taxonomy is intended to make terminal tools useful alternatives.  A very
small terminal category is an efficient place to look for violations: all of
its members can be compared directly without sampling.  This module deliberately
does *not* call an LLM and does not alter the taxonomy, memberships, or review
queue.  It produces a ranked evidence file for a subsequent targeted review.
"""

from __future__ import annotations

import json
import math
from collections import defaultdict
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import numpy as np

from .bfs_orchestration_engine import _float32_vector
from .postgres_database import connect
from .taxonomy_exporter import resolve_version


def _normalize_rows(matrix: np.ndarray) -> np.ndarray:
    norms = np.linalg.norm(matrix, axis=1, keepdims=True)
    return matrix / np.maximum(norms, 1e-12)


def _percentile(values: list[float], percentile: float) -> float | None:
    if not values:
        return None
    return round(float(np.percentile(np.asarray(values, dtype=np.float32), percentile)), 4)


def _excerpt(value: str, limit: int = 220) -> str:
    value = " ".join((value or "").split())
    return value if len(value) <= limit else value[: limit - 1] + "…"


def _paths(nodes: dict[str, dict[str, Any]]) -> dict[str, list[str]]:
    result: dict[str, list[str]] = {}
    for node_id, node in nodes.items():
        path: list[str] = []
        current: str | None = node_id
        seen: set[str] = set()
        while current and current not in seen:
            seen.add(current)
            current_node = nodes.get(current)
            if not current_node:
                break
            path.append(str(current_node["name"]))
            parent_id = current_node.get("parent_id")
            current = str(parent_id) if parent_id is not None else None
        result[node_id] = list(reversed(path))
    return result


def _leaf_record(
    leaf: dict[str, Any], tools: list[dict[str, Any]], path: list[str],
) -> dict[str, Any]:
    """Return interpretable intra-leaf similarity evidence for one leaf."""
    member_count = int(leaf.get("tool_count", len(tools)))
    base = {
        "leaf_node_id": str(leaf["id"]),
        "leaf_name": str(leaf["name"]),
        "definition": str(leaf["definition"] or ""),
        "depth": int(leaf["depth"]),
        "path": path,
        # ``tool_count`` always describes the full category.  For large
        # leaves, vector metrics may be calculated from a deterministic sample
        # rather than every member; retaining both counts prevents a sample
        # from being mistaken for the category's true size.
        "tool_count": member_count,
        "audited_tool_count": len(tools),
        "sampled": len(tools) < member_count,
        "missing_embedding_count": sum(tool.get("embedding") is None for tool in tools),
    }
    with_vectors = [tool for tool in tools if tool.get("embedding") is not None]
    if not tools:
        return {
            **base,
            "audit_status": "empty_leaf",
            "risk_score": None,
            "recommendation": "remove_or_populate_leaf",
            "tools": [],
        }
    if len(tools) == 1:
        tool = tools[0]
        return {
            **base,
            "audit_status": "singleton",
            "risk_score": None,
            "recommendation": "cross_leaf_alternative_search_required",
            "tools": [{
                "tool_id": str(tool["tool_id"]), "name": str(tool["name"] or tool["tool_id"]),
                "server_name": str(tool["server_name"] or ""),
                "marketplace": str(tool["marketplace"] or ""),
                "description": _excerpt(str(tool["description"] or "")),
            }],
        }
    if len(with_vectors) < 2:
        return {
            **base,
            "audit_status": "insufficient_embeddings",
            "risk_score": None,
            "recommendation": "backfill_embeddings_before_audit",
            "tools": [{
                "tool_id": str(tool["tool_id"]), "name": str(tool["name"] or tool["tool_id"]),
                "server_name": str(tool["server_name"] or ""),
                "marketplace": str(tool["marketplace"] or ""),
                "description": _excerpt(str(tool["description"] or "")),
            } for tool in tools],
        }

    matrix = _normalize_rows(np.asarray(
        [_float32_vector(tool["embedding"]) for tool in with_vectors], dtype=np.float32
    ))
    pairwise = matrix @ matrix.T
    upper = pairwise[np.triu_indices(len(with_vectors), k=1)]
    # The similarity to all *other* tools identifies a concrete misplaced
    # member better than similarity to a centroid containing that same tool.
    leave_one_out = (pairwise.sum(axis=1) - 1.0) / max(1, len(with_vectors) - 1)
    mean_pairwise = float(upper.mean())
    minimum_pairwise = float(upper.min())
    median_pairwise = float(np.median(upper))
    # A low mean alone can be benign in a broad-but-coherent leaf.  A very low
    # minimum and a clearly separated member are stronger evidence of a mixed
    # functional category.  This is a ranking score, not a probability.
    risk_score = (
        0.50 * (1.0 - mean_pairwise)
        + 0.35 * (1.0 - minimum_pairwise)
        + 0.15 * max(0.0, 0.55 - float(leave_one_out.min())) / 0.55
    )
    ordered_tools = sorted(
        zip(with_vectors, leave_one_out.tolist()), key=lambda item: item[1]
    )
    outliers = []
    for tool, similarity in ordered_tools[: min(5, len(ordered_tools))]:
        outliers.append({
            "tool_id": str(tool["tool_id"]),
            "name": str(tool["name"] or tool["tool_id"]),
            "server_name": str(tool["server_name"] or ""),
            "marketplace": str(tool["marketplace"] or ""),
            "similarity_to_other_members": round(float(similarity), 4),
            "description": _excerpt(str(tool["description"] or "")),
        })
    return {
        **base,
        "audit_status": "scored",
        "risk_score": round(float(risk_score), 4),
        "recommendation": "rank_for_relative_priority_review",
        "vector_metrics": {
            "mean_pairwise_similarity": round(mean_pairwise, 4),
            "median_pairwise_similarity": round(median_pairwise, 4),
            "minimum_pairwise_similarity": round(minimum_pairwise, 4),
            "lowest_tool_to_other_members_similarity": round(float(leave_one_out.min()), 4),
            "outlier_tools_below_0_55": int(np.count_nonzero(leave_one_out < 0.55)),
            "embedded_tool_count": len(with_vectors),
        },
        "outlier_tools": outliers,
    }


def audit_small_leaves(version: str | None, output: str | Path, max_tools: int = 30) -> dict[str, Any]:
    """Audit every terminal node containing at most ``max_tools`` members.

    The query streams tool vectors one leaf at a time, so memory is bounded by
    a single small leaf rather than the full corpus.  Output consists of a full
    JSONL evidence file, a short JSON summary, and a Markdown list of the top
    250 high-risk multi-tool leaves.
    """
    if max_tools < 1:
        raise ValueError("max_tools must be at least 1")
    destination = Path(output).expanduser().resolve()
    destination.mkdir(parents=True, exist_ok=True)
    with connect() as conn:
        selected = resolve_version(conn, version)
        version_id = selected["id"]
        all_nodes = {
            str(row["id"]): dict(row)
            for row in conn.execute("""
              SELECT id,parent_id,name,definition,depth,tool_count
              FROM taxonomy_nodes WHERE version_id=%s
            """, (version_id,)).fetchall()
        }
        leaves = {
            str(row["id"]): dict(row)
            for row in conn.execute("""
              SELECT n.id,n.parent_id,n.name,n.definition,n.depth,n.tool_count
              FROM taxonomy_nodes n
              WHERE n.version_id=%s
                AND NOT EXISTS(
                  SELECT 1 FROM taxonomy_nodes child
                  WHERE child.version_id=n.version_id AND child.parent_id=n.id
                )
                AND n.tool_count<=%s
              ORDER BY n.tool_count,n.id
            """, (version_id, max_tools)).fetchall()
        }
        paths = _paths(all_nodes)
        buckets: dict[str, list[dict[str, Any]]] = defaultdict(list)
        if leaves:
            with conn.cursor(name="small_leaf_vector_audit") as cursor:
                cursor.itersize = 512
                cursor.execute("""
                  SELECT m.node_id,t.id AS tool_id,t.name,t.description,t.server_name,t.marketplace,t.embedding
                  FROM node_memberships m
                  JOIN tools t ON t.id=m.tool_id
                  WHERE m.version_id=%s AND m.node_id=ANY(%s)
                  ORDER BY m.node_id,t.id
                """, (version_id, list(leaves)))
                for row in cursor:
                    buckets[str(row["node_id"])].append(dict(row))

    records = [
        _leaf_record(leaf, buckets.get(leaf_id, []), paths.get(leaf_id, []))
        for leaf_id, leaf in leaves.items()
    ]
    scored = [record for record in records if record["audit_status"] == "scored"]
    scored.sort(key=lambda record: (-float(record["risk_score"]), record["tool_count"], record["leaf_name"]))
    singleton = sum(record["audit_status"] == "singleton" for record in records)
    empty = sum(record["audit_status"] == "empty_leaf" for record in records)
    insufficient = sum(record["audit_status"] == "insufficient_embeddings" for record in records)
    summary = {
        "version_id": str(version_id),
        "version_name": selected["name"],
        "created_at": datetime.now(timezone.utc).isoformat(),
        "max_tools_per_leaf": max_tools,
        "leaf_count": len(records),
        "tools_in_scope": sum(record["tool_count"] for record in records),
        "scored_multi_tool_leaves": len(scored),
        "singleton_leaves": singleton,
        "empty_leaves": empty,
        "insufficient_embedding_leaves": insufficient,
        # Embedding similarities vary substantially across domains, so the
        # operational review cutoff is a relative one: the highest-risk 5% of
        # multi-tool leaves.  The raw score remains in every record for a
        # researcher who wants to choose another cutoff.
        "priority_review_multi_tool_leaves": max(1, math.ceil(len(scored) * 0.05)) if scored else 0,
        "risk_score_percentiles": {
            "p50": _percentile([float(record["risk_score"]) for record in scored], 50),
            "p90": _percentile([float(record["risk_score"]) for record in scored], 90),
            "p95": _percentile([float(record["risk_score"]) for record in scored], 95),
            "p99": _percentile([float(record["risk_score"]) for record in scored], 99),
        },
        "files": {
            "all_leaves": "small_leaf_audit.jsonl",
            "top_candidates": "small_leaf_top_candidates.md",
        },
        "method": (
            "zero-LLM intra-leaf audit: all members of every <=30-tool terminal category are "
            "compared using existing normalized tool embeddings. Singleton leaves require a separate "
            "cross-leaf alternative search and are not scored as internally inconsistent. The highest-risk "
            "5% of multi-tool leaves are the initial review priority."
        ),
    }
    ordered_records = [*scored] + sorted(
        (record for record in records if record["audit_status"] != "scored"),
        key=lambda record: (record["audit_status"], record["tool_count"], record["leaf_name"]),
    )
    with (destination / "small_leaf_audit.jsonl").open("w", encoding="utf-8") as handle:
        for record in ordered_records:
            handle.write(json.dumps(record, ensure_ascii=False) + "\n")
    (destination / "small_leaf_audit_summary.json").write_text(
        json.dumps(summary, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )
    lines = [
        "# Small-leaf vector audit", "",
        f"Taxonomy: **{selected['name']}** (`{version_id}`)",
        f"Scope: every terminal leaf with at most **{max_tools} tools**.", "",
        "This is a read-only, zero-LLM screen. Higher risk means that tools inside the same leaf "
        "are less semantically coherent and should be reviewed before changing the taxonomy.", "",
        "## Top multi-tool candidates", "",
    ]
    for position, record in enumerate(scored[:250], start=1):
        metrics = record["vector_metrics"]
        lines.extend([
            f"### {position}. {record['leaf_name']} — risk {record['risk_score']:.4f}",
            "",
            f"- Path: {' → '.join(record['path'])}",
            f"- Tools: {record['tool_count']}; mean pairwise similarity: {metrics['mean_pairwise_similarity']:.4f}; "
            f"minimum pairwise similarity: {metrics['minimum_pairwise_similarity']:.4f}",
            f"- Definition: {record['definition']}",
            "- Most dissimilar members:",
        ])
        for tool in record["outlier_tools"][:3]:
            lines.append(
                f"  - `{tool['name']}` ({tool['similarity_to_other_members']:.4f}): {tool['description']}"
            )
        lines.append("")
    (destination / "small_leaf_top_candidates.md").write_text("\n".join(lines) + "\n", encoding="utf-8")
    return {**summary, "output": str(destination), "top_candidate_leaf_ids": [
        record["leaf_node_id"] for record in scored[:20]
    ]}


def audit_all_terminal_leaves(
    version: str | None, output: str | Path, sample_size: int = 30,
) -> dict[str, Any]:
    """Screen every terminal category with a deterministic bounded sample.

    Small leaves are assessed exhaustively.  For a leaf containing more than
    ``sample_size`` tools, this function selects a stable hash-ordered sample
    of that size.  The result is a broad, zero-LLM *screen* for potentially
    mixed functionality, not a semantic verdict; a later LLM/human review is
    still required before changing a category.
    """
    if sample_size < 2:
        raise ValueError("sample_size must be at least 2")
    destination = Path(output).expanduser().resolve()
    destination.mkdir(parents=True, exist_ok=True)
    with connect() as conn:
        selected = resolve_version(conn, version)
        version_id = selected["id"]
        all_nodes = {
            str(row["id"]): dict(row)
            for row in conn.execute("""
              SELECT id,parent_id,name,definition,depth,tool_count
              FROM taxonomy_nodes WHERE version_id=%s
            """, (version_id,)).fetchall()
        }
        leaves = {
            str(row["id"]): dict(row)
            for row in conn.execute("""
              SELECT n.id,n.parent_id,n.name,n.definition,n.depth,n.tool_count
              FROM taxonomy_nodes n
              WHERE n.version_id=%s
                AND NOT EXISTS(
                  SELECT 1 FROM taxonomy_nodes child
                  WHERE child.version_id=n.version_id AND child.parent_id=n.id
                )
              ORDER BY n.id
            """, (version_id,)).fetchall()
        }
        paths = _paths(all_nodes)
        records: list[dict[str, Any]] = []
        current_id: str | None = None
        current_tools: list[dict[str, Any]] = []

        def flush() -> None:
            nonlocal current_id, current_tools
            if current_id is None:
                return
            leaf = leaves.pop(current_id, None)
            if leaf:
                records.append(_leaf_record(leaf, current_tools, paths.get(current_id, [])))
            current_id, current_tools = None, []

        # PostgreSQL performs the hash ordering inside each leaf.  This bounds
        # the Python memory footprint to one leaf sample instead of retaining
        # vectors for the full million-tool corpus.
        with conn.cursor(name="all_terminal_leaf_vector_audit") as cursor:
            cursor.itersize = 1024
            cursor.execute("""
              WITH terminal_leaves AS (
                SELECT n.id
                FROM taxonomy_nodes n
                WHERE n.version_id=%s
                  AND NOT EXISTS(
                    SELECT 1 FROM taxonomy_nodes child
                    WHERE child.version_id=n.version_id AND child.parent_id=n.id
                  )
              ), sampled AS (
                SELECT m.node_id,t.id AS tool_id,t.name,t.description,t.server_name,t.marketplace,t.embedding,
                       row_number() OVER (
                         PARTITION BY m.node_id ORDER BY md5(m.tool_id::text)
                       ) AS sample_position
                FROM node_memberships m
                JOIN terminal_leaves leaf ON leaf.id=m.node_id
                JOIN tools t ON t.id=m.tool_id
                WHERE m.version_id=%s
              )
              SELECT node_id,tool_id,name,description,server_name,marketplace,embedding
              FROM sampled WHERE sample_position<=%s
              ORDER BY node_id,sample_position
            """, (version_id, version_id, sample_size))
            for row in cursor:
                node_id = str(row["node_id"])
                if current_id is not None and node_id != current_id:
                    flush()
                current_id = node_id
                current_tools.append(dict(row))
        flush()
        # No sampled rows means a genuine empty leaf; preserve it in the report.
        for leaf_id, leaf in leaves.items():
            records.append(_leaf_record(leaf, [], paths.get(leaf_id, [])))

    scored = [record for record in records if record["audit_status"] == "scored"]
    scored.sort(key=lambda record: (-float(record["risk_score"]), record["tool_count"], record["leaf_name"]))
    singleton = sum(record["audit_status"] == "singleton" for record in records)
    empty = sum(record["audit_status"] == "empty_leaf" for record in records)
    insufficient = sum(record["audit_status"] == "insufficient_embeddings" for record in records)
    sampled_leaves = sum(bool(record.get("sampled")) for record in records)
    summary = {
        "version_id": str(version_id), "version_name": selected["name"],
        "created_at": datetime.now(timezone.utc).isoformat(),
        "sample_size_for_large_leaves": sample_size,
        "leaf_count": len(records),
        "tools_in_scope": sum(record["tool_count"] for record in records),
        "sampled_large_leaves": sampled_leaves,
        "scored_multi_tool_leaves": len(scored),
        "singleton_leaves": singleton,
        "empty_leaves": empty,
        "insufficient_embedding_leaves": insufficient,
        "priority_review_multi_tool_leaves": max(1, math.ceil(len(scored) * 0.05)) if scored else 0,
        "risk_score_percentiles": {
            "p50": _percentile([float(record["risk_score"]) for record in scored], 50),
            "p90": _percentile([float(record["risk_score"]) for record in scored], 90),
            "p95": _percentile([float(record["risk_score"]) for record in scored], 95),
            "p99": _percentile([float(record["risk_score"]) for record in scored], 99),
        },
        "files": {"all_leaves": "terminal_leaf_audit.jsonl", "top_candidates": "terminal_leaf_top_candidates.md"},
        "method": (
            "zero-LLM terminal-leaf screen: all small leaves are compared exhaustively; "
            "larger leaves use a deterministic sample of up to %d existing embeddings. "
            "The highest-risk 5%% of multi-tool leaves are priority candidates for semantic review."
        ) % sample_size,
    }
    ordered = [*scored] + sorted(
        (record for record in records if record["audit_status"] != "scored"),
        key=lambda record: (record["audit_status"], record["tool_count"], record["leaf_name"]),
    )
    with (destination / "terminal_leaf_audit.jsonl").open("w", encoding="utf-8") as handle:
        for record in ordered:
            handle.write(json.dumps(record, ensure_ascii=False) + "\n")
    (destination / "terminal_leaf_audit_summary.json").write_text(
        json.dumps(summary, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )
    lines = [
        "# Terminal-leaf vector screen", "",
        f"Taxonomy: **{selected['name']}** (`{version_id}`)", "",
        "This is a read-only, zero-LLM prioritization screen. High risk indicates an internally "
        "dispersed category that should be semantically reviewed before any taxonomy change.", "",
        "## Top candidates", "",
    ]
    for position, record in enumerate(scored[:250], start=1):
        metrics = record["vector_metrics"]
        scope = f"{record['audited_tool_count']}/{record['tool_count']} sampled" if record.get("sampled") else "all tools"
        lines.extend([
            f"### {position}. {record['leaf_name']} — risk {record['risk_score']:.4f}", "",
            f"- Path: {' → '.join(record['path'])}",
            f"- Tools: {record['tool_count']} ({scope}); mean pairwise similarity: {metrics['mean_pairwise_similarity']:.4f}; "
            f"minimum pairwise similarity: {metrics['minimum_pairwise_similarity']:.4f}",
            f"- Definition: {record['definition']}",
            "- Most dissimilar members:",
        ])
        for tool in record["outlier_tools"][:3]:
            lines.append(f"  - `{tool['name']}` ({tool['similarity_to_other_members']:.4f}): {tool['description']}")
        lines.append("")
    (destination / "terminal_leaf_top_candidates.md").write_text("\n".join(lines) + "\n", encoding="utf-8")
    return {**summary, "output": str(destination), "top_candidate_leaf_ids": [
        record["leaf_node_id"] for record in scored[:20]
    ]}
