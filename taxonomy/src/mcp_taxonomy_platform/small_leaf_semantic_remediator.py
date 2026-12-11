"""LLM review and bounded repair of high-risk small terminal leaves.

This is intentionally narrower than rebuilding a taxonomy.  It reviews only
the highest-risk leaves found by :mod:`small_leaf_vector_auditor`, asks whether
their members are interchangeable, and applies a repair only when the model
returns a complete, high-confidence partition.  Repairs are additive: the old
leaf becomes an internal node and each proposed functional group becomes a new
terminal child.  No tool is deleted and no existing ancestor assignment moves.
"""

from __future__ import annotations

import concurrent.futures
import hashlib
import json
import re
from collections import defaultdict
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from .model_api_client import LLM
from .platform_settings import Settings
from .postgres_database import audit, connect, record_usage
from .taxonomy_exporter import resolve_version


REVIEW_SYSTEM = """You are reviewing terminal categories in an MCP-tool taxonomy.

A terminal category is valid only when all of its tools are functionally interchangeable: a user seeking one tool's core outcome could reasonably substitute another member, even if providers, credentials, input fields, or response formats differ.

Review one category. Return verdict "keep" if every member shares one core user-facing function. Return verdict "split" only if the tools form two or more internally interchangeable groups. Use "needs_human_review" when the descriptions are insufficient or a safe partition is unclear.

For a split, groups must form a complete non-overlapping partition of every supplied tool_id. Group names must be short, singular functional labels; do not use catch-all names, provider names, or labels joined with "and" or "&". A group may contain one tool if no alternative exists, but do not manufacture a split merely because APIs have different parameters.

Do not propose moving a tool elsewhere in the taxonomy. This repair only creates more specific children below the current leaf.

Return JSON with exactly these fields:
{
  "verdict": "keep" | "split" | "needs_human_review",
  "confidence": number from 0 to 1,
  "diagnosis": "short explanation",
  "groups": [
    {"key":"snake_case", "name":"short label", "definition":"functional boundary", "tool_ids":["..."]}
  ]
}
For keep or needs_human_review, groups must be an empty list."""


def _short(value: str, limit: int) -> str:
    value = " ".join((value or "").split())
    return value if len(value) <= limit else value[: limit - 1] + "…"


def _safe_key(value: str, fallback: str) -> str:
    value = re.sub(r"[^a-z0-9]+", "_", (value or "").lower()).strip("_")
    return value[:48] or fallback


def _load_candidates(path: str | Path, fraction: float, limit: int | None) -> list[dict[str, Any]]:
    if not 0 < fraction <= 1:
        raise ValueError("fraction must be in (0, 1]")
    scored: list[dict[str, Any]] = []
    with Path(path).open(encoding="utf-8") as handle:
        for line in handle:
            row = json.loads(line)
            if row.get("audit_status") == "scored":
                scored.append(row)
    # The audit file is sorted already, but making this explicit protects
    # against hand-edited or future report files.
    scored.sort(key=lambda row: -float(row["risk_score"]))
    count = max(1, round(len(scored) * fraction))
    if limit is not None:
        count = min(count, limit)
    return scored[:count]


def _tools_for_leaves(conn, version_id, leaf_ids: list[str]) -> dict[str, list[dict[str, Any]]]:
    grouped: dict[str, list[dict[str, Any]]] = defaultdict(list)
    if not leaf_ids:
        return grouped
    rows = conn.execute("""
      SELECT m.node_id,t.id AS tool_id,t.name,t.function_signature,t.description,t.server_name,t.marketplace
      FROM node_memberships m JOIN tools t ON t.id=m.tool_id
      WHERE m.version_id=%s AND m.node_id=ANY(%s)
      ORDER BY m.node_id,t.id
    """, (version_id, leaf_ids)).fetchall()
    for row in rows:
        grouped[str(row["node_id"])].append(dict(row))
    return grouped


def _review_payload(candidate: dict[str, Any], tools: list[dict[str, Any]]) -> dict[str, Any]:
    return {
        "current_leaf": {
            "id": candidate["leaf_node_id"],
            "name": candidate["leaf_name"],
            "definition": candidate["definition"],
            "path": candidate["path"],
            "vector_audit": candidate.get("vector_metrics", {}),
        },
        "tools": [{
            "tool_id": tool["tool_id"],
            "name": tool["name"],
            "function_signature": _short(tool.get("function_signature", ""), 500),
            "description": _short(tool.get("description", ""), 1000),
            "server_name": tool.get("server_name") or "",
        } for tool in tools],
    }


def _validate_review(review: Any, tool_ids: set[str]) -> tuple[bool, str]:
    if not isinstance(review, dict):
        return False, "response is not an object"
    verdict = review.get("verdict")
    if verdict not in {"keep", "split", "needs_human_review"}:
        return False, "invalid verdict"
    if not isinstance(review.get("confidence"), (int, float)):
        return False, "missing numeric confidence"
    if not isinstance(review.get("diagnosis"), str):
        return False, "missing diagnosis"
    groups = review.get("groups")
    if not isinstance(groups, list):
        return False, "groups is not a list"
    if verdict != "split":
        return (not groups), "non-split review must have no groups"
    if len(groups) < 2:
        return False, "split needs at least two groups"
    seen: set[str] = set()
    names: set[str] = set()
    for group in groups:
        if not isinstance(group, dict):
            return False, "group is not an object"
        if not all(isinstance(group.get(field), str) and group[field].strip() for field in ("key", "name", "definition")):
            return False, "group is missing key, name, or definition"
        name = group["name"].casefold().strip()
        if name in names or "&" in group["name"] or re.search(r"\band\b", group["name"], re.I):
            return False, "group names must be distinct and not joined labels"
        names.add(name)
        members = group.get("tool_ids")
        if not isinstance(members, list) or not members or not all(isinstance(item, str) for item in members):
            return False, "group has invalid tool_ids"
        if len(set(members)) != len(members):
            return False, "group repeats a tool_id"
        if seen.intersection(members):
            return False, "tool assigned to multiple groups"
        seen.update(members)
    if seen != tool_ids:
        return False, "groups do not partition all supplied tools"
    return True, "ok"


def _review_one(llm: LLM, candidate: dict[str, Any], tools: list[dict[str, Any]]) -> dict[str, Any]:
    review = llm.cached_json(
        REVIEW_SYSTEM,
        {"task": "small_leaf_interchangeability_repair", "schema_version": 1},
        _review_payload(candidate, tools),
        "small_leaf_interchangeability_review",
    )
    valid, reason = _validate_review(review, {str(tool["tool_id"]) for tool in tools})
    return {
        "leaf_node_id": candidate["leaf_node_id"],
        "leaf_name": candidate["leaf_name"],
        "path": candidate["path"],
        "tool_count": len(tools),
        "risk_score": candidate["risk_score"],
        "review_valid": valid,
        "validation_reason": reason,
        "review": review,
    }


def _apply_splits(conn, version_id, reviews: list[dict[str, Any]], confidence: float) -> dict[str, int]:
    applied = skipped = tools_split = 0
    for entry in reviews:
        review = entry.get("review") or {}
        if not entry.get("review_valid") or review.get("verdict") != "split" or float(review.get("confidence", 0)) < confidence:
            skipped += 1
            continue
        leaf = conn.execute("""
          SELECT id,depth,tool_count,status FROM taxonomy_nodes
          WHERE id=%s AND version_id=%s
            AND NOT EXISTS(SELECT 1 FROM taxonomy_nodes c WHERE c.parent_id=taxonomy_nodes.id)
          FOR UPDATE
        """, (entry["leaf_node_id"], version_id)).fetchone()
        if not leaf:
            skipped += 1
            continue
        current_ids = {
            str(row["tool_id"]) for row in conn.execute(
                "SELECT tool_id FROM node_memberships WHERE node_id=%s", (leaf["id"],)
            ).fetchall()
        }
        valid, _ = _validate_review(review, current_ids)
        if not valid:
            skipped += 1
            continue
        category_keys: set[str] = set()
        child_rows = []
        for position, group in enumerate(review["groups"], start=1):
            fallback = f"repair_{position}_{hashlib.sha256(group['name'].encode()).hexdigest()[:8]}"
            key = _safe_key(group["key"], fallback)
            while key in category_keys:
                key = f"{key[:40]}_{position}"
            category_keys.add(key)
            child = conn.execute("""
              INSERT INTO taxonomy_nodes(
                version_id,parent_id,category_key,name,definition,depth,status,tool_count
              ) VALUES(%s,%s,%s,%s,%s,%s,'terminal',%s)
              RETURNING id
            """, (
                version_id, leaf["id"], key, group["name"].strip(), group["definition"].strip(),
                int(leaf["depth"]) + 1, len(group["tool_ids"]),
            )).fetchone()
            child_rows.append((child["id"], key, group))
        for child_id, key, group in child_rows:
            with conn.cursor() as cursor:
                cursor.executemany(
                    "INSERT INTO node_memberships(version_id,node_id,tool_id) VALUES(%s,%s,%s)",
                    [(version_id, child_id, tool_id) for tool_id in group["tool_ids"]],
                )
                cursor.executemany("""
                  INSERT INTO assignments(version_id,parent_node_id,tool_id,category_key,confidence,source,reason)
                  VALUES(%s,%s,%s,%s,%s,'small_leaf_semantic_repair',%s)
                """, [
                    (version_id, leaf["id"], tool_id, key, float(review["confidence"]), review["diagnosis"])
                    for tool_id in group["tool_ids"]
                ])
        conn.execute("""
          UPDATE taxonomy_nodes
          SET status='completed',splitting_dimension='Core interchangeable function',
              dimension_definition='Child categories distinguish tools by their core substitutable user-facing function.'
          WHERE id=%s
        """, (leaf["id"],))
        audit(conn, version_id, leaf["id"], "small_leaf_semantic_remediator", "leaf_split_applied", {
            "confidence": float(review["confidence"]), "diagnosis": review["diagnosis"],
            "children": [{"key": key, "name": group["name"], "tool_count": len(group["tool_ids"])} for _, key, group in child_rows],
        })
        applied += 1
        tools_split += len(current_ids)
    conn.commit()
    return {"splits_applied": applied, "reviews_skipped": skipped, "tools_in_applied_splits": tools_split}


def remediate_high_risk_small_leaves(
    version: str | None, audit_path: str | Path, output: str | Path, settings: Settings,
    fraction: float = 0.05, limit: int | None = None, workers: int = 12,
    apply: bool = False, min_apply_confidence: float = 0.85,
) -> dict[str, Any]:
    """Review the top slice of a prior small-leaf audit and optionally apply safe splits."""
    if workers < 1:
        raise ValueError("workers must be positive")
    if not 0 <= min_apply_confidence <= 1:
        raise ValueError("min_apply_confidence must be between 0 and 1")
    candidates = _load_candidates(audit_path, fraction, limit)
    destination = Path(output).expanduser().resolve()
    destination.mkdir(parents=True, exist_ok=True)
    with connect() as conn:
        selected = resolve_version(conn, version)
        version_id = selected["id"]
        grouped_tools = _tools_for_leaves(conn, version_id, [item["leaf_node_id"] for item in candidates])
    llm = LLM(settings.api_base_url, settings.model, settings.embedding_model)
    results: list[dict[str, Any]] = []
    errors = 0
    with concurrent.futures.ThreadPoolExecutor(max_workers=workers, thread_name_prefix="small-leaf-review") as pool:
        future_map = {
            pool.submit(_review_one, llm, candidate, grouped_tools.get(candidate["leaf_node_id"], [])): candidate
            for candidate in candidates
        }
        for future in concurrent.futures.as_completed(future_map):
            candidate = future_map[future]
            try:
                results.append(future.result())
            except Exception as exc:
                errors += 1
                results.append({
                    "leaf_node_id": candidate["leaf_node_id"], "leaf_name": candidate["leaf_name"],
                    "path": candidate["path"], "tool_count": candidate["tool_count"],
                    "risk_score": candidate["risk_score"], "review_valid": False,
                    "validation_reason": f"LLM error: {exc}", "review": None,
                })
    results.sort(key=lambda row: -float(row["risk_score"]))
    with (destination / "high_risk_small_leaf_reviews.jsonl").open("w", encoding="utf-8") as handle:
        for item in results:
            handle.write(json.dumps(item, ensure_ascii=False) + "\n")
    with connect() as conn:
        record_usage(conn, llm.drain_usage(), version_id=version_id, settings=settings)
        conn.commit()
        applied = _apply_splits(conn, version_id, results, min_apply_confidence) if apply else {
            "splits_applied": 0, "reviews_skipped": 0, "tools_in_applied_splits": 0,
        }
    verdicts: dict[str, int] = defaultdict(int)
    valid = 0
    for item in results:
        if item.get("review_valid"):
            valid += 1
            verdicts[str(item["review"]["verdict"])] += 1
        else:
            verdicts["invalid_or_error"] += 1
    summary = {
        "version_id": str(version_id), "version_name": selected["name"],
        "created_at": datetime.now(timezone.utc).isoformat(),
        "audit_path": str(Path(audit_path).resolve()), "fraction": fraction,
        "candidate_leaves": len(candidates), "valid_reviews": valid, "llm_errors": errors,
        "verdicts": dict(verdicts), "apply": apply,
        "minimum_apply_confidence": min_apply_confidence, **applied,
        "report": str(destination / "high_risk_small_leaf_reviews.jsonl"),
    }
    (destination / "high_risk_small_leaf_review_summary.json").write_text(
        json.dumps(summary, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )
    return summary


def apply_small_leaf_review_file(
    version: str | None, reviews_path: str | Path, output: str | Path,
    min_apply_confidence: float = 0.85,
) -> dict[str, Any]:
    """Apply an already-generated review file without another model call."""
    path = Path(reviews_path).expanduser().resolve()
    reviews = [
        json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()
    ]
    with connect() as conn:
        selected = resolve_version(conn, version)
        applied = _apply_splits(conn, selected["id"], reviews, min_apply_confidence)
    result = {
        "version_id": str(selected["id"]), "version_name": selected["name"],
        "reviews_path": str(path), "review_count": len(reviews),
        "minimum_apply_confidence": min_apply_confidence,
        "applied_at": datetime.now(timezone.utc).isoformat(), **applied,
    }
    destination = Path(output).expanduser().resolve()
    destination.mkdir(parents=True, exist_ok=True)
    (destination / "high_risk_small_leaf_apply_summary.json").write_text(
        json.dumps(result, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )
    return result
