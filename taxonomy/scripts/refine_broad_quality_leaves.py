#!/usr/bin/env python3
"""Split repeatedly heterogeneous terminal leaves using all of their tools."""

from __future__ import annotations

import argparse
import json
import os
import re
import time
from collections import Counter
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen

import psycopg
from psycopg.rows import dict_row


TARGETS = {
    "58c669a1-f4dc-47f2-a778-ceb64434de5c": {
        "name": "Capability and schema discovery",
        "definition": (
            "Read-only discovery of platform capabilities, supported operations, object schemas, "
            "metadata fields, templates, or environment feature availability."
        ),
        "dimension": "Discovered metadata target",
        "minimum": 3,
        "maximum": 7,
    },
    "36e67c73-15cd-48d3-b434-d47f4612df96": {
        "name": "Western and Indian astrology",
        "definition": (
            "Astrological calculations and interpretations based on Western or Indian/Jyotish "
            "systems, excluding Chinese astrological systems."
        ),
        "dimension": "Primary astrological function",
        "minimum": 6,
        "maximum": 12,
    },
}


def clip(value: str | None, limit: int) -> str:
    value = value or ""
    return value if len(value) <= limit else value[:limit] + "…"


def call_model(model: str, developer: str, payload: dict) -> dict:
    body = {
        "model": model,
        "messages": [
            {"role": "developer", "content": developer},
            {"role": "user", "content": json.dumps(payload, ensure_ascii=False)},
        ],
        "response_format": {"type": "json_object"},
        "reasoning_effort": "none",
        "verbosity": "low",
        "max_completion_tokens": 12000,
    }
    req = Request(
        "https://api.openai.com/v1/chat/completions",
        data=json.dumps(body, ensure_ascii=False).encode(),
        headers={"Authorization": f"Bearer {os.environ['OPENAI_API_KEY']}",
                 "Content-Type": "application/json"},
        method="POST",
    )
    error = None
    for attempt in range(5):
        try:
            with urlopen(req, timeout=240) as response:
                raw = json.loads(response.read())
            return json.loads(raw["choices"][0]["message"]["content"])
        except (HTTPError, URLError, TimeoutError, OSError, KeyError, json.JSONDecodeError) as exc:
            error = exc
            time.sleep(min(2 ** attempt, 16))
    raise RuntimeError(f"model request failed: {error}")


def key(value: str, used: set[str]) -> str:
    base = re.sub(r"[^a-z0-9]+", "_", value.lower()).strip("_") or "category"
    candidate = base
    suffix = 2
    while candidate in used:
        candidate = f"{base}_{suffix}"
        suffix += 1
    used.add(candidate)
    return candidate


def design(model: str, node: dict, tools: list[dict], config: dict) -> list[dict]:
    prompt = """You are refining one heterogeneous terminal leaf in an MCP tool taxonomy.
Use every supplied tool, not merely examples. Propose one clear splitting dimension and
categories whose members perform the same primary user-level function or a genuinely
compatible action family. Separate different operations and materially different targets.
Provider, authentication, argument names, and output formatting do not require separate
categories. Category names must be short noun phrases and must not use 'and' or '&' to join
unrelated concepts. Avoid catch-all categories when a functional category is possible.
Prefer categories supported by multiple tools. Do not create a singleton category merely for
a provider or schema difference; distinguish a tool only when its primary user-level function
is materially different. Never combine tools with incompatible primary operations solely to
avoid a singleton.
Return JSON with dimension_name and categories. Each category contains name, definition,
inclusion_criteria, and exclusion_criteria."""
    result = call_model(model, prompt, {
        "current_leaf": {"name": config["name"], "definition": config["definition"]},
        "required_dimension": config["dimension"],
        "category_count_range": [config["minimum"], config["maximum"]],
        "tools": [{"id": t["id"], "name": t["name"],
                   "description": clip(t["description"], 1000),
                   "signature": clip(t["function_signature"], 800)} for t in tools],
    })
    categories = result.get("categories") or []
    if not (config["minimum"] <= len(categories) <= config["maximum"]):
        raise ValueError(f"invalid category count {len(categories)} for {node['name']}")
    used: set[str] = set()
    clean = []
    for category in categories:
        name = str(category.get("name") or "").strip()
        definition = str(category.get("definition") or "").strip()
        if not name or not definition:
            raise ValueError("category lacks name or definition")
        clean.append({
            "key": key(name, used), "name": name, "definition": definition,
            "inclusion_criteria": str(category.get("inclusion_criteria") or "").strip(),
            "exclusion_criteria": str(category.get("exclusion_criteria") or "").strip(),
        })
    return clean


def classify(model: str, tools: list[dict], categories: list[dict]) -> dict[str, str]:
    prompt = """Assign every MCP tool to exactly one supplied category. Match the primary
user-facing operation and target, not merely topic words. You must use only supplied keys and
must not leave a tool unassigned. Return JSON with assignments, each containing tool_id,
category_key, and a concise reason."""
    category_payload = [{"key": c["key"], "name": c["name"],
                         "definition": c["definition"],
                         "inclusion": c["inclusion_criteria"],
                         "exclusion": c["exclusion_criteria"]} for c in categories]
    valid = {c["key"] for c in categories}
    def classify_batch(batch: list[dict]) -> dict[str, str]:
        result: dict[str, str] = {}
        response = call_model(model, prompt, {
            "categories": category_payload,
            "tools": [{"id": t["id"], "name": t["name"],
                       "description": clip(t["description"], 2200),
                       "signature": clip(t["function_signature"], 1600)} for t in batch],
        })
        rows = response.get("assignments") or []
        for row in rows:
            tool_id = str(row.get("tool_id"))
            category = str(row.get("category_key"))
            if tool_id in {t["id"] for t in batch} and category in valid:
                result[tool_id] = category
        missing_tools = [t for t in batch if t["id"] not in result]
        for _ in range(3):
            if not missing_tools:
                break
            retry = call_model(model, prompt, {
                "categories": category_payload,
                "tools": [{"id": t["id"], "name": t["name"],
                           "description": clip(t["description"], 2200),
                           "signature": clip(t["function_signature"], 1600)}
                          for t in missing_tools],
                "instruction": "The previous response omitted these tools. Assign every one.",
            })
            for row in retry.get("assignments") or []:
                tool_id = str(row.get("tool_id"))
                category = str(row.get("category_key"))
                if tool_id in {t["id"] for t in missing_tools} and category in valid:
                    result[tool_id] = category
            missing_tools = [t for t in missing_tools if t["id"] not in result]
        if missing_tools:
            raise ValueError(f"classifier omitted {len(missing_tools)} tools")
        return result

    batches = [tools[start:start + 20] for start in range(0, len(tools), 20)]
    result: dict[str, str] = {}
    workers = max(1, min(int(os.environ.get("QUALITY_REFINE_WORKERS", "12")), len(batches)))
    with ThreadPoolExecutor(max_workers=workers) as pool:
        futures = [pool.submit(classify_batch, batch) for batch in batches]
        for future in as_completed(futures):
            result.update(future.result())
    return result


def apply_split(conn, version_id, node: dict, config: dict, categories: list[dict],
                assignments: dict[str, str]) -> dict:
    conn.execute(
        "UPDATE taxonomy_nodes SET name=%s,definition=%s,splitting_dimension=%s,"
        "dimension_definition=%s,status='complete' WHERE id=%s AND version_id=%s",
        (config["name"], config["definition"], config["dimension"],
         f"Children distinguish tools by {config['dimension'].lower()}.", node["id"], version_id),
    )
    created: dict[str, str] = {}
    for category in categories:
        design_payload = json.dumps({
            "inclusion_criteria": category["inclusion_criteria"],
            "exclusion_criteria": category["exclusion_criteria"],
            "source": "quality_evaluation_structural_refinement",
        })
        row = conn.execute(
            """INSERT INTO taxonomy_nodes
               (version_id,parent_id,category_key,name,definition,depth,status,design,tool_count)
               VALUES(%s,%s,%s,%s,%s,%s,'terminal',%s::jsonb,0)
               RETURNING id""",
            (version_id, node["id"], category["key"], category["name"],
             category["definition"], node["depth"] + 1, design_payload),
        ).fetchone()
        created[category["key"]] = str(row["id"])
    counts = Counter(assignments.values())
    for tool_id, category_key in assignments.items():
        child_id = created[category_key]
        conn.execute(
            "INSERT INTO node_memberships(version_id,node_id,tool_id) VALUES(%s,%s,%s) "
            "ON CONFLICT(node_id,tool_id) DO NOTHING", (version_id, child_id, tool_id),
        )
        conn.execute(
            """INSERT INTO assignments
               (version_id,parent_node_id,tool_id,category_key,confidence,source,reason)
               VALUES(%s,%s,%s,%s,0.95,'quality_structural_refinement',%s)
               ON CONFLICT(parent_node_id,tool_id) DO UPDATE SET
                 category_key=excluded.category_key,confidence=excluded.confidence,
                 source=excluded.source,reason=excluded.reason,created_at=now()""",
            (version_id, node["id"], tool_id, category_key,
             f"split repeated heterogeneous leaf into {category_key}"),
        )
        conn.execute("DELETE FROM direct_leaf_routes WHERE version_id=%s AND tool_id=%s",
                     (version_id, tool_id))
    conn.execute("DELETE FROM leaf_vectors WHERE version_id=%s AND leaf_node_id=%s",
                 (version_id, node["id"]))
    for category_key, child_id in created.items():
        conn.execute("UPDATE taxonomy_nodes SET tool_count=%s WHERE id=%s",
                     (counts[category_key], child_id))
        vector = conn.execute(
            """SELECT avg(t.embedding) AS embedding FROM node_memberships m
               JOIN tools t ON t.id=m.tool_id WHERE m.node_id=%s AND t.embedding IS NOT NULL""",
            (child_id,),
        ).fetchone()["embedding"]
        if vector is not None:
            conn.execute(
                """INSERT INTO leaf_vectors(version_id,leaf_node_id,vector_kind,embedding)
                   VALUES(%s,%s,'prototype',%s),(%s,%s,'definition',%s)
                   ON CONFLICT(version_id,leaf_node_id,vector_kind) DO UPDATE SET
                     embedding=excluded.embedding,created_at=now()""",
                (version_id, child_id, vector, version_id, child_id, vector),
            )
            conn.execute(
                """INSERT INTO category_vectors(node_id,category_key,embedding) VALUES(%s,%s,%s)
                   ON CONFLICT(node_id,category_key) DO UPDATE SET
                     embedding=excluded.embedding,created_at=now()""",
                (node["id"], category_key, vector),
            )
    return {"node_id": str(node["id"]), "old_name": node["name"],
            "new_name": config["name"], "tools": len(assignments),
            "categories": [{"key": c["key"], "name": c["name"],
                            "tools": counts[c["key"]]} for c in categories]}


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--run", default="large-scale-tools")
    parser.add_argument("--model", default="gpt-5.6-luna")
    parser.add_argument("--output", default="/work/exports/taxonomy-quality-evaluation-fixed300-round3/structural-refinement")
    parser.add_argument("--apply", action="store_true")
    args = parser.parse_args()
    output = Path(args.output)
    output.mkdir(parents=True, exist_ok=True)
    with psycopg.connect(os.environ["DATABASE_URL"], row_factory=dict_row) as conn:
        version = conn.execute("SELECT id FROM taxonomy_versions WHERE name=%s", (args.run,)).fetchone()
        if not version:
            raise ValueError("taxonomy version not found")
        version_id = version["id"]
        report = []
        for node_id, config in TARGETS.items():
            node = conn.execute("SELECT * FROM taxonomy_nodes WHERE id=%s AND version_id=%s",
                                (node_id, version_id)).fetchone()
            if not node:
                raise ValueError(f"node missing: {node_id}")
            if conn.execute("SELECT count(*) AS n FROM taxonomy_nodes WHERE parent_id=%s",
                            (node_id,)).fetchone()["n"]:
                raise ValueError(f"node already split: {node_id}")
            tools = conn.execute(
                """SELECT t.id,t.name,t.description,t.function_signature FROM node_memberships m
                   JOIN tools t ON t.id=m.tool_id WHERE m.node_id=%s ORDER BY t.id""", (node_id,),
            ).fetchall()
            categories = design(args.model, node, tools, config)
            assignments = classify(args.model, tools, categories)
            plan = {"node_id": node_id, "config": config, "categories": categories,
                    "assignments": assignments}
            (output / f"{node_id}-plan.json").write_text(
                json.dumps(plan, ensure_ascii=False, indent=2), encoding="utf-8")
            if args.apply:
                report.append(apply_split(conn, version_id, node, config, categories, assignments))
                conn.commit()
            else:
                report.append({"node_id": node_id, "tools": len(tools),
                               "categories": categories})
        (output / "summary.json").write_text(
            json.dumps({"applied": args.apply, "model": args.model, "nodes": report},
                       ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        print(json.dumps(report, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
