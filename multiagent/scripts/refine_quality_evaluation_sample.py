#!/usr/bin/env python3
"""Conservatively repair tools exposed by the taxonomy quality audit.

Run inside the API container so psycopg/pgvector and DATABASE_URL are present.
The script never creates taxonomy nodes.  It asks the construction model to
choose among the current leaf and nearest existing leaf prototypes, then moves
only high-confidence rehomes and sends confirmed no-target cases to review.
"""

from __future__ import annotations

import argparse
from collections import Counter
from concurrent.futures import ThreadPoolExecutor, as_completed
import json
import os
from pathlib import Path
import time
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen

import psycopg
from pgvector.psycopg import register_vector
from psycopg.rows import dict_row


SYSTEM = """You repair individual tool assignments in an existing MCP functional taxonomy.
Choose among the supplied existing terminal leaves only. The correct leaf must match
the tool's primary user-facing function, including its operation and target. Topic
similarity alone is insufficient. Tools are practical alternatives when they perform
the same primary function and compatible action family; provider, authentication,
argument names, minor I/O formatting, implementation, and data source may differ.

Return action=rehome only when one candidate is clearly more correct than the current
leaf. Return keep when the current leaf is correct. Return review when no candidate is
reliably correct or the specification is insufficient. Do not force a move. Return one
JSON object with a results array. Each result contains tool_id, action
(keep|rehome|review), target_leaf_id (required only for rehome), confidence (0..1),
and a concise reason."""


def clipped(value: str | None, limit: int) -> str:
    value = value or ""
    return value if len(value) <= limit else value[:limit] + "…"


def taxonomy_index(root: dict) -> tuple[dict[str, dict], dict[str, list[dict]], set[str]]:
    nodes: dict[str, dict] = {}
    paths: dict[str, list[dict]] = {}
    leaves: set[str] = set()

    def visit(node: dict, path: list[dict]) -> None:
        nodes[node["id"]] = node
        current = [*path, node]
        paths[node["id"]] = current
        children = node.get("children") or []
        if not children:
            leaves.add(node["id"])
        for child in children:
            visit(child, current)

    visit(root, [])
    return nodes, paths, leaves


def request(model: str, cases: list[dict]) -> list[dict]:
    body = {
        "model": model,
        "messages": [
            {"role": "developer", "content": SYSTEM},
            {"role": "user", "content": json.dumps({"cases": cases}, ensure_ascii=False)},
        ],
        "response_format": {"type": "json_object"},
        "reasoning_effort": "none",
        "verbosity": "low",
        "max_completion_tokens": 5000,
    }
    req = Request(
        "https://api.openai.com/v1/chat/completions",
        data=json.dumps(body, ensure_ascii=False).encode(),
        headers={"Authorization": f"Bearer {os.environ['OPENAI_API_KEY']}",
                 "Content-Type": "application/json"},
        method="POST",
    )
    error: Exception | None = None
    for attempt in range(5):
        try:
            with urlopen(req, timeout=180) as response:
                raw = json.loads(response.read())
            return json.loads(raw["choices"][0]["message"]["content"])["results"]
        except (HTTPError, URLError, TimeoutError, OSError, KeyError,
                json.JSONDecodeError) as exc:
            error = exc
            time.sleep(min(2 ** attempt, 16))
    raise RuntimeError(f"Repair planner failed after retries: {error}")


def compact_path(path: list[dict]) -> list[dict]:
    return [{"name": n.get("name", ""), "definition": clipped(n.get("definition"), 700)}
            for n in path]


def affected_tools(evidence_path: Path) -> tuple[set[str], dict[str, list[str]]]:
    affected: set[str] = set()
    reasons: dict[str, list[str]] = {}

    def add(tool_id: str, reason: str) -> None:
        affected.add(tool_id)
        reasons.setdefault(tool_id, []).append(reason)

    for line in evidence_path.read_text(encoding="utf-8").splitlines():
        row = json.loads(line)
        judgement = row["judgement"]
        focal_id = row["audit"]["focal_tool_id"]
        mate_id = row["audit"]["comparison_tool_id"]
        if judgement.get("assignment") != "yes":
            add(focal_id, f"assignment={judgement.get('assignment')}: {judgement.get('rationale','')}")
        if judgement.get("comparability") != "yes":
            reason = f"same-leaf comparability={judgement.get('comparability')}: {judgement.get('rationale','')}"
            add(focal_id, reason)
            add(mate_id, reason)
    return affected, reasons


def nearest_candidates(conn, version_id, embedding, leaves: set[str], limit: int) -> list[dict]:
    conn.execute("SET LOCAL hnsw.ef_search=192")
    rows = conn.execute("""
      SELECT v.leaf_node_id,v.vector_kind,1-(v.embedding <=> %s) AS similarity
      FROM leaf_vectors v
      WHERE v.version_id=%s AND v.vector_kind='prototype'
      ORDER BY v.embedding <=> %s LIMIT %s
    """, (embedding, version_id, embedding, max(limit * 2, 40))).fetchall()
    best: dict[str, dict] = {}
    for row in rows:
        leaf_id = str(row["leaf_node_id"])
        if leaf_id not in leaves:
            continue
        item = {"leaf_node_id": leaf_id, "similarity": float(row["similarity"]),
                "vector_kind": str(row["vector_kind"])}
        if leaf_id not in best or item["similarity"] > best[leaf_id]["similarity"]:
            best[leaf_id] = item
    return sorted(best.values(), key=lambda x: -x["similarity"])[:limit]


def nearest_tool_candidates(conn, version_id, tool_id: str, embedding,
                            leaves: set[str], limit: int) -> list[dict]:
    """Find candidate leaves through nearby real tools, not only leaf prototypes.

    A broad or imperfect prototype can hide the correct destination.  Real tools
    expose leaves that already contain close functional matches and give the judge
    concrete evidence about what each candidate leaf currently represents.
    """
    conn.execute("SET LOCAL hnsw.ef_search=256")
    # Keep the ANN query on `tools` isolated: joining memberships in the same
    # nearest-neighbour query makes PostgreSQL abandon the HNSW index and scan
    # the million-tool table once per audit item.
    neighbors = conn.execute("""
      SELECT id,name,description,function_signature,
             1-(embedding <=> %s) AS similarity
      FROM tools
      WHERE embedding IS NOT NULL AND id<>%s
      ORDER BY embedding <=> %s
      LIMIT %s
    """, (embedding, tool_id, embedding, max(limit * 12, 160))).fetchall()
    if not neighbors:
        return []
    neighbor_by_id = {str(row["id"]): row for row in neighbors}
    rows = conn.execute("""
      SELECT m.tool_id,n.id AS leaf_node_id
      FROM node_memberships m
      JOIN taxonomy_nodes n ON n.id=m.node_id AND n.version_id=m.version_id
      WHERE m.version_id=%s AND m.tool_id=ANY(%s) AND n.id=ANY(%s)
    """, (version_id, list(neighbor_by_id), list(leaves))).fetchall()
    rows = sorted(
        rows,
        key=lambda item: -float(neighbor_by_id[str(item["tool_id"])]["similarity"]),
    )
    best: dict[str, dict] = {}
    for row in rows:
        leaf_id = str(row["leaf_node_id"])
        neighbor = neighbor_by_id[str(row["tool_id"])]
        if leaf_id in best:
            continue
        best[leaf_id] = {
            "leaf_node_id": leaf_id,
            "similarity": float(neighbor["similarity"]),
            "vector_kind": "nearest_real_tool",
            "example_tool": {
                "id": str(neighbor["id"]),
                "name": neighbor["name"],
                "description": clipped(neighbor["description"], 900),
                "function_signature": clipped(neighbor["function_signature"], 900),
            },
        }
        if len(best) >= limit:
            break
    return list(best.values())


def attach_leaf_examples(conn, candidates: list[dict], per_leaf: int = 2) -> None:
    leaf_ids = [item["leaf_node_id"] for item in candidates]
    if not leaf_ids:
        return
    rows = conn.execute("""
      SELECT c.leaf_id,t.id,t.name,t.description,t.function_signature
      FROM unnest(%s::uuid[]) AS c(leaf_id)
      CROSS JOIN LATERAL (
        SELECT tool_id FROM node_memberships
        WHERE node_id=c.leaf_id ORDER BY tool_id LIMIT %s
      ) m
      JOIN tools t ON t.id=m.tool_id
    """, (leaf_ids, per_leaf)).fetchall()
    examples: dict[str, list[dict]] = {}
    for row in rows:
        examples.setdefault(str(row["leaf_id"]), []).append({
            "id": str(row["id"]),
            "name": row["name"],
            "description": clipped(row["description"], 700),
            "function_signature": clipped(row["function_signature"], 700),
        })
    for item in candidates:
        item["example_tools"] = examples.get(item["leaf_node_id"], [])


def source_leaf(conn, version_id, tool_id: str, leaves: set[str]) -> str | None:
    row = conn.execute("""
      SELECT n.id FROM node_memberships m JOIN taxonomy_nodes n ON n.id=m.node_id
      WHERE m.version_id=%s AND m.tool_id=%s ORDER BY n.depth DESC LIMIT 1
    """, (version_id, tool_id)).fetchone()
    value = str(row["id"]) if row else None
    return value if value in leaves else None


def move_tool(conn, version_id, tool_id: str, source_id: str, target_id: str,
              paths: dict[str, list[dict]], confidence: float, reason: str) -> None:
    source_path = paths[source_id]
    target_path = paths[target_id]
    source_ids = {str(n["id"]) for n in source_path}
    target_ids = {str(n["id"]) for n in target_path}
    obsolete_nodes = list(source_ids - target_ids)
    source_parents = {str(n["parent_id"]) for n in source_path if n.get("parent_id")}
    target_parents = {str(n["parent_id"]) for n in target_path if n.get("parent_id")}
    obsolete_parents = list(source_parents - target_parents)
    if obsolete_nodes:
        conn.execute("DELETE FROM node_memberships WHERE version_id=%s AND tool_id=%s AND node_id=ANY(%s)",
                     (version_id, tool_id, obsolete_nodes))
    if obsolete_parents:
        conn.execute("DELETE FROM assignments WHERE version_id=%s AND tool_id=%s AND parent_node_id=ANY(%s)",
                     (version_id, tool_id, obsolete_parents))
    for node in target_path:
        conn.execute("""
          INSERT INTO node_memberships(version_id,node_id,tool_id) VALUES(%s,%s,%s)
          ON CONFLICT(node_id,tool_id) DO NOTHING
        """, (version_id, node["id"], tool_id))
        if node.get("parent_id"):
            conn.execute("""
              INSERT INTO assignments(version_id,parent_node_id,tool_id,category_key,confidence,source,reason)
              VALUES(%s,%s,%s,%s,%s,'quality_evaluation_repair',%s)
              ON CONFLICT(parent_node_id,tool_id) DO UPDATE SET
                category_key=excluded.category_key,confidence=excluded.confidence,
                source=excluded.source,reason=excluded.reason,created_at=now()
            """, (version_id, node["parent_id"], tool_id, node["category_key"], confidence, reason))
    conn.execute("DELETE FROM direct_leaf_routes WHERE version_id=%s AND tool_id=%s", (version_id, tool_id))
    conn.execute("DELETE FROM taxonomy_drift_buffer WHERE version_id=%s AND tool_id=%s", (version_id, tool_id))


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--taxonomy", default="/work/exports/classifier-only-large-scale-tools/taxonomy.json")
    parser.add_argument("--evidence", default="/work/exports/taxonomy-quality-evaluation/evaluation_evidence.jsonl")
    parser.add_argument("--output", default="/work/exports/taxonomy-quality-evaluation/repair")
    parser.add_argument("--run", default="large-scale-tools")
    parser.add_argument("--model", default="gpt-5.6-luna")
    parser.add_argument("--candidate-limit", type=int, default=18)
    parser.add_argument("--nearest-real-tools", action="store_true")
    parser.add_argument("--minimum-confidence", type=float, default=0.85)
    parser.add_argument("--workers", type=int, default=8)
    parser.add_argument("--batch-size", type=int, default=4)
    parser.add_argument("--apply", action="store_true")
    parser.add_argument(
        "--force-review-to-nearest",
        action="store_true",
        help=("place review decisions in the nearest existing terminal leaf and clear "
              "their review marker; creates no new taxonomy nodes"),
    )
    args = parser.parse_args()

    taxonomy = json.loads(Path(args.taxonomy).read_text(encoding="utf-8"))
    nodes, paths, leaves = taxonomy_index(taxonomy["root"])
    affected, diagnostic_reasons = affected_tools(Path(args.evidence))
    output = Path(args.output)
    output.mkdir(parents=True, exist_ok=True)

    with psycopg.connect(os.environ["DATABASE_URL"], row_factory=dict_row) as conn:
        register_vector(conn)
        version = conn.execute("SELECT id,name FROM taxonomy_versions WHERE name=%s", (args.run,)).fetchone()
        if not version:
            raise ValueError(f"taxonomy version not found: {args.run}")
        version_id = version["id"]
        cases = []
        for position, tool_id in enumerate(sorted(affected), start=1):
            row = conn.execute("SELECT id,name,function_signature,description,embedding FROM tools WHERE id=%s",
                               (tool_id,)).fetchone()
            current = source_leaf(conn, version_id, tool_id, leaves)
            if not row or row["embedding"] is None or current is None:
                continue
            prototype_candidates = nearest_candidates(
                conn, version_id, row["embedding"], leaves, args.candidate_limit
            )
            tool_candidates = (
                nearest_tool_candidates(
                    conn, version_id, tool_id, row["embedding"], leaves, args.candidate_limit
                )
                if args.nearest_real_tools else []
            )
            candidates_by_leaf: dict[str, dict] = {}
            for item in [*tool_candidates, *prototype_candidates]:
                leaf_id = item["leaf_node_id"]
                previous = candidates_by_leaf.get(leaf_id)
                if previous is None or item["similarity"] > previous["similarity"]:
                    candidates_by_leaf[leaf_id] = item
            candidates = sorted(
                candidates_by_leaf.values(), key=lambda item: -item["similarity"]
            )[:args.candidate_limit]
            attach_leaf_examples(conn, candidates)
            if current not in {item["leaf_node_id"] for item in candidates}:
                candidates.append({"leaf_node_id": current, "similarity": None, "vector_kind": "current"})
            cases.append({
                "tool_id": tool_id,
                "tool": {"name": row["name"], "description": clipped(row["description"], 3000),
                         "function_signature": clipped(row["function_signature"], 3000)},
                "diagnostic_reasons": diagnostic_reasons[tool_id],
                "current_leaf_id": current,
                "current_path": compact_path(paths[current]),
                "candidate_leaves": [{**item, "path": compact_path(paths[item["leaf_node_id"]])}
                                     for item in candidates],
            })
            if position % 50 == 0:
                print(f"prepared {position}/{len(affected)}", flush=True)

    plan_path = output / "repair_plan.json"
    existing: dict[str, dict] = {}
    if plan_path.exists():
        existing = {row["tool_id"]: row for row in json.loads(plan_path.read_text())["results"]}
    batches = [[case for case in cases[i:i + args.batch_size] if case["tool_id"] not in existing]
               for i in range(0, len(cases), args.batch_size)]
    batches = [batch for batch in batches if batch]
    with ThreadPoolExecutor(max_workers=args.workers) as pool:
        futures = {pool.submit(request, args.model, batch): batch for batch in batches}
        for future in as_completed(futures):
            for result in future.result():
                existing[str(result["tool_id"])] = result
            plan_path.write_text(json.dumps({"model": args.model, "results": list(existing.values())},
                                            ensure_ascii=False, indent=2), encoding="utf-8")
            print(f"planned {len(existing)}/{len(cases)}", flush=True)

    counters = Counter()
    report = []
    case_by_tool = {case["tool_id"]: case for case in cases}
    if args.apply:
        with psycopg.connect(os.environ["DATABASE_URL"], row_factory=dict_row) as conn:
            for tool_id, decision in sorted(existing.items()):
                case = case_by_tool.get(tool_id)
                if not case:
                    continue
                action = str(decision.get("action") or "review")
                confidence = float(decision.get("confidence") or 0)
                source = source_leaf(conn, version_id, tool_id, leaves)
                target = str(decision.get("target_leaf_id") or "")
                outcome = {"tool_id": tool_id, "requested_action": action,
                           "confidence": confidence, "source_leaf_id": source,
                           "target_leaf_id": target or None, "reason": decision.get("reason")}
                valid_candidates = {x["leaf_node_id"] for x in case["candidate_leaves"]}
                if action == "rehome" and confidence >= args.minimum_confidence and source \
                        and target in valid_candidates and target in leaves and target != source:
                    move_tool(conn, version_id, tool_id, source, target, paths, confidence,
                              f"quality evaluation repair: {decision.get('reason','')}")
                    outcome["applied_action"] = "rehome"
                elif action == "review" and args.force_review_to_nearest and source:
                    nearest = next(
                        (str(item["leaf_node_id"]) for item in case["candidate_leaves"]
                         if str(item["leaf_node_id"]) in leaves),
                        source,
                    )
                    move_tool(
                        conn, version_id, tool_id, source, nearest, paths, confidence,
                        "forced existing-leaf repair after quality evaluation: "
                        f"{decision.get('reason', '')}",
                    )
                    outcome["target_leaf_id"] = nearest
                    outcome["applied_action"] = (
                        "forced_rehome" if nearest != source else "forced_keep"
                    )
                elif action == "review" and confidence >= args.minimum_confidence and source:
                    conn.execute("""
                      INSERT INTO taxonomy_drift_buffer(version_id,node_id,tool_id,reason,confidence)
                      VALUES(%s,%s,%s,%s,%s)
                      ON CONFLICT(node_id,tool_id) DO UPDATE SET
                        reason=excluded.reason,confidence=excluded.confidence,created_at=now()
                    """, (version_id, source, tool_id, "quality_evaluation_no_safe_target", confidence))
                    outcome["applied_action"] = "review"
                else:
                    outcome["applied_action"] = "keep"
                counters[outcome["applied_action"]] += 1
                report.append(outcome)
            conn.execute("""
              UPDATE taxonomy_nodes n SET tool_count=coalesce(c.cnt,0)
              FROM (SELECT n2.id,count(m.tool_id)::bigint AS cnt FROM taxonomy_nodes n2
                    LEFT JOIN node_memberships m ON m.node_id=n2.id
                    WHERE n2.version_id=%s GROUP BY n2.id) c
              WHERE n.id=c.id AND n.version_id=%s
            """, (version_id, version_id))
            conn.commit()
    else:
        for decision in existing.values():
            counters[str(decision.get("action") or "review")] += 1
    (output / "repair_report.jsonl").write_text(
        "".join(json.dumps(row, ensure_ascii=False) + "\n" for row in report), encoding="utf-8")
    summary = {"affected_tools": len(affected), "planned_tools": len(existing),
               "applied": args.apply, "outcomes": dict(counters), "model": args.model,
               "minimum_confidence": args.minimum_confidence}
    (output / "repair_summary.json").write_text(json.dumps(summary, indent=2) + "\n")
    print(json.dumps(summary, indent=2))


if __name__ == "__main__":
    main()
