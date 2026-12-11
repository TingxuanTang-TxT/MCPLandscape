"""Rehome tools from semantically mixed leaves into existing compatible leaves.

This is deliberately different from the earlier small-leaf remediation path:
it never creates child categories and never creates singleton leaves.  A
vector proposal is generated first; only tools with a strong, well-separated
match to an *existing* terminal leaf are eligible for movement.  Everything
else stays where it is (and, if it was already unresolved, stays in the human
review queue) rather than being forced into a speculative category.
"""

from __future__ import annotations

import json
import sys
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Iterable

from .direct_leaf_vector_router import _paths
from .postgres_database import audit, connect
from .taxonomy_exporter import resolve_version


DEFAULT_MIN_SIMILARITY = 0.68
DEFAULT_MIN_MARGIN = 0.035
DEFAULT_CANDIDATE_LIMIT = 96
DEFAULT_TARGET_MIN_TOOLS = 2
DEFAULT_SINGLETON_MIN_SIMILARITY = 0.74
DEFAULT_SINGLETON_MIN_MARGIN = 0.06


def _mixed_source_leaf_ids(review_path: str | Path, minimum_confidence: float) -> set[str]:
    """Read raw semantic verdicts, including schema-invalid evidence-id replies.

    The previous LLM review occasionally returned an invalid evidence id while
    still giving a useful, well-formed ``mixed`` diagnosis.  The verdict is
    retained here because this is only a candidate source list; actual moves
    still require an independent local vector match.
    """
    source_ids: set[str] = set()
    with Path(review_path).open(encoding="utf-8") as handle:
        for line in handle:
            if not line.strip():
                continue
            row = json.loads(line)
            review = row.get("review") or {}
            if (
                review.get("verdict") == "mixed"
                and float(review.get("confidence") or 0) >= minimum_confidence
                and row.get("leaf_node_id")
            ):
                source_ids.add(str(row["leaf_node_id"]))
    if not source_ids:
        raise ValueError("The review file contains no high-confidence mixed-leaf verdicts")
    return source_ids


def _terminal_leaf_metadata(conn, version_id) -> dict[str, dict[str, Any]]:
    rows = conn.execute("""
      SELECT n.id,n.name,n.depth,n.tool_count
      FROM taxonomy_nodes n
      WHERE n.version_id=%s
        AND NOT EXISTS(SELECT 1 FROM taxonomy_nodes child WHERE child.parent_id=n.id)
    """, (version_id,)).fetchall()
    return {str(row["id"]): dict(row) for row in rows}


def prepare_global_rehome_prototypes(version: str | None) -> dict[str, Any]:
    """Build local terminal-leaf centroids from existing tool embeddings.

    Unlike ``prepare-leaf-vectors`` this makes no embedding-model request: it
    uses the already stored tool vectors and PostgreSQL/pgvector's ``avg``
    aggregate.  These prototypes are therefore especially appropriate for a
    rehoming decision: each target represents the tools already in that leaf.
    """
    with connect() as conn:
        selected = resolve_version(conn, version)
        version_id = selected["id"]
        leaves = _terminal_leaf_metadata(conn, version_id)
        cursor = conn.execute("""
          INSERT INTO leaf_vectors(version_id,leaf_node_id,vector_kind,embedding)
          SELECT %s,m.node_id,'prototype',avg(t.embedding)
          FROM node_memberships m
          JOIN tools t ON t.id=m.tool_id
          JOIN taxonomy_nodes n ON n.id=m.node_id
          WHERE m.version_id=%s AND t.embedding IS NOT NULL
            AND NOT EXISTS(SELECT 1 FROM taxonomy_nodes child WHERE child.parent_id=n.id)
          GROUP BY m.node_id
          ON CONFLICT(version_id,leaf_node_id,vector_kind) DO UPDATE SET
            embedding=excluded.embedding,created_at=now()
        """, (version_id, version_id))
        prototype_count = int(conn.execute("""
          SELECT count(*) AS n FROM leaf_vectors
          WHERE version_id=%s AND vector_kind='prototype'
        """, (version_id,)).fetchone()["n"])
        root = conn.execute(
            "SELECT id FROM taxonomy_nodes WHERE version_id=%s AND parent_id IS NULL", (version_id,)
        ).fetchone()
        if root:
            audit(conn, version_id, root["id"], "global_leaf_rehomer", "local_prototypes_prepared", {
                "physical_leaves": len(leaves), "prototypes_available": prototype_count,
                "upserted_prototypes": cursor.rowcount,
                "method": "pgvector avg over existing terminal memberships; no API calls",
            })
        conn.commit()
    return {
        "version_id": str(version_id), "version_name": selected["name"],
        "physical_leaves": len(leaves), "prototypes_available": prototype_count,
        "upserted_prototypes": cursor.rowcount,
        "method": "local database aggregation; no LLM or embedding API call",
    }


def _nearest_existing_leaves(conn, version_id, embedding, candidate_limit: int) -> list[dict[str, Any]]:
    """Return nearest leaf-vector rows; collapse vector kinds in Python.

    We intentionally fetch a wider HNSW neighbourhood and filter out mixed or
    tiny target leaves afterwards.  This preserves use of the pgvector index
    instead of issuing a costly all-leaf Cartesian comparison for every tool.
    """
    conn.execute("SET LOCAL hnsw.ef_search = 128")
    rows = conn.execute("""
      SELECT leaf_node_id,vector_kind,1-(embedding <=> %s) AS similarity
      FROM leaf_vectors
      WHERE version_id=%s AND vector_kind='prototype'
      ORDER BY embedding <=> %s
      LIMIT %s
    """, (embedding, version_id, embedding, candidate_limit)).fetchall()
    best: dict[str, dict[str, Any]] = {}
    for row in rows:
        leaf_id = str(row["leaf_node_id"])
        candidate = {
            "leaf_node_id": leaf_id,
            "vector_kind": str(row["vector_kind"]),
            "similarity": float(row["similarity"]),
        }
        if leaf_id not in best or candidate["similarity"] > best[leaf_id]["similarity"]:
            best[leaf_id] = candidate
    return sorted(best.values(), key=lambda item: (-item["similarity"], item["leaf_node_id"]))


def propose_global_leaf_rehoming(
    version: str | None,
    review_path: str | Path,
    output: str | Path,
    minimum_confidence: float = 0.90,
    minimum_similarity: float = DEFAULT_MIN_SIMILARITY,
    minimum_margin: float = DEFAULT_MIN_MARGIN,
    candidate_limit: int = DEFAULT_CANDIDATE_LIMIT,
    target_min_tools: int = DEFAULT_TARGET_MIN_TOOLS,
) -> dict[str, Any]:
    """Produce a local, auditable rehoming proposal without altering taxonomy data."""
    if not 0 <= minimum_confidence <= 1 or not 0 <= minimum_similarity <= 1:
        raise ValueError("confidence and similarity thresholds must be between 0 and 1")
    if minimum_margin < 0 or candidate_limit < 4 or target_min_tools < 2:
        raise ValueError("candidate limit must be >=4, target minimum tools >=2, and margin non-negative")
    source_leaf_ids = _mixed_source_leaf_ids(review_path, minimum_confidence)
    destination = Path(output).expanduser().resolve()
    destination.mkdir(parents=True, exist_ok=True)
    records_path = destination / "global_leaf_rehome_proposals.jsonl"
    summary_path = destination / "global_leaf_rehome_proposal_summary.json"

    with connect() as conn:
        selected = resolve_version(conn, version)
        version_id = selected["id"]
        leaves = _terminal_leaf_metadata(conn, version_id)
        active_sources = source_leaf_ids.intersection(leaves)
        if not active_sources:
            raise ValueError("None of the reviewed mixed leaves are current physical leaves")
        prototype_vectors = int(conn.execute("""
          SELECT count(*) AS n FROM leaf_vectors
          WHERE version_id=%s AND vector_kind='prototype'
        """, (version_id,)).fetchone()["n"])
        if prototype_vectors < 2:
            raise ValueError(
                f"local leaf prototypes are unavailable ({prototype_vectors}/{len(leaves)}); "
                "run prepare-global-leaf-rehome-prototypes before proposing global rehoming"
            )

        counters: Counter[str] = Counter()
        proposed_source_leaves: set[str] = set()
        proposed_target_leaves: set[str] = set()
        with records_path.open("w", encoding="utf-8") as handle:
            with conn.cursor(name="global_leaf_rehome_sources") as cursor:
                cursor.itersize = 512
                cursor.execute("""
                  SELECT m.node_id AS source_leaf_id,t.id AS tool_id,t.embedding
                  FROM node_memberships m JOIN tools t ON t.id=m.tool_id
                  WHERE m.version_id=%s AND m.node_id=ANY(%s) AND t.embedding IS NOT NULL
                  ORDER BY m.node_id,t.id
                """, (version_id, list(active_sources)))
                for position, row in enumerate(cursor, start=1):
                    source_id = str(row["source_leaf_id"])
                    candidates = _nearest_existing_leaves(
                        conn, version_id, row["embedding"], candidate_limit
                    )
                    eligible = [
                        item for item in candidates
                        if item["leaf_node_id"] != source_id
                        and item["leaf_node_id"] not in active_sources
                        and item["leaf_node_id"] in leaves
                        and int(leaves[item["leaf_node_id"]]["tool_count"]) >= target_min_tools
                    ]
                    result: dict[str, Any] = {
                        "tool_id": str(row["tool_id"]),
                        "source_leaf_id": source_id,
                        "source_leaf_name": leaves[source_id]["name"],
                        "action": "retain_for_review",
                        "reason": "no_trusted_existing_leaf_candidate",
                    }
                    if len(eligible) >= 2:
                        top, runner_up = eligible[:2]
                        margin = top["similarity"] - runner_up["similarity"]
                        result.update({
                            "top_similarity": top["similarity"],
                            "top_margin": margin,
                            "target_leaf_id": top["leaf_node_id"],
                            "target_leaf_name": leaves[top["leaf_node_id"]]["name"],
                            "target_leaf_tool_count": int(leaves[top["leaf_node_id"]]["tool_count"]),
                            "vector_kind": top["vector_kind"],
                        })
                        if top["similarity"] >= minimum_similarity and margin >= minimum_margin:
                            result["action"] = "rehome"
                            result["reason"] = "strong_existing_leaf_vector_match"
                            proposed_source_leaves.add(source_id)
                            proposed_target_leaves.add(top["leaf_node_id"])
                        else:
                            result["reason"] = "candidate_below_rehome_threshold"
                    elif len(eligible) == 1:
                        top = eligible[0]
                        result.update({
                            "top_similarity": top["similarity"],
                            "target_leaf_id": top["leaf_node_id"],
                            "target_leaf_name": leaves[top["leaf_node_id"]]["name"],
                            "target_leaf_tool_count": int(leaves[top["leaf_node_id"]]["tool_count"]),
                            "vector_kind": top["vector_kind"],
                            "reason": "no_distinct_runner_up_for_safe_margin",
                        })
                    counters[result["action"]] += 1
                    handle.write(json.dumps(result, ensure_ascii=False) + "\n")
                    if position % 1000 == 0:
                        print(f"\rAnalysed {position:,} mixed-leaf tools; proposed {counters['rehome']:,} moves", end="", file=sys.stderr, flush=True)
        if counters:
            print(file=sys.stderr)
        root = conn.execute(
            "SELECT id FROM taxonomy_nodes WHERE version_id=%s AND parent_id IS NULL", (version_id,)
        ).fetchone()
        if root:
            audit(conn, version_id, root["id"], "global_leaf_rehomer", "proposal_created", {
                "source_review_file": str(Path(review_path).resolve()),
                "mixed_source_leaves": len(active_sources),
                "tool_records": sum(counters.values()),
                "proposed_moves": counters["rehome"],
                "retained_for_review": counters["retain_for_review"],
                "minimum_similarity": minimum_similarity,
                "minimum_margin": minimum_margin,
                "target_min_tools": target_min_tools,
            })
        conn.commit()
    summary = {
        "version_id": str(version_id), "version_name": selected["name"],
        "created_at": datetime.now(timezone.utc).isoformat(),
        "review_path": str(Path(review_path).resolve()),
        "proposal": str(records_path),
        "mixed_source_leaves": len(active_sources),
        "tools_analysed": sum(counters.values()),
        "proposed_rehomes": counters["rehome"],
        "retained_for_review": counters["retain_for_review"],
        "source_leaves_with_moves": len(proposed_source_leaves),
        "target_leaves_receiving_tools": len(proposed_target_leaves),
        "minimum_similarity": minimum_similarity,
        "minimum_margin": minimum_margin,
        "target_min_tools": target_min_tools,
        "method": "local pgvector retrieval; no LLM calls; never creates nodes or singleton leaves",
    }
    summary_path.write_text(json.dumps(summary, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return summary


def propose_singleton_leaf_rehoming(
    version: str | None,
    output: str | Path,
    minimum_similarity: float = DEFAULT_SINGLETON_MIN_SIMILARITY,
    minimum_margin: float = DEFAULT_SINGLETON_MIN_MARGIN,
    candidate_limit: int = DEFAULT_CANDIDATE_LIMIT,
    target_min_tools: int = DEFAULT_TARGET_MIN_TOOLS,
) -> dict[str, Any]:
    """Read-only, high-precision relocation candidates for singleton leaves.

    A singleton is *not* presumed erroneous: it is moved only when its sole
    tool has a clearly superior vector match to an established multi-tool
    terminal leaf.  We preserve all other singletons as potentially unique
    capabilities.  This emits the same proposal format used by
    :func:`apply_global_leaf_rehoming`, so the normal target-quality filter
    and atomic apply path can be reused without creating any nodes.
    """
    if not 0 <= minimum_similarity <= 1 or minimum_margin < 0:
        raise ValueError("similarity must be in [0, 1] and margin non-negative")
    if candidate_limit < 4 or target_min_tools < 2:
        raise ValueError("candidate limit must be >=4 and target minimum tools >=2")

    destination = Path(output).expanduser().resolve()
    destination.mkdir(parents=True, exist_ok=True)
    records_path = destination / "singleton_leaf_rehome_proposals.jsonl"
    summary_path = destination / "singleton_leaf_rehome_proposal_summary.json"

    with connect() as conn:
        selected = resolve_version(conn, version)
        version_id = selected["id"]
        leaves = _terminal_leaf_metadata(conn, version_id)
        singleton_ids = {
            leaf_id for leaf_id, leaf in leaves.items() if int(leaf["tool_count"]) == 1
        }
        prototypes = int(conn.execute("""
          SELECT count(*) AS n FROM leaf_vectors
          WHERE version_id=%s AND vector_kind='prototype'
        """, (version_id,)).fetchone()["n"])
        if prototypes < 2:
            raise ValueError("leaf prototypes unavailable; run prepare-global-leaf-rehome-prototypes first")

        counters: Counter[str] = Counter()
        target_ids: set[str] = set()
        source_ids: set[str] = set()
        with records_path.open("w", encoding="utf-8") as handle:
            with conn.cursor(name="singleton_leaf_rehome_sources") as cursor:
                cursor.itersize = 512
                cursor.execute("""
                  SELECT m.node_id AS source_leaf_id,t.id AS tool_id,t.embedding
                  FROM node_memberships m
                  JOIN tools t ON t.id=m.tool_id
                  WHERE m.version_id=%s AND m.node_id=ANY(%s) AND t.embedding IS NOT NULL
                  ORDER BY m.node_id,t.id
                """, (version_id, list(singleton_ids)))
                for position, row in enumerate(cursor, start=1):
                    source_id = str(row["source_leaf_id"])
                    candidates = _nearest_existing_leaves(
                        conn, version_id, row["embedding"], candidate_limit
                    )
                    eligible = [
                        item for item in candidates
                        if item["leaf_node_id"] != source_id
                        and item["leaf_node_id"] in leaves
                        and int(leaves[item["leaf_node_id"]]["tool_count"]) >= target_min_tools
                    ]
                    result: dict[str, Any] = {
                        "tool_id": str(row["tool_id"]),
                        "source_leaf_id": source_id,
                        "source_leaf_name": leaves[source_id]["name"],
                        "action": "retain_singleton",
                        "reason": "no_safe_existing_leaf_candidate",
                    }
                    if len(eligible) >= 2:
                        top, runner_up = eligible[:2]
                        margin = top["similarity"] - runner_up["similarity"]
                        result.update({
                            "top_similarity": top["similarity"],
                            "top_margin": margin,
                            "target_leaf_id": top["leaf_node_id"],
                            "target_leaf_name": leaves[top["leaf_node_id"]]["name"],
                            "target_leaf_tool_count": int(leaves[top["leaf_node_id"]]["tool_count"]),
                            "vector_kind": top["vector_kind"],
                        })
                        if top["similarity"] >= minimum_similarity and margin >= minimum_margin:
                            result["action"] = "rehome"
                            result["reason"] = "high_precision_existing_leaf_vector_match"
                            source_ids.add(source_id)
                            target_ids.add(top["leaf_node_id"])
                        else:
                            result["reason"] = "candidate_below_singleton_rehome_threshold"
                    elif len(eligible) == 1:
                        top = eligible[0]
                        result.update({
                            "top_similarity": top["similarity"],
                            "target_leaf_id": top["leaf_node_id"],
                            "target_leaf_name": leaves[top["leaf_node_id"]]["name"],
                            "target_leaf_tool_count": int(leaves[top["leaf_node_id"]]["tool_count"]),
                            "vector_kind": top["vector_kind"],
                            "reason": "no_distinct_runner_up_for_safe_margin",
                        })
                    counters[str(result["action"])] += 1
                    handle.write(json.dumps(result, ensure_ascii=False) + "\n")
                    if position % 1000 == 0:
                        print(
                            f"\\rAnalysed {position:,} singleton leaves; proposed {counters['rehome']:,} moves",
                            end="", file=sys.stderr, flush=True,
                        )
        if counters:
            print(file=sys.stderr)
        root = conn.execute(
            "SELECT id FROM taxonomy_nodes WHERE version_id=%s AND parent_id IS NULL", (version_id,)
        ).fetchone()
        if root:
            audit(conn, version_id, root["id"], "singleton_leaf_rehomer", "proposal_created", {
                "singleton_source_leaves": len(singleton_ids),
                "tools_analysed": sum(counters.values()),
                "proposed_moves": counters["rehome"],
                "retained_singletons": counters["retain_singleton"],
                "minimum_similarity": minimum_similarity,
                "minimum_margin": minimum_margin,
                "target_min_tools": target_min_tools,
                "method": "local pgvector retrieval only; no LLM or embedding API calls",
            })
        conn.commit()
    summary = {
        "version_id": str(version_id), "version_name": selected["name"],
        "created_at": datetime.now(timezone.utc).isoformat(),
        "proposal": str(records_path), "singleton_source_leaves": len(singleton_ids),
        "tools_analysed": sum(counters.values()), "proposed_rehomes": counters["rehome"],
        "retained_singletons": counters["retain_singleton"],
        "source_leaves_with_moves": len(source_ids),
        "target_leaves_receiving_tools": len(target_ids),
        "minimum_similarity": minimum_similarity, "minimum_margin": minimum_margin,
        "target_min_tools": target_min_tools,
        "method": "high-precision local vector retrieval; no LLM calls; retains uncertain unique tools",
    }
    summary_path.write_text(json.dumps(summary, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return summary


def _proposal_records(path: str | Path, minimum_similarity: float, minimum_margin: float) -> list[dict[str, Any]]:
    chosen: dict[str, dict[str, Any]] = {}
    with Path(path).open(encoding="utf-8") as handle:
        for line in handle:
            if not line.strip():
                continue
            row = json.loads(line)
            if (
                row.get("action") == "rehome"
                and row.get("source_leaf_id")
                and row.get("target_leaf_id")
                and float(row.get("top_similarity") or 0) >= minimum_similarity
                and float(row.get("top_margin") or 0) >= minimum_margin
            ):
                chosen[str(row["tool_id"])] = row
    return [chosen[key] for key in sorted(chosen)]


def _trusted_target_leaf_ids(
    audit_path: str | Path,
    review_path: str | Path | None,
    maximum_risk: float,
    minimum_mean_similarity: float,
) -> set[str]:
    """Return terminal leaves that are safe destinations for a rehome.

    A merely nearby vector is insufficient: a destination must either have a
    direct semantic ``coherent`` verdict or pass two independent local checks
    from the full terminal-leaf audit.  This avoids moving tools from one
    mixed leaf into another broad, internally inconsistent one.
    """
    trusted: set[str] = set()
    with Path(audit_path).open(encoding="utf-8") as handle:
        for line in handle:
            if not line.strip():
                continue
            row = json.loads(line)
            if row.get("audit_status") != "scored":
                continue
            metrics = row.get("vector_metrics") or {}
            risk = row.get("risk_score")
            mean = metrics.get("mean_pairwise_similarity")
            if (
                isinstance(risk, (int, float)) and isinstance(mean, (int, float))
                and float(risk) <= maximum_risk and float(mean) >= minimum_mean_similarity
            ):
                trusted.add(str(row["leaf_node_id"]))
    if review_path:
        with Path(review_path).open(encoding="utf-8") as handle:
            for line in handle:
                if not line.strip():
                    continue
                row = json.loads(line)
                review = row.get("review") or {}
                if (
                    review.get("verdict") == "coherent"
                    and float(review.get("confidence") or 0) >= 0.90
                    and row.get("leaf_node_id")
                ):
                    trusted.add(str(row["leaf_node_id"]))
    return trusted


def filter_global_leaf_rehome_proposal(
    proposal_path: str | Path,
    audit_path: str | Path,
    output: str | Path,
    review_path: str | Path | None = None,
    maximum_risk: float = 0.45,
    minimum_mean_similarity: float = 0.55,
) -> dict[str, Any]:
    """Filter a raw proposal to destinations proven internally coherent.

    The result has the same JSONL form as the raw proposal and can be passed
    directly to :func:`apply_global_leaf_rehoming`.  It is read-only.
    """
    if not 0 <= maximum_risk <= 1 or not -1 <= minimum_mean_similarity <= 1:
        raise ValueError("target coherence thresholds are out of range")
    trusted = _trusted_target_leaf_ids(
        audit_path, review_path, maximum_risk, minimum_mean_similarity
    )
    destination = Path(output).expanduser().resolve()
    destination.mkdir(parents=True, exist_ok=True)
    records_path = destination / "trusted_global_leaf_rehome_proposals.jsonl"
    counters: Counter[str] = Counter()
    with Path(proposal_path).open(encoding="utf-8") as source, records_path.open("w", encoding="utf-8") as target:
        for line in source:
            if not line.strip():
                continue
            row = json.loads(line)
            if row.get("action") == "rehome" and str(row.get("target_leaf_id")) not in trusted:
                row["action"] = "retain_for_review"
                row["reason"] = "target_leaf_not_independently_coherent"
            counters[str(row.get("action") or "unknown")] += 1
            target.write(json.dumps(row, ensure_ascii=False) + "\n")
    summary = {
        "created_at": datetime.now(timezone.utc).isoformat(),
        "raw_proposal": str(Path(proposal_path).resolve()),
        "audit_path": str(Path(audit_path).resolve()),
        "review_path": str(Path(review_path).resolve()) if review_path else None,
        "proposal": str(records_path),
        "trusted_target_leaves": len(trusted),
        "approved_rehomes": counters["rehome"],
        "retained_for_review": counters["retain_for_review"],
        "maximum_target_risk": maximum_risk,
        "minimum_target_mean_pairwise_similarity": minimum_mean_similarity,
        "method": "target must be semantically coherent or pass independent low-risk/high-coherence vector checks",
    }
    (destination / "trusted_global_leaf_rehome_proposal_summary.json").write_text(
        json.dumps(summary, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )
    return summary


def _recompute_tool_counts(conn, version_id) -> None:
    conn.execute("""
      UPDATE taxonomy_nodes n SET tool_count=0
      WHERE n.version_id=%s
    """, (version_id,))
    conn.execute("""
      UPDATE taxonomy_nodes n SET tool_count=counts.n
      FROM (
        SELECT node_id,count(*)::bigint AS n
        FROM node_memberships WHERE version_id=%s GROUP BY node_id
      ) counts
      WHERE n.id=counts.node_id AND n.version_id=%s
    """, (version_id, version_id))


def _delete_now_empty_source_leaves(conn, version_id, source_ids: Iterable[str]) -> int:
    source_ids = list(set(source_ids))
    if not source_ids:
        return 0
    cursor = conn.execute("""
      DELETE FROM taxonomy_nodes n
      WHERE n.version_id=%s AND n.id=ANY(%s) AND n.tool_count=0
        AND NOT EXISTS(SELECT 1 FROM taxonomy_nodes child WHERE child.parent_id=n.id)
    """, (version_id, source_ids))
    return cursor.rowcount


def apply_global_leaf_rehoming(
    version: str | None,
    proposal_path: str | Path,
    output: str | Path,
    minimum_similarity: float = DEFAULT_MIN_SIMILARITY,
    minimum_margin: float = DEFAULT_MIN_MARGIN,
    target_min_tools: int = DEFAULT_TARGET_MIN_TOOLS,
) -> dict[str, Any]:
    """Apply a prepared high-confidence proposal and repair ancestry atomically.

    Only still-valid source/target physical leaves are changed.  Each accepted
    tool gets the full root-to-target-leaf membership path and assignments;
    obsolete source-path memberships and assignments are removed.  No new
    taxonomy node is ever inserted.
    """
    rows = _proposal_records(proposal_path, minimum_similarity, minimum_margin)
    destination = Path(output).expanduser().resolve()
    destination.mkdir(parents=True, exist_ok=True)
    report_path = destination / "global_leaf_rehome_apply_report.jsonl"
    summary_path = destination / "global_leaf_rehome_apply_summary.json"
    with connect() as conn:
        selected = resolve_version(conn, version)
        version_id = selected["id"]
        leaves = _terminal_leaf_metadata(conn, version_id)
        requested_ids = {str(item["source_leaf_id"]) for item in rows} | {str(item["target_leaf_id"]) for item in rows}
        paths = _paths(conn, list(requested_ids))
        applied = skipped = 0
        moved_sources: set[str] = set()
        reasons: Counter[str] = Counter()
        with report_path.open("w", encoding="utf-8") as handle:
            for position, item in enumerate(rows, start=1):
                tool_id = str(item["tool_id"])
                source_id = str(item["source_leaf_id"])
                target_id = str(item["target_leaf_id"])
                outcome = {"tool_id": tool_id, "source_leaf_id": source_id, "target_leaf_id": target_id}
                source = leaves.get(source_id)
                target = leaves.get(target_id)
                if not source or not target:
                    outcome.update(status="skipped", reason="source_or_target_is_no_longer_a_physical_leaf")
                elif int(target["tool_count"]) < target_min_tools:
                    outcome.update(status="skipped", reason="target_leaf_is_now_too_small")
                elif not paths.get(source_id) or not paths.get(target_id):
                    outcome.update(status="skipped", reason="source_or_target_path_missing")
                else:
                    exists = conn.execute("""
                      SELECT 1 FROM node_memberships
                      WHERE version_id=%s AND node_id=%s AND tool_id=%s
                    """, (version_id, source_id, tool_id)).fetchone()
                    if not exists:
                        outcome.update(status="skipped", reason="tool_is_no_longer_in_source_leaf")
                    else:
                        source_path = paths[source_id]
                        target_path = paths[target_id]
                        source_node_ids = {str(node["id"]) for node in source_path}
                        target_node_ids = {str(node["id"]) for node in target_path}
                        source_parent_ids = {str(node["parent_id"]) for node in source_path if node["parent_id"]}
                        target_parent_ids = {str(node["parent_id"]) for node in target_path if node["parent_id"]}
                        obsolete_nodes = list(source_node_ids - target_node_ids)
                        obsolete_parents = list(source_parent_ids - target_parent_ids)
                        if obsolete_nodes:
                            conn.execute("""
                              DELETE FROM node_memberships
                              WHERE version_id=%s AND tool_id=%s AND node_id=ANY(%s)
                            """, (version_id, tool_id, obsolete_nodes))
                        if obsolete_parents:
                            conn.execute("""
                              DELETE FROM assignments
                              WHERE version_id=%s AND tool_id=%s AND parent_node_id=ANY(%s)
                            """, (version_id, tool_id, obsolete_parents))
                        reason = (
                            f"global_leaf_rehome source={source_id}; target={target_id}; "
                            f"cosine_similarity={float(item['top_similarity']):.4f}; "
                            f"cosine_margin={float(item['top_margin']):.4f}"
                        )
                        for node in target_path:
                            conn.execute("""
                              INSERT INTO node_memberships(version_id,node_id,tool_id)
                              VALUES(%s,%s,%s) ON CONFLICT(node_id,tool_id) DO NOTHING
                            """, (version_id, node["id"], tool_id))
                            if node["parent_id"] is not None:
                                conn.execute("""
                                  INSERT INTO assignments(
                                    version_id,parent_node_id,tool_id,category_key,confidence,source,reason
                                  ) VALUES(%s,%s,%s,%s,%s,'global_leaf_rehome_vector',%s)
                                  ON CONFLICT(parent_node_id,tool_id) DO UPDATE SET
                                    category_key=excluded.category_key,confidence=excluded.confidence,
                                    source=excluded.source,reason=excluded.reason,created_at=now()
                                """, (
                                    version_id, node["parent_id"], tool_id, node["category_key"],
                                    max(0.55, float(item["top_similarity"])), reason,
                                ))
                        conn.execute("""
                          INSERT INTO direct_leaf_routes(
                            version_id,tool_id,leaf_node_id,similarity,margin,vector_kind
                          ) VALUES(%s,%s,%s,%s,%s,'global_rehome')
                          ON CONFLICT(version_id,tool_id) DO UPDATE SET
                            leaf_node_id=excluded.leaf_node_id,similarity=excluded.similarity,
                            margin=excluded.margin,vector_kind=excluded.vector_kind,created_at=now()
                        """, (version_id, tool_id, target_id, item["top_similarity"], item["top_margin"]))
                        conn.execute("""
                          DELETE FROM taxonomy_drift_buffer WHERE version_id=%s AND tool_id=%s
                        """, (version_id, tool_id))
                        outcome.update(status="applied", reason="rehome_applied")
                        applied += 1
                        moved_sources.add(source_id)
                if outcome.get("status") == "skipped":
                    skipped += 1
                reasons[str(outcome["reason"])] += 1
                handle.write(json.dumps(outcome, ensure_ascii=False) + "\n")
                if position % 1000 == 0:
                    conn.commit()
                    print(f"\rApplied {applied:,}/{position:,} proposed rehomes", end="", file=sys.stderr, flush=True)
        if rows:
            print(file=sys.stderr)
        _recompute_tool_counts(conn, version_id)
        deleted_empty = _delete_now_empty_source_leaves(conn, version_id, moved_sources)
        if deleted_empty:
            _recompute_tool_counts(conn, version_id)
        root = conn.execute(
            "SELECT id FROM taxonomy_nodes WHERE version_id=%s AND parent_id IS NULL", (version_id,)
        ).fetchone()
        if root:
            audit(conn, version_id, root["id"], "global_leaf_rehomer", "proposal_applied", {
                "proposal_path": str(Path(proposal_path).resolve()), "proposed": len(rows),
                "applied": applied, "skipped": skipped, "empty_source_leaves_deleted": deleted_empty,
                "minimum_similarity": minimum_similarity, "minimum_margin": minimum_margin,
                "target_min_tools": target_min_tools, "outcomes": dict(reasons),
            })
        conn.commit()
    summary = {
        "version_id": str(version_id), "version_name": selected["name"],
        "created_at": datetime.now(timezone.utc).isoformat(),
        "proposal": str(Path(proposal_path).resolve()), "report": str(report_path),
        "proposed_rehomes": len(rows), "applied_rehomes": applied, "skipped": skipped,
        "empty_source_leaves_deleted": deleted_empty, "outcomes": dict(reasons),
        "method": "existing-leaf rehoming only; no taxonomy nodes or singleton leaves created",
    }
    summary_path.write_text(json.dumps(summary, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return summary
