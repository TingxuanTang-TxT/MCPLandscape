#!/usr/bin/env python3
"""Run the paired GPT-5.5 taxonomy experiment with recorded MCP-Atlas evidence.

The model first selects tools from local database metadata.  Outputs belonging to
the selected tools are then replayed from MCP-Atlas's reference trajectory so the
model can produce an answer without contacting third-party MCP services.  GPT-5.4
scores each ground-truth claim using the MCP-Atlas rubric.
"""

from __future__ import annotations

import argparse
import ast
import csv
import hashlib
import json
import http.client
import os
import socket
import subprocess
import time
import urllib.error
import urllib.request
from pathlib import Path
from typing import Any

import pandas as pd


HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
COLLECTED = ROOT / "data" / "collected" / "mcp_atlas"
PROCESSED = ROOT / "data" / "processed" / "mcp_atlas"
DEFAULT_VERSION = "1d6779c5-c923-4dff-bc09-bfbf30aaad44"
EXPERIMENT_MODEL = "gpt-5.6-luna"
EXPERIMENT_REASONING_EFFORT = "xhigh"
REPRESENTATIVE_TOOLS_PER_NODE = 3


def parse(raw: Any) -> Any:
    if not isinstance(raw, str):
        return raw
    try:
        return json.loads(raw)
    except json.JSONDecodeError:
        normalized = raw.replace("\r\n", "\n").replace("\r", "\n").replace("\n", "\\n")
        return ast.literal_eval(normalized)


def load_env(path: Path) -> None:
    if not path.exists():
        return
    for line in path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if line and not line.startswith("#") and "=" in line:
            key, value = line.split("=", 1)
            os.environ.setdefault(key, value)


def db_metadata(container: str, mapping_path: Path) -> dict[str, dict[str, Any]]:
    mapping = list(csv.DictReader(mapping_path.open(encoding="utf-8", newline="")))
    names = sorted({name for row in mapping for name in row["matched_db_name"].split(" | ") if name})
    quoted = ",".join("'" + name.replace("'", "''") + "'" for name in names)
    sql = f"""
SELECT json_build_object('id',id,'name',name,'description',description,
 'function_signature',function_signature,'server_name',server_name,
 'taxonomy_path','')::text
FROM tools WHERE name IN ({quoted});
"""
    cmd = ["docker", "exec", container, "psql", "-U", "mcp_taxonomy", "-d", "mcp_taxonomy", "-At", "-c", sql]
    out = subprocess.run(cmd, check=True, capture_output=True, text=True, timeout=180).stdout
    return {row["id"]: row for line in out.splitlines() if line for row in [json.loads(line)]}


def db_node_definitions(container: str, version: str) -> dict[str, str]:
    """Return taxonomy node definitions keyed by their full human-readable path."""
    sql = f"""
WITH RECURSIVE paths AS (
  SELECT id,parent_id,name,definition,ARRAY[name]::text[] names
  FROM taxonomy_nodes WHERE version_id='{version}' AND parent_id IS NULL
  UNION ALL
  SELECT n.id,n.parent_id,n.name,n.definition,p.names||n.name
  FROM taxonomy_nodes n JOIN paths p ON n.parent_id=p.id
  WHERE n.version_id='{version}'
)
SELECT json_build_object('path',array_to_string(names,' / '),'definition',definition)::text
FROM paths;
"""
    cmd = ["docker", "exec", container, "psql", "-U", "mcp_taxonomy", "-d", "mcp_taxonomy", "-At", "-c", sql]
    out = subprocess.run(cmd, check=True, capture_output=True, text=True, timeout=180).stdout
    return {row["path"]: row.get("definition", "") for line in out.splitlines() if line for row in [json.loads(line)]}


def load_node_definition_overrides(path: Path | None) -> dict[str, str]:
    if path is None or str(path).lower() in {"none", "off", "-"}:
        return {}
    if not path.exists():
        raise FileNotFoundError(f"Node-definition override file not found: {path}")
    data = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(data, dict) or not all(isinstance(k, str) and isinstance(v, str) for k, v in data.items()):
        raise ValueError("Node-definition override must be a JSON object of path-to-text strings")
    return data


def load_personalized_subtrees(path: Path | None) -> dict[str, dict[str, Any]]:
    """Load pre-extracted task-specific trees keyed by task id."""
    if path is None or str(path).lower() in {"none", "off", "-"}:
        return {}
    if not path.exists():
        raise FileNotFoundError(f"Personalized subtree file not found: {path}")
    output: dict[str, dict[str, Any]] = {}
    for line_number, line in enumerate(path.read_text(encoding="utf-8").splitlines(), start=1):
        if not line.strip():
            continue
        record = json.loads(line)
        task_id = str(record["task_id"])
        if task_id in output:
            raise ValueError(f"Duplicate task id {task_id!r} in {path}:{line_number}")
        output[task_id] = record
    return output


def resolve_metadata(mapping_path: Path, all_tools: dict[str, dict[str, Any]]) -> dict[str, dict[str, Any]]:
    rows = list(csv.DictReader(mapping_path.open(encoding="utf-8", newline="")))
    by_name: dict[str, list[dict[str, Any]]] = {}
    for tool in all_tools.values():
        by_name.setdefault(tool["name"], []).append(tool)
    resolved = {}
    for row in rows:
        candidates = []
        for name in row["matched_db_name"].split(" | "):
            candidates.extend(by_name.get(name, []))
        if not candidates:
            raise ValueError(f"No local metadata for {row['tool_name']}")
        selected = sorted(candidates, key=lambda x: (x["id"], x["name"]))[0]
        selected = dict(selected)
        selected["taxonomy_path"] = row["taxonomy_path"]
        resolved[row["tool_name"]] = selected
    return resolved


def api_json(
    model: str,
    prompt: str,
    schema_name: str,
    schema: dict[str, Any],
    effort: str,
    prompt_cache_key: str | None = None,
) -> tuple[dict[str, Any], dict[str, Any]]:
    if model.startswith("claude-"):
        payload = {
            "model": model,
            "max_tokens": 16384,
            "messages": [{"role": "user", "content": prompt}],
            "output_config": {
                "effort": effort,
                "format": {"type": "json_schema", "schema": schema},
            },
        }
        anthropic_headers = {
            "x-api-key": os.environ["ANTHROPIC_API_KEY"],
            "anthropic-version": "2023-06-01",
            "content-type": "application/json",
        }
        if os.environ.get("ANTHROPIC_WORKSPACE_ID"):
            anthropic_headers["anthropic-workspace-id"] = os.environ["ANTHROPIC_WORKSPACE_ID"]
        request = urllib.request.Request(
            "https://api.anthropic.com/v1/messages",
            data=json.dumps(payload).encode(),
            headers=anthropic_headers,
        )
        for attempt in range(6):
            try:
                with urllib.request.urlopen(request, timeout=900) as response:
                    body = json.load(response)
                text = "".join(
                    block.get("text", "") for block in body.get("content", [])
                    if block.get("type") == "text"
                )
                raw_usage = body.get("usage", {})
                uncached = int(raw_usage.get("input_tokens", 0) or 0)
                cached = int(raw_usage.get("cache_read_input_tokens", 0) or 0)
                cache_write = int(raw_usage.get("cache_creation_input_tokens", 0) or 0)
                output = int(raw_usage.get("output_tokens", 0) or 0)
                usage = {
                    "input_tokens": uncached + cached + cache_write,
                    "output_tokens": output,
                    "total_tokens": uncached + cached + cache_write + output,
                    "input_tokens_details": {
                        "cached_tokens": cached,
                        "cache_write_tokens": cache_write,
                    },
                }
                return json.loads(text), usage
            except urllib.error.HTTPError as exc:
                detail = exc.read().decode(errors="replace")
                if exc.code not in {429, 500, 502, 503, 504, 529} or attempt == 5:
                    raise RuntimeError(f"Anthropic HTTP {exc.code}: {detail[:1000]}") from exc
                time.sleep(min(60, 2 ** attempt * 5))
            except (urllib.error.URLError, http.client.RemoteDisconnected, ConnectionResetError, TimeoutError, socket.timeout) as exc:
                if attempt == 5:
                    raise RuntimeError(f"Anthropic connection failed after retries: {exc}") from exc
                time.sleep(min(60, 2 ** attempt * 5))
            except json.JSONDecodeError as exc:
                if attempt == 5:
                    raise RuntimeError(f"Anthropic returned invalid JSON after retries: {exc}") from exc
                time.sleep(min(60, 2 ** attempt * 5))

    payload = {
        "model": model,
        "input": [{"role": "user", "content": [{"type": "input_text", "text": prompt}]}],
        "reasoning": {"effort": effort},
        "text": {"format": {"type": "json_schema", "name": schema_name, "strict": True, "schema": schema}},
        # GPT-5.5/GPT-5.4 use automatic prefix caching. A stable stage-level
        # key improves routing of requests that happen to share a long prefix.
        "prompt_cache_retention": "24h",
    }
    if prompt_cache_key:
        payload["prompt_cache_key"] = prompt_cache_key
    request = urllib.request.Request(
        "https://api.openai.com/v1/responses",
        data=json.dumps(payload).encode(),
        headers={"Authorization": f"Bearer {os.environ['OPENAI_API_KEY']}", "Content-Type": "application/json"},
    )
    for attempt in range(6):
        try:
            with urllib.request.urlopen(request, timeout=900) as response:
                body = json.load(response)
            text = "".join(
                part.get("text", "") for item in body.get("output", [])
                for part in item.get("content", []) if part.get("type") == "output_text"
            )
            return json.loads(text), body.get("usage", {})
        except urllib.error.HTTPError as exc:
            detail = exc.read().decode(errors="replace")
            if exc.code not in {429, 500, 502, 503, 504} or attempt == 5:
                raise RuntimeError(f"OpenAI HTTP {exc.code}: {detail[:1000]}") from exc
            time.sleep(min(60, 2 ** attempt * 5))
        except (urllib.error.URLError, http.client.RemoteDisconnected, ConnectionResetError, TimeoutError, socket.timeout) as exc:
            if attempt == 5:
                raise RuntimeError(f"OpenAI connection failed after retries: {exc}") from exc
            time.sleep(min(60, 2 ** attempt * 5))
        except json.JSONDecodeError as exc:
            # Structured output is normally valid JSON, but an occasional
            # malformed or concatenated payload should not terminate a shard.
            if attempt == 5:
                raise RuntimeError(f"OpenAI returned invalid JSON after retries: {exc}") from exc
            time.sleep(min(60, 2 ** attempt * 5))


def tool_record(name: str, metadata: dict[str, dict[str, Any]]) -> dict[str, Any]:
    tool = metadata[name]
    signature = tool["function_signature"]
    try:
        signature = parse(signature)
    except (ValueError, SyntaxError):
        # The database contains both JSON Schema and source-like signatures.
        # Both are useful model-facing metadata, so retain non-JSON forms verbatim.
        pass
    return {"name": name, "description": tool["description"], "input_schema": signature}


def concise_capability(name: str, metadata: dict[str, dict[str, Any]]) -> str:
    """Return a short, schema-free capability cue from local tool metadata."""
    description = " ".join(str(metadata[name].get("description", "")).split())
    if description:
        # A short leading sentence is generally the metadata's clearest routing
        # cue. Keep the prompt bounded even when database descriptions are long.
        first_sentence = description.split(". ", 1)[0].strip()
        if len(first_sentence) > 180:
            first_sentence = first_sentence[:177].rstrip() + "..."
        return first_sentence
    return name.split("_", 1)[-1].replace("_", " ").replace("-", " ")


def node_routing_profiles(
    names: list[str],
    metadata: dict[str, dict[str, Any]],
    limit: int = REPRESENTATIVE_TOOLS_PER_NODE,
) -> dict[str, dict[str, list[str]]]:
    """Build capability-only routing cues for every induced taxonomy node.

    Capability examples are derived from supplied candidate metadata. Tool names
    are deliberately omitted until traversal reaches a tool-bearing frontier.
    Selection prefers provider diversity and never uses task labels or answers.
    """
    descendants: dict[str, set[str]] = {}
    for name in names:
        parts = [part.strip() for part in metadata[name]["taxonomy_path"].split(" / ") if part.strip()]
        for index in range(len(parts)):
            path = " / ".join(parts[: index + 1])
            descendants.setdefault(path, set()).add(name)

    profiles: dict[str, dict[str, list[str]]] = {}
    for path, descendant_names in descendants.items():
        ordered = sorted(descendant_names)
        chosen: list[str] = []
        seen_providers: set[str] = set()
        for name in ordered:
            provider = tool_provider(name)
            if provider not in seen_providers:
                chosen.append(name)
                seen_providers.add(provider)
                if len(chosen) == limit:
                    break
        if len(chosen) < limit:
            chosen.extend(name for name in ordered if name not in chosen)
            chosen = chosen[:limit]
        profiles[path] = {
            "representative_capabilities": [concise_capability(name, metadata) for name in chosen],
        }
    return profiles


def induced_taxonomy(
    names: list[str],
    metadata: dict[str, dict[str, Any]],
    node_definitions: dict[str, str],
) -> list[dict[str, Any]]:
    """Build the minimal taxonomy forest induced by a task's candidate tools.

    Only nodes on candidate-tool paths are retained. Tools are attached to their
    mapped terminal node, so unrelated branches and tools never enter the prompt.
    """
    roots: dict[str, dict[str, Any]] = {}
    profiles = node_routing_profiles(names, metadata)
    for name in names:
        parts = [part.strip() for part in metadata[name]["taxonomy_path"].split(" / ") if part.strip()]
        if not parts:
            raise ValueError(f"Tool {name!r} has an empty taxonomy path")
        siblings = roots
        path_parts: list[str] = []
        node: dict[str, Any] | None = None
        for part in parts:
            path_parts.append(part)
            full_path = " / ".join(path_parts)
            node = siblings.setdefault(part, {
                "node": part,
                "definition": node_definitions.get(full_path, ""),
                **profiles.get(full_path, {}),
                "children": {},
                "tools": [],
            })
            siblings = node["children"]
        assert node is not None
        node["tools"].append(tool_record(name, metadata))

    def serialize(nodes: dict[str, dict[str, Any]]) -> list[dict[str, Any]]:
        output = []
        for key in sorted(nodes):
            node = nodes[key]
            item = {
                "node": node["node"],
                "definition": node["definition"],
                "children": serialize(node["children"]),
                "tools": sorted(node["tools"], key=lambda tool: tool["name"]),
            }
            if not item["definition"]:
                item.pop("definition")
            if not item["children"]:
                item.pop("children")
            if not item["tools"]:
                item.pop("tools")
            output.append(item)
        return output

    return serialize(roots)


def tool_block(
    names: list[str],
    metadata: dict[str, dict[str, Any]],
    taxonomy: bool,
    node_definitions: dict[str, str],
) -> str:
    if taxonomy:
        return json.dumps({"taxonomy": induced_taxonomy(names, metadata, node_definitions)}, ensure_ascii=False)
    records = []
    for name in names:
        records.append(tool_record(name, metadata))
    return json.dumps(records, ensure_ascii=False)


def enabled_tool_names(frame: pd.DataFrame) -> list[str]:
    """Return the stable union of ENABLED_TOOLS across a dataframe."""
    names: set[str] = set()
    for raw in frame["ENABLED_TOOLS"]:
        for tool in parse(raw):
            names.add(tool if isinstance(tool, str) else str(tool["name"]))
    return sorted(names)


def task_enabled_tool_names(raw: Any) -> list[str]:
    """Return one task's ENABLED_TOOLS as a stable, deduplicated name list."""
    names = {
        tool if isinstance(tool, str) else str(tool["name"])
        for tool in parse(raw)
    }
    return sorted(names)


def taxonomy_domain(name: str, metadata: dict[str, dict[str, Any]]) -> str:
    """Return the first semantic domain below the common 'MCP Tools' root."""
    parts = [part.strip() for part in metadata[name]["taxonomy_path"].split(" / ") if part.strip()]
    return parts[1] if len(parts) > 1 else parts[0]


def tool_provider(name: str) -> str:
    """Return the stable provider prefix used in MCP-Atlas tool names."""
    return name.split("_", 1)[0].lower()


def replace_with_unrelated_distractors(
    task_id: str,
    enabled: list[str],
    required: list[str],
    metadata: dict[str, dict[str, Any]],
) -> list[str]:
    """Keep enabled reference tools and replace every distractor deterministically.

    A distractor is operationally unrelated only if both its major taxonomy
    domain and provider differ from every reference-trajectory tool. Candidate
    count is preserved exactly. Reference tools absent from ENABLED_TOOLS remain
    absent, preserving the four known MCP-Atlas candidate-pool inconsistencies.
    """
    enabled_set = set(enabled)
    required_with_metadata = {name for name in required if name in metadata}
    correct = enabled_set & set(required)
    distractor_count = len(enabled_set) - len(correct)
    required_domains = {taxonomy_domain(name, metadata) for name in required_with_metadata}
    required_providers = {tool_provider(name) for name in required_with_metadata}
    pool = [
        name for name in metadata
        if name not in required_with_metadata
        and taxonomy_domain(name, metadata) not in required_domains
        and tool_provider(name) not in required_providers
    ]
    pool.sort(key=lambda name: hashlib.sha256(f"{task_id}\0{name}".encode()).hexdigest())
    if len(pool) < distractor_count:
        raise ValueError(
            f"Task {task_id!r} needs {distractor_count} unrelated distractors, "
            f"but only {len(pool)} satisfy the domain/provider constraints"
        )
    result = sorted(correct | set(pool[:distractor_count]))
    if len(result) != len(enabled_set):
        raise AssertionError("Unrelated-distractor replacement changed candidate count")
    for name in set(result) - correct:
        if taxonomy_domain(name, metadata) in required_domains:
            raise AssertionError(f"Distractor {name!r} shares a required taxonomy domain")
        if tool_provider(name) in required_providers:
            raise AssertionError(f"Distractor {name!r} shares a required provider")
    return result


def add_unrelated_distractors(
    task_id: str,
    enabled: list[str],
    required: list[str],
    metadata: dict[str, dict[str, Any]],
    additional_count: int,
) -> list[str]:
    """Preserve the original pool and append new unrelated tools deterministically."""
    if additional_count < 0:
        raise ValueError("additional_count must be non-negative")
    enabled_set = set(enabled)
    required_with_metadata = {name for name in required if name in metadata}
    required_domains = {taxonomy_domain(name, metadata) for name in required_with_metadata}
    required_providers = {tool_provider(name) for name in required_with_metadata}
    pool = [
        name for name in metadata
        if name not in enabled_set
        and name not in required_with_metadata
        and taxonomy_domain(name, metadata) not in required_domains
        and tool_provider(name) not in required_providers
    ]
    pool.sort(key=lambda name: hashlib.sha256(f"{task_id}\0add\0{name}".encode()).hexdigest())
    if len(pool) < additional_count:
        raise ValueError(
            f"Task {task_id!r} needs {additional_count} additional unrelated tools, "
            f"but only {len(pool)} satisfy the constraints"
        )
    added = set(pool[:additional_count])
    result = sorted(enabled_set | added)
    if len(result) != len(enabled_set) + additional_count:
        raise AssertionError("Additive unrelated distractors did not preserve the requested count")
    for name in added:
        if taxonomy_domain(name, metadata) in required_domains:
            raise AssertionError(f"Added distractor {name!r} shares a required taxonomy domain")
        if tool_provider(name) in required_providers:
            raise AssertionError(f"Added distractor {name!r} shares a required provider")
    return result


def trajectory_evidence(trajectory: list[dict[str, Any]], selected: set[str]) -> list[dict[str, Any]]:
    call_names: dict[str, str] = {}
    evidence = []
    for message in trajectory:
        for call in message.get("tool_calls", []) or []:
            fn = call.get("function") or call
            call_names[str(call.get("id", ""))] = str(fn.get("name", ""))
        if message.get("role") == "tool":
            name = call_names.get(str(message.get("tool_call_id", "")), "")
            if name in selected:
                evidence.append({"tool_name": name, "output": message.get("content")})
    return evidence


def select_tools(
    prompt: str,
    names: list[str],
    metadata: dict[str, dict[str, Any]],
    taxonomy: bool,
    node_definitions: dict[str, str],
    tool_plan_mode: str,
) -> tuple[list[str], list[dict[str, Any]], list[dict[str, Any]]]:
    condition = "task-specific taxonomy subtree" if taxonomy else "task-specific flat tool list"
    supplied_tools = tool_block(names, metadata, taxonomy, node_definitions)
    plan_instruction = (
        "Return an ordered minimal tool plan."
        if tool_plan_mode == "minimal"
        else "Return a complete dependency-covering tool plan, including discovery or schema-inspection prerequisites."
    )
    request = f"""Select the tools needed to solve the task. {plan_instruction}
Condition: {condition}. Choose only exact names from the supplied tools.
The candidates below come only from this task's ENABLED_TOOLS.
Tools: {supplied_tools}
Task: {prompt}"""
    schema = {"type": "object", "properties": {"tool_calls": {"type": "array", "items": {"type": "string", "enum": names}}}, "required": ["tool_calls"], "additionalProperties": False}
    result, usage = api_json(
        EXPERIMENT_MODEL, request, "tool_plan", schema, EXPERIMENT_REASONING_EFFORT,
        prompt_cache_key=(
            "mcp-atlas:tool-selection:per-task-taxonomy-v1"
            if taxonomy else "mcp-atlas:tool-selection:per-task-flat-v1"
        ),
    )
    return result["tool_calls"], [usage], []


def progressive_taxonomy_index(
    names: list[str],
    metadata: dict[str, dict[str, Any]],
) -> tuple[dict[str, set[str]], dict[str, list[str]], list[str]]:
    """Index child paths and directly attached tools for progressive disclosure."""
    children: dict[str, set[str]] = {}
    direct_tools: dict[str, list[str]] = {}
    roots: set[str] = set()
    for name in names:
        parts = [part.strip() for part in metadata[name]["taxonomy_path"].split(" / ") if part.strip()]
        paths = [" / ".join(parts[: index + 1]) for index in range(len(parts))]
        roots.add(paths[0])
        for parent, child in zip(paths, paths[1:]):
            children.setdefault(parent, set()).add(child)
        direct_tools.setdefault(paths[-1], []).append(name)
    return children, direct_tools, sorted(roots)


def collapse_unary_frontier(
    frontier: list[str],
    children: dict[str, set[str]],
    direct_tools: dict[str, list[str]],
) -> tuple[list[str], list[list[str]]]:
    """Skip paths with one child and no tools because they require no decision."""
    collapsed = []
    skipped = []
    for start in frontier:
        path = start
        chain = [path]
        while not direct_tools.get(path) and len(children.get(path, set())) == 1:
            path = next(iter(children[path]))
            chain.append(path)
        collapsed.append(path)
        skipped.append(chain)
    return sorted(set(collapsed)), skipped


def progressive_select_tools(
    prompt: str,
    names: list[str],
    metadata: dict[str, dict[str, Any]],
    node_definitions: dict[str, str],
    max_rounds: int = 20,
) -> tuple[list[str], list[dict[str, Any]], list[dict[str, Any]]]:
    """Traverse only selected taxonomy branches and reveal tools at reached leaves."""
    children, direct_tools, frontier = progressive_taxonomy_index(names, metadata)
    profiles = node_routing_profiles(names, metadata)
    selected_tools: list[str] = []
    usages: list[dict[str, Any]] = []
    trace: list[dict[str, Any]] = []
    for round_index in range(max_rounds):
        frontier, collapsed_chains = collapse_unary_frontier(frontier, children, direct_tools)
        branch_paths = sorted({child for path in frontier for child in children.get(path, set())})
        tool_names = sorted({name for path in frontier for name in direct_tools.get(path, [])})
        if not branch_paths and not tool_names:
            break
        branch_options = [
            {
                "path": path,
                "node": path.rsplit(" / ", 1)[-1],
                "definition": node_definitions.get(path, ""),
                **profiles.get(path, {}),
            }
            for path in branch_paths
        ]
        tool_options = [tool_record(name, metadata) for name in tool_names]
        request = f"""Traverse a tool taxonomy to solve the task. Select every relevant branch needed for all task subgoals, including branches containing discovery, schema-inspection, retrieval, calculation, or other prerequisite tools. Select tools only when they are revealed. Do not choose a branch merely because it is broadly related.
Task: {prompt}
Already selected tools: {json.dumps(selected_tools, ensure_ascii=False)}
Current branch options: {json.dumps(branch_options, ensure_ascii=False)}
Tools revealed at the current frontier: {json.dumps(tool_options, ensure_ascii=False)}"""
        branch_items: dict[str, Any] = {"type": "string"}
        tool_items: dict[str, Any] = {"type": "string"}
        if branch_paths:
            branch_items["enum"] = branch_paths
        if tool_names:
            tool_items["enum"] = tool_names
        schema = {
            "type": "object",
            "properties": {
                "selected_branches": {
                    "type": "array", "items": branch_items,
                    **({} if branch_paths else {"maxItems": 0}),
                },
                "selected_tools": {
                    "type": "array", "items": tool_items,
                    **({} if tool_names else {"maxItems": 0}),
                },
            },
            "required": ["selected_branches", "selected_tools"],
            "additionalProperties": False,
        }
        result, usage = api_json(
            EXPERIMENT_MODEL, request, "taxonomy_traversal_step", schema,
            EXPERIMENT_REASONING_EFFORT,
            prompt_cache_key="mcp-atlas:progressive-taxonomy:v1",
        )
        chosen_branches = list(dict.fromkeys(result["selected_branches"]))
        chosen_tools = list(dict.fromkeys(result["selected_tools"]))
        for name in chosen_tools:
            if name not in selected_tools:
                selected_tools.append(name)
        trace.append({
            "round": round_index + 1,
            "frontier": frontier,
            "auto_collapsed_paths": collapsed_chains,
            "branch_options": branch_paths,
            "branch_option_metadata": branch_options,
            "tool_options": tool_names,
            "selected_branches": chosen_branches,
            "selected_tools": chosen_tools,
        })
        usages.append(usage)
        if not chosen_branches:
            break
        frontier = chosen_branches
    else:
        raise RuntimeError(f"Progressive taxonomy traversal exceeded {max_rounds} rounds")
    return selected_tools, usages, trace


def personalized_potential_select_tools(
    prompt: str,
    tree: list[dict[str, Any]],
    metadata: dict[str, dict[str, Any]],
    final_selection_profile: str = "tradeoff",
    max_rounds: int = 20,
) -> tuple[list[str], list[dict[str, Any]], list[dict[str, Any]]]:
    """Keep relevant and potential branches, then select all tools once at the end."""
    frontier = list(tree)
    leaf_tool_names: set[str] = set()
    usages: list[dict[str, Any]] = []
    trace: list[dict[str, Any]] = []
    for round_index in range(max_rounds):
        # Roots or other decision-free nodes need no model call.
        while len(frontier) == 1 and len(frontier[0].get("children", [])) == 1 and not frontier[0].get("tools"):
            frontier = list(frontier[0]["children"])
        for node in frontier:
            leaf_tool_names.update(node.get("tools", []))
        branch_nodes = {
            child["path"]: child
            for node in frontier
            for child in node.get("children", [])
        }
        if not branch_nodes:
            break
        branch_options = [
            {
                "path": path,
                "node": node["node"],
                "definition": node.get("definition", ""),
                "representative_capabilities": node.get("representative_capabilities", []),
                "source_path_chain": node.get("source_path_chain", [path]),
            }
            for path, node in sorted(branch_nodes.items())
        ]
        branch_paths = list(sorted(branch_nodes))
        request = f"""Traverse a personalized tool taxonomy for the task.
At this level, classify branches into two retained sets:
- selected_branches: clearly required for one or more task requirements.
- potential_branches: plausibly useful, ambiguous, or possibly containing prerequisites.
Retain uncertain branches as potential instead of rejecting them. Cover every independent task requirement. Do not select tools yet; tool selection happens once after traversal.
Choose only exact paths from the current options. Do not put the same path in both arrays.
Task: {prompt}
Current branch options: {json.dumps(branch_options, ensure_ascii=False)}"""
        branch_items = {"type": "string", "enum": branch_paths}
        schema = {
            "type": "object",
            "properties": {
                "selected_branches": {"type": "array", "items": branch_items},
                "potential_branches": {"type": "array", "items": branch_items},
            },
            "required": ["selected_branches", "potential_branches"],
            "additionalProperties": False,
        }
        result, usage = api_json(
            EXPERIMENT_MODEL, request, "personalized_taxonomy_step", schema,
            EXPERIMENT_REASONING_EFFORT,
            prompt_cache_key="mcp-atlas:personalized-potential-taxonomy:v1",
        )
        selected = list(dict.fromkeys(result["selected_branches"]))
        potential = [
            path for path in dict.fromkeys(result["potential_branches"])
            if path not in set(selected)
        ]
        retained = selected + potential
        rejected = [path for path in branch_paths if path not in set(retained)]
        trace.append({
            "round": round_index + 1,
            "frontier": [node["path"] for node in frontier],
            "branch_option_metadata": branch_options,
            "selected_branches": selected,
            "potential_branches": potential,
            "retained_branches": retained,
            "rejected_branches": rejected,
        })
        usages.append(usage)
        if not retained:
            break
        frontier = [branch_nodes[path] for path in retained]
    else:
        raise RuntimeError(f"Personalized taxonomy traversal exceeded {max_rounds} rounds")

    # Include tools directly attached to the final retained frontier, then make
    # exactly one complete-plan decision across all tools reached by traversal.
    for node in frontier:
        leaf_tool_names.update(node.get("tools", []))
    candidates = sorted(leaf_tool_names)
    if not candidates:
        return [], usages, trace
    supplied_tools = json.dumps(
        [tool_record(name, metadata) for name in candidates], ensure_ascii=False
    )
    if final_selection_profile == "recall-first":
        selection_instruction = """Completeness and recall are the primary objectives. Choose every tool that is required or plausibly necessary to cover every independent task requirement and dependency. Include discovery, schema inspection, retrieval, calculation, transformation, and prerequisite tools whenever their outputs may be needed by a later step. When uncertain whether a reached tool is necessary, retain it unless it is clearly unrelated or exactly redundant. Missing a required tool is worse than selecting an additional potentially useful tool."""
    else:
        selection_instruction = """Choose every tool needed for every task requirement in one response. Include discovery, schema inspection, retrieval, calculation, and other prerequisites. You should consider the trade-off between completeness and tool count."""
    request = f"""Select one complete tool plan from the tools reached through the personalized taxonomy.
{selection_instruction} Choose only exact supplied names.
Task: {prompt}
Reached tools: {supplied_tools}"""
    schema = {
        "type": "object",
        "properties": {
            "tool_calls": {"type": "array", "items": {"type": "string", "enum": candidates}},
        },
        "required": ["tool_calls"],
        "additionalProperties": False,
    }
    result, usage = api_json(
        EXPERIMENT_MODEL, request, "personalized_complete_tool_plan", schema,
        EXPERIMENT_REASONING_EFFORT,
        prompt_cache_key="mcp-atlas:personalized-final-tools:v1",
    )
    usages.append(usage)
    selected_tools = list(dict.fromkeys(result["tool_calls"]))
    trace.append({
        "round": len(trace) + 1,
        "stage": "final_tool_selection",
        "reached_tools": candidates,
        "selected_tools": selected_tools,
    })
    return selected_tools, usages, trace


def personalized_one_shot_select_tools(
    prompt: str,
    tree: list[dict[str, Any]],
    metadata: dict[str, dict[str, Any]],
) -> tuple[list[str], list[dict[str, Any]], list[dict[str, Any]]]:
    """Choose leaf paths from the complete tree once, then reveal reached tools.

    The routing prompt intentionally omits concrete tool names and tool metadata.
    Tools are disclosed only after the model has committed to relevant or
    potentially relevant leaf paths.
    """
    tools_by_leaf: dict[str, list[str]] = {}

    def routing_node(node: dict[str, Any]) -> dict[str, Any]:
        path = node["path"]
        if node.get("tools"):
            tools_by_leaf[path] = list(node["tools"])
        result = {
            "path": path,
            "node": node["node"],
            "definition": node.get("definition", ""),
            "representative_capabilities": node.get("representative_capabilities", []),
        }
        children = [routing_node(child) for child in node.get("children", [])]
        if children:
            result["children"] = children
        return result

    routing_tree = [routing_node(node) for node in tree]
    leaf_paths = sorted(tools_by_leaf)
    request = f"""Route a task through the complete personalized tool taxonomy shown below.
The taxonomy contains no concrete tool names. Select leaf paths only.

Return selected_leaf_paths for leaves clearly required by explicit task
requirements. Return potential_leaf_paths only for genuinely ambiguous leaves
that may contain a required prerequisite or capability. Every retained leaf
must support a concrete task requirement; do not retain a leaf merely because
it is broadly related. Do not place the same path in both arrays.

Task: {prompt}
Complete taxonomy: {json.dumps(routing_tree, ensure_ascii=False)}"""
    leaf_item = {"type": "string", "enum": leaf_paths}
    schema = {
        "type": "object",
        "properties": {
            "selected_leaf_paths": {"type": "array", "items": leaf_item},
            "potential_leaf_paths": {"type": "array", "items": leaf_item},
        },
        "required": ["selected_leaf_paths", "potential_leaf_paths"],
        "additionalProperties": False,
    }
    routed, routing_usage = api_json(
        EXPERIMENT_MODEL, request, "personalized_one_shot_routes", schema,
        EXPERIMENT_REASONING_EFFORT,
        prompt_cache_key="mcp-atlas:personalized-one-shot-routes:v1",
    )
    selected_paths = list(dict.fromkeys(routed["selected_leaf_paths"]))
    potential_paths = [
        path for path in dict.fromkeys(routed["potential_leaf_paths"])
        if path not in set(selected_paths)
    ]
    retained_paths = selected_paths + potential_paths
    candidates = sorted({
        name for path in retained_paths for name in tools_by_leaf.get(path, [])
    })
    trace = [{
        "round": 1,
        "stage": "one_shot_leaf_routing",
        "leaf_option_count": len(leaf_paths),
        "selected_leaf_paths": selected_paths,
        "potential_leaf_paths": potential_paths,
        "retained_leaf_paths": retained_paths,
        "tool_names_exposed": False,
    }]
    usages = [routing_usage]
    if not candidates:
        return [], usages, trace

    supplied_tools = json.dumps(
        [tool_record(name, metadata) for name in candidates], ensure_ascii=False
    )
    final_request = f"""Select one complete tool plan from tools revealed only after taxonomy routing.
Choose every tool needed for every explicit task requirement, including genuine
discovery, schema-inspection, retrieval, calculation, and dependency tools.
Balance completeness against tool count. Do not select tools for optional
enrichment, redundancy, or speculative usefulness. Choose exact supplied names.
Task: {prompt}
Reached tools: {supplied_tools}"""
    final_schema = {
        "type": "object",
        "properties": {
            "tool_calls": {
                "type": "array",
                "items": {"type": "string", "enum": candidates},
            },
        },
        "required": ["tool_calls"],
        "additionalProperties": False,
    }
    result, final_usage = api_json(
        EXPERIMENT_MODEL, final_request, "personalized_one_shot_tool_plan",
        final_schema, EXPERIMENT_REASONING_EFFORT,
        prompt_cache_key="mcp-atlas:personalized-one-shot-tools:v1",
    )
    usages.append(final_usage)
    chosen = list(dict.fromkeys(result["tool_calls"]))
    trace.append({
        "round": 2,
        "stage": "final_tool_selection",
        "reached_tools": candidates,
        "selected_tools": chosen,
    })
    return chosen, usages, trace


def answer_task(prompt: str, evidence: list[dict[str, Any]]) -> tuple[str, dict[str, Any]]:
    evidence_text = json.dumps(evidence, ensure_ascii=False)
    max_evidence_chars = 500_000
    if len(evidence_text) > max_evidence_chars:
        evidence_text = evidence_text[:max_evidence_chars] + "\n[RECORDED EVIDENCE TRUNCATED AT 500,000 CHARACTERS]"
    request = f"""Answer the task using only the recorded tool evidence below. If selected tools did not retrieve enough evidence, say what cannot be established. Be concise but include every requested fact.
Task: {prompt}
Recorded evidence: {evidence_text}"""
    schema = {"type": "object", "properties": {"answer": {"type": "string"}}, "required": ["answer"], "additionalProperties": False}
    result, usage = api_json(
        EXPERIMENT_MODEL, request, "final_answer", schema, EXPERIMENT_REASONING_EFFORT,
        prompt_cache_key="mcp-atlas:offline-evidence-answer-v1",
    )
    return result["answer"], usage


def judge_claim(claim: str, answer: str) -> tuple[dict[str, Any], dict[str, Any]]:
    prompt = f"""You are evaluating how well a model response addresses one expert-defined claim.
Labels: fulfilled = completely and accurately addressed; partially_fulfilled = some but not all key details; not_fulfilled = absent or incorrect. Numerically equivalent expressions match; allow 5% tolerance for ordinary numeric values and ±1 percentage point for percentages.
Claim: {claim}
Model response: {answer}"""
    schema = {"type": "object", "properties": {"coverage_outcome": {"type": "string", "enum": ["fulfilled", "partially_fulfilled", "not_fulfilled"]}, "justification": {"type": "string"}}, "required": ["coverage_outcome", "justification"], "additionalProperties": False}
    return api_json(
        "gpt-5.4", prompt, "claim_evaluation", schema, "medium",
        prompt_cache_key="mcp-atlas:claim-judge-v1",
    )


def add_usage(total: dict[str, int], usage: dict[str, Any]) -> None:
    for key in ("input_tokens", "output_tokens", "total_tokens"):
        total[key] = total.get(key, 0) + int(usage.get(key, 0) or 0)


MODEL_PRICING_PER_MILLION = {
    "gpt-5.6-luna": {
        "input": 0.20, "cached_input": 0.02,
        "cache_write": 0.25, "output": 1.20,
    },
    "gpt-5.6-terra": {
        "input": 2.00, "cached_input": 0.20,
        "cache_write": 2.50, "output": 12.00,
    },
    "gpt-5.5": {
        "input": 5.00, "cached_input": 0.50,
        "cache_write": 6.25, "output": 30.00,
    },
    "gpt-5.4": {
        "input": 2.50, "cached_input": 0.25,
        "cache_write": 3.125, "output": 15.00,
    },
    "gpt-5.1": {
        "input": 1.25, "cached_input": 0.125,
        "cache_write": 1.25, "output": 10.00,
    },
    "gpt-6-astra": {
        "input": 10.00, "cached_input": 1.00,
        "cache_write": 12.50, "output": 50.00,
    },
    "claude-fable-5-1": {
        "input": 10.00, "cached_input": 0.25,
        "cache_write": 12.50, "output": 50.00,
    },
}


def usage_cost_usd(model: str, usage: dict[str, Any]) -> float:
    """Estimate standard API cost from one response's reported token usage."""
    pricing = MODEL_PRICING_PER_MILLION[model]
    input_tokens = int(usage.get("input_tokens", 0) or 0)
    cached_tokens = int((usage.get("input_tokens_details") or {}).get("cached_tokens", 0) or 0)
    cache_write_tokens = int((usage.get("input_tokens_details") or {}).get("cache_write_tokens", 0) or 0)
    output_tokens = int(usage.get("output_tokens", 0) or 0)
    uncached_tokens = max(0, input_tokens - cached_tokens - cache_write_tokens)
    return (
        uncached_tokens * pricing["input"]
        + cached_tokens * pricing["cached_input"]
        + cache_write_tokens * pricing["cache_write"]
        + output_tokens * pricing["output"]
    ) / 1_000_000


def add_model_usage(total: dict[str, dict[str, Any]], model: str, usage: dict[str, Any]) -> None:
    bucket = total.setdefault(model, {
        "input_tokens": 0, "cached_input_tokens": 0, "cache_write_tokens": 0,
        "output_tokens": 0,
        "total_tokens": 0, "estimated_cost_usd": 0.0,
    })
    bucket["input_tokens"] += int(usage.get("input_tokens", 0) or 0)
    bucket["cached_input_tokens"] += int((usage.get("input_tokens_details") or {}).get("cached_tokens", 0) or 0)
    bucket["cache_write_tokens"] += int((usage.get("input_tokens_details") or {}).get("cache_write_tokens", 0) or 0)
    bucket["output_tokens"] += int(usage.get("output_tokens", 0) or 0)
    bucket["total_tokens"] += int(usage.get("total_tokens", 0) or 0)
    bucket["estimated_cost_usd"] += usage_cost_usd(model, usage)


def main() -> None:
    global EXPERIMENT_MODEL, EXPERIMENT_REASONING_EFFORT
    parser = argparse.ArgumentParser()
    parser.add_argument("--dataset", type=Path, default=COLLECTED / "MCP-Atlas.parquet")
    parser.add_argument("--mapping", type=Path, default=PROCESSED / "taxonomy_mapping_corrected.csv")
    parser.add_argument(
        "--output", type=Path,
        default=HERE / "runs" / "gpt55_per_task_subtree_replay.jsonl",
    )
    parser.add_argument("--limit", type=int)
    parser.add_argument("--offset", type=int, default=0)
    parser.add_argument("--shard-index", type=int, default=0)
    parser.add_argument("--num-shards", type=int, default=1)
    parser.add_argument("--condition", choices=["baseline", "taxonomy", "both"], default="both")
    parser.add_argument(
        "--model",
        choices=[
            "gpt-5.6-luna", "gpt-5.6-terra", "gpt-5.5", "gpt-5.4", "gpt-5.1",
            "gpt-6-astra",
            "claude-fable-5-1",
        ],
        default=EXPERIMENT_MODEL,
    )
    parser.add_argument(
        "--reasoning-effort",
        choices=["none", "low", "medium", "high", "xhigh", "max"],
        default=EXPERIMENT_REASONING_EFFORT,
    )
    parser.add_argument(
        "--candidate-mode",
        choices=["enabled", "unrelated-distractors", "add-unrelated-distractors"],
        default="enabled",
    )
    parser.add_argument("--additional-distractors", type=int, default=15)
    parser.add_argument(
        "--taxonomy-selection-mode",
        choices=[
            "full-tree", "progressive", "personalized-potential",
            "personalized-one-shot",
        ],
        default="progressive",
    )
    parser.add_argument(
        "--personalized-subtrees", type=Path,
        help="Task-specific refined JSONL trees used by personalized-potential mode",
    )
    parser.add_argument("--tool-plan-mode", choices=["minimal", "complete"], default="complete")
    parser.add_argument(
        "--final-selection-profile",
        choices=["tradeoff", "recall-first"],
        default="tradeoff",
    )
    parser.add_argument("--container", default="multiagent-postgres-1")
    parser.add_argument("--taxonomy-version", default=DEFAULT_VERSION)
    parser.add_argument(
        "--node-definitions", type=Path,
        default=PROCESSED / "routing_node_definitions_corrected.json",
        help="JSON path-to-definition overrides; use 'none' to retain database definitions",
    )
    args = parser.parse_args()
    EXPERIMENT_MODEL = args.model
    EXPERIMENT_REASONING_EFFORT = args.reasoning_effort
    load_env(ROOT / "multiagent" / ".env")
    if not os.environ.get("OPENAI_API_KEY"):
        raise SystemExit("OPENAI_API_KEY is not configured")
    if EXPERIMENT_MODEL.startswith("claude-") and not os.environ.get("ANTHROPIC_API_KEY"):
        raise SystemExit("ANTHROPIC_API_KEY is not configured")
    frame = pd.read_parquet(args.dataset)
    if args.num_shards < 1 or not 0 <= args.shard_index < args.num_shards:
        raise SystemExit("require num_shards >= 1 and 0 <= shard_index < num_shards")
    if args.offset < 0:
        raise SystemExit("require offset >= 0")
    frame = frame.iloc[args.offset:]
    if args.limit:
        frame = frame.head(args.limit)
    # Limit the benchmark globally, then distribute that fixed subset across
    # shards. Thus --limit 100 always means 100 total tasks, not 100 per shard.
    frame = frame.iloc[args.shard_index::args.num_shards]
    metadata = resolve_metadata(args.mapping, db_metadata(args.container, args.mapping))
    node_definitions = db_node_definitions(args.container, args.taxonomy_version)
    definition_overrides = load_node_definition_overrides(args.node_definitions)
    node_definitions.update(definition_overrides)
    personalized_subtrees = load_personalized_subtrees(args.personalized_subtrees)
    completed = set()
    if args.output.exists():
        for line in args.output.read_text(encoding="utf-8").splitlines():
            if line.strip():
                row = json.loads(line); completed.add((row["task_id"], row["condition"]))
    args.output.parent.mkdir(parents=True, exist_ok=True)
    conditions = [args.condition] if args.condition != "both" else ["baseline", "taxonomy"]
    with args.output.open("a", encoding="utf-8") as handle:
        for datum in frame.itertuples(index=False):
            trajectory = parse(datum.TRAJECTORY)
            claims = parse(datum.GTFA_CLAIMS)
            task_names = task_enabled_tool_names(datum.ENABLED_TOOLS)
            missing_task_metadata = sorted(set(task_names) - metadata.keys())
            if missing_task_metadata:
                raise ValueError(
                    f"Missing metadata for task {datum.TASK!r} ENABLED_TOOLS: "
                    f"{missing_task_metadata}"
                )
            required = []
            for msg in trajectory:
                for call in msg.get("tool_calls", []) or []:
                    name = (call.get("function") or call).get("name")
                    if name and name not in required: required.append(name)
            original_task_names = task_names
            if args.candidate_mode == "unrelated-distractors":
                task_names = replace_with_unrelated_distractors(
                    str(datum.TASK), task_names, required, metadata
                )
            elif args.candidate_mode == "add-unrelated-distractors":
                task_names = add_unrelated_distractors(
                    str(datum.TASK), task_names, required, metadata,
                    args.additional_distractors,
                )
            for condition in conditions:
                if (datum.TASK, condition) in completed: continue
                usage: dict[str, int] = {}
                usage_by_model: dict[str, dict[str, Any]] = {}
                started = time.time()
                discovery_started = time.time()
                if condition == "taxonomy" and args.taxonomy_selection_mode in {
                    "personalized-potential", "personalized-one-shot"
                }:
                    subtree_record = personalized_subtrees.get(str(datum.TASK))
                    if subtree_record is None:
                        raise ValueError(
                            f"No personalized subtree for task {datum.TASK!r}; "
                            f"loaded {len(personalized_subtrees)} task trees"
                        )
                    if args.taxonomy_selection_mode == "personalized-one-shot":
                        selected, selection_usages, traversal_trace = personalized_one_shot_select_tools(
                            datum.PROMPT, subtree_record["tree"], metadata
                        )
                    else:
                        selected, selection_usages, traversal_trace = personalized_potential_select_tools(
                            datum.PROMPT, subtree_record["tree"], metadata,
                            args.final_selection_profile,
                        )
                elif condition == "taxonomy" and args.taxonomy_selection_mode == "progressive":
                    selected, selection_usages, traversal_trace = progressive_select_tools(
                        datum.PROMPT, task_names, metadata, node_definitions
                    )
                else:
                    selected, selection_usages, traversal_trace = select_tools(
                        datum.PROMPT, task_names, metadata, condition == "taxonomy",
                        node_definitions, args.tool_plan_mode,
                    )
                tool_discovery_seconds = time.time() - discovery_started
                for selection_usage in selection_usages:
                    add_usage(usage, selection_usage)
                    add_model_usage(usage_by_model, EXPERIMENT_MODEL, selection_usage)
                evidence_started = time.time()
                evidence = trajectory_evidence(trajectory, set(selected))
                evidence_replay_seconds = time.time() - evidence_started
                answer_started = time.time()
                answer, u = answer_task(datum.PROMPT, evidence)
                answer_generation_seconds = time.time() - answer_started
                add_usage(usage, u); add_model_usage(usage_by_model, EXPERIMENT_MODEL, u)
                scores = []
                judging_started = time.time()
                for claim in claims:
                    judged, u = judge_claim(claim, answer)
                    add_usage(usage, u); add_model_usage(usage_by_model, "gpt-5.4", u)
                    score = {"fulfilled": 1.0, "partially_fulfilled": 0.5, "not_fulfilled": 0.0}[judged["coverage_outcome"]]
                    scores.append({"claim": claim, "score": score, **judged})
                claim_judging_seconds = time.time() - judging_started
                coverage = sum(x["score"] for x in scores) / len(scores) if scores else 1.0
                required_set, selected_set = set(required), set(selected)
                record = {
                    "task_id": datum.TASK, "condition": condition, "model": EXPERIMENT_MODEL,
                    "reasoning_effort": EXPERIMENT_REASONING_EFFORT,
                    "judge": "gpt-5.4", "execution_mode": "offline_reference_evidence_replay",
                    "candidate_mode": args.candidate_mode,
                    "additional_distractor_count": (
                        args.additional_distractors
                        if args.candidate_mode == "add-unrelated-distractors" else 0
                    ),
                    "tool_plan_mode": args.tool_plan_mode,
                    "final_selection_profile": args.final_selection_profile,
                    "taxonomy_selection_mode": (
                        args.taxonomy_selection_mode if condition == "taxonomy" else "flat-list"
                    ),
                    "taxonomy_traversal_rounds": len(traversal_trace),
                    "node_capability_example_limit": REPRESENTATIVE_TOOLS_PER_NODE,
                    "node_routing_profile": (
                        "personalized-original-taxonomy-no-tool-names-v1"
                        if condition == "taxonomy" and args.taxonomy_selection_mode in {
                            "personalized-potential", "personalized-one-shot"
                        }
                        else "capability-examples-no-tool-names-v2"
                    ),
                    "taxonomy_traversal_trace": traversal_trace,
                    "original_candidate_tool_count": len(original_task_names),
                    "tool_organization": (
                        "per_task_enabled_tools_taxonomy_subtree"
                        if condition == "taxonomy" else "per_task_enabled_tools_flat_list"
                    ),
                    "node_definition_profile": (
                        (
                            str(args.node_definitions)
                            if definition_overrides else "database_default"
                        ) if condition == "taxonomy" else None
                    ),
                    "candidate_tool_count": len(task_names),
                    "tool_calls": selected, "required_tools": required, "answer": answer, "claim_scores": scores,
                    "claim_coverage": coverage, "pass_at_0.75": coverage >= 0.75,
                    "discovery_precision": len(selected_set & required_set) / len(selected_set) if selected_set else 0.0,
                    "discovery_recall": len(selected_set & required_set) / len(required_set) if required_set else 1.0,
                    "usage": usage,
                    "usage_by_model": usage_by_model,
                    "estimated_cost_usd": round(sum(x["estimated_cost_usd"] for x in usage_by_model.values()), 8),
                    "pricing_per_million_tokens_usd": MODEL_PRICING_PER_MILLION,
                    "tool_discovery_seconds": round(tool_discovery_seconds, 3),
                    "evidence_replay_seconds": round(evidence_replay_seconds, 6),
                    "answer_generation_seconds": round(answer_generation_seconds, 3),
                    "claim_judging_seconds": round(claim_judging_seconds, 3),
                    "elapsed_seconds": round(time.time() - started, 3),
                }
                handle.write(json.dumps(record, ensure_ascii=False) + "\n"); handle.flush()
                print(json.dumps({k: record[k] for k in ("task_id", "condition", "claim_coverage", "pass_at_0.75", "discovery_precision", "discovery_recall", "tool_discovery_seconds", "elapsed_seconds")}, ensure_ascii=False), flush=True)


if __name__ == "__main__":
    main()
