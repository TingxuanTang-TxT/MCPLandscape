"""LLM confirmation for vector-flagged terminal taxonomy leaves.

This is deliberately read-only.  It reviews a bounded deterministic sample of
each candidate leaf and reports whether its members appear functionally
interchangeable.  It never creates, moves, or deletes categories/tools.
"""

from __future__ import annotations

import concurrent.futures
import json
import math
from collections import defaultdict
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from .model_api_client import LLM
from .platform_settings import Settings
from .postgres_database import connect, record_usage
from .taxonomy_exporter import resolve_version


REVIEW_SYSTEM = """You audit terminal categories in an MCP-tool taxonomy.

For a terminal category to be valid, its tools must be near substitutes: they
should offer substantially the same core user-facing function, even if they
use different providers, credentials, argument names, data formats, or return
schemas. For example, two tools that send email can be substitutes; a tool
that sends email and another that only reads email are not.

Assess the representative tools supplied for one leaf. Return "coherent" only
when the evidence supports one shared substitutable function. Return "mixed"
when the sample contains two or more clearly different core functions. Return
"uncertain" when descriptions do not permit a reliable decision. Do not infer
meaning from tool names alone. Do not propose taxonomy edits in this task.

Return exactly this JSON object:
{
  "verdict": "coherent" | "mixed" | "uncertain",
  "confidence": number from 0 to 1,
  "diagnosis": "brief evidence-based explanation",
  "evidence_tool_ids": ["up to five supplied tool ids that support the conclusion"]
}
"""


def _short(value: str, limit: int) -> str:
    value = " ".join((value or "").split())
    return value if len(value) <= limit else value[: limit - 1] + "…"


def _load_candidates(audit_path: str | Path, fraction: float) -> list[dict[str, Any]]:
    if not 0 < fraction <= 1:
        raise ValueError("fraction must be in (0, 1]")
    with Path(audit_path).open(encoding="utf-8") as handle:
        scored = [
            json.loads(line) for line in handle if line.strip()
            and json.loads(line).get("audit_status") == "scored"
        ]
    scored.sort(key=lambda item: -float(item["risk_score"]))
    return scored[: max(1, math.ceil(len(scored) * fraction))]


def _sample_tools(conn, version_id, leaf_ids: list[str], sample_size: int) -> dict[str, list[dict[str, Any]]]:
    grouped: dict[str, list[dict[str, Any]]] = defaultdict(list)
    if not leaf_ids:
        return grouped
    with conn.cursor(name="terminal_leaf_semantic_review_tools") as cursor:
        cursor.itersize = 1024
        cursor.execute("""
          WITH sampled AS (
            SELECT m.node_id,t.id AS tool_id,t.name,t.function_signature,t.description,
                   t.server_name,t.marketplace,
                   row_number() OVER (
                     PARTITION BY m.node_id ORDER BY md5(m.tool_id::text)
                   ) AS sample_position
            FROM node_memberships m
            JOIN tools t ON t.id=m.tool_id
            WHERE m.version_id=%s AND m.node_id=ANY(%s)
          )
          SELECT node_id,tool_id,name,function_signature,description,server_name,marketplace
          FROM sampled WHERE sample_position<=%s ORDER BY node_id,sample_position
        """, (version_id, leaf_ids, sample_size))
        for row in cursor:
            grouped[str(row["node_id"])].append(dict(row))
    return grouped


def _payload(candidate: dict[str, Any], tools: list[dict[str, Any]]) -> dict[str, Any]:
    return {
        "current_leaf": {
            "id": candidate["leaf_node_id"],
            "name": candidate["leaf_name"],
            "definition": candidate.get("definition", ""),
            "path": candidate.get("path", []),
            "total_member_count": candidate["tool_count"],
            "sample_member_count": len(tools),
            "vector_metrics": candidate.get("vector_metrics", {}),
        },
        "representative_tools": [{
            "tool_id": str(tool["tool_id"]),
            "name": str(tool.get("name") or tool["tool_id"]),
            "function_signature": _short(str(tool.get("function_signature") or ""), 280),
            "description": _short(str(tool.get("description") or ""), 560),
        } for tool in tools],
    }


def _validate(review: Any, tool_ids: set[str]) -> tuple[bool, str]:
    if not isinstance(review, dict):
        return False, "response is not an object"
    if review.get("verdict") not in {"coherent", "mixed", "uncertain"}:
        return False, "invalid verdict"
    confidence = review.get("confidence")
    if not isinstance(confidence, (int, float)) or not 0 <= float(confidence) <= 1:
        return False, "invalid confidence"
    if not isinstance(review.get("diagnosis"), str) or not review["diagnosis"].strip():
        return False, "missing diagnosis"
    evidence = review.get("evidence_tool_ids")
    if not isinstance(evidence, list) or len(evidence) > 5 or not all(isinstance(item, str) for item in evidence):
        return False, "invalid evidence tool ids"
    if not set(evidence).issubset(tool_ids):
        return False, "evidence includes an unknown tool"
    return True, "ok"


def _review_one(llm: LLM, candidate: dict[str, Any], tools: list[dict[str, Any]]) -> dict[str, Any]:
    if len(tools) < 2:
        return {
            "leaf_node_id": candidate["leaf_node_id"], "leaf_name": candidate["leaf_name"],
            "path": candidate.get("path", []), "tool_count": candidate["tool_count"],
            "sampled_tool_count": len(tools), "risk_score": candidate["risk_score"],
            "review_valid": False, "validation_reason": "fewer than two sampled tools", "review": None,
        }
    review = llm.cached_json(
        REVIEW_SYSTEM,
        {"task": "terminal_leaf_interchangeability_audit", "schema_version": 1},
        _payload(candidate, tools),
        "terminal_leaf_interchangeability_review",
    )
    valid, reason = _validate(review, {str(tool["tool_id"]) for tool in tools})
    return {
        "leaf_node_id": candidate["leaf_node_id"], "leaf_name": candidate["leaf_name"],
        "path": candidate.get("path", []), "tool_count": candidate["tool_count"],
        "sampled_tool_count": len(tools), "risk_score": candidate["risk_score"],
        "vector_metrics": candidate.get("vector_metrics", {}),
        "review_valid": valid, "validation_reason": reason, "review": review,
    }


def review_terminal_leaf_candidates(
    version: str | None, audit_path: str | Path, output: str | Path, settings: Settings,
    fraction: float = 0.05, sample_size: int = 30, workers: int = 16,
) -> dict[str, Any]:
    """Semantic-review the highest-risk fraction from a terminal-leaf audit."""
    if sample_size < 2 or workers < 1:
        raise ValueError("sample_size must be at least 2 and workers must be positive")
    candidates = _load_candidates(audit_path, fraction)
    destination = Path(output).expanduser().resolve()
    destination.mkdir(parents=True, exist_ok=True)
    with connect() as conn:
        selected = resolve_version(conn, version)
        version_id = selected["id"]
        samples = _sample_tools(conn, version_id, [row["leaf_node_id"] for row in candidates], sample_size)
    llm = LLM(settings.api_base_url, settings.model, settings.embedding_model)
    results: list[dict[str, Any]] = []
    errors = 0
    with concurrent.futures.ThreadPoolExecutor(max_workers=workers, thread_name_prefix="leaf-semantic-review") as pool:
        pending = {
            pool.submit(_review_one, llm, candidate, samples.get(candidate["leaf_node_id"], [])): candidate
            for candidate in candidates
        }
        for future in concurrent.futures.as_completed(pending):
            candidate = pending[future]
            try:
                results.append(future.result())
            except Exception as exc:
                errors += 1
                results.append({
                    "leaf_node_id": candidate["leaf_node_id"], "leaf_name": candidate["leaf_name"],
                    "path": candidate.get("path", []), "tool_count": candidate["tool_count"],
                    "sampled_tool_count": len(samples.get(candidate["leaf_node_id"], [])),
                    "risk_score": candidate["risk_score"], "review_valid": False,
                    "validation_reason": f"LLM error: {exc}", "review": None,
                })
    results.sort(key=lambda item: -float(item["risk_score"]))
    with (destination / "terminal_leaf_semantic_reviews.jsonl").open("w", encoding="utf-8") as handle:
        for result in results:
            handle.write(json.dumps(result, ensure_ascii=False) + "\n")
    with connect() as conn:
        record_usage(conn, llm.drain_usage(), version_id=version_id, settings=settings)
        conn.commit()
    verdicts: dict[str, int] = defaultdict(int)
    mixed_tools = 0
    valid = 0
    for result in results:
        if result.get("review_valid"):
            valid += 1
            verdict = str(result["review"]["verdict"])
            verdicts[verdict] += 1
            if verdict == "mixed":
                mixed_tools += int(result["tool_count"])
        else:
            verdicts["invalid_or_error"] += 1
    summary = {
        "version_id": str(version_id), "version_name": selected["name"],
        "created_at": datetime.now(timezone.utc).isoformat(),
        "audit_path": str(Path(audit_path).resolve()), "fraction": fraction,
        "candidate_leaves": len(candidates),
        "representative_tools_sent": sum(len(samples.get(row["leaf_node_id"], [])) for row in candidates),
        "valid_reviews": valid, "llm_errors": errors, "verdicts": dict(verdicts),
        "mixed_leaf_count": verdicts["mixed"], "tools_in_mixed_leaves": mixed_tools,
        "report": str(destination / "terminal_leaf_semantic_reviews.jsonl"),
        "method": "read-only semantic confirmation using deterministic samples of up to %d tools per leaf" % sample_size,
    }
    (destination / "terminal_leaf_semantic_review_summary.json").write_text(
        json.dumps(summary, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )
    return summary
