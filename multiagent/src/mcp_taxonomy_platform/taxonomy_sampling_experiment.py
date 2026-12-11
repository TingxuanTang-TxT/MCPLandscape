from __future__ import annotations

import argparse
from collections import Counter, defaultdict
from concurrent.futures import ThreadPoolExecutor, as_completed
from contextlib import contextmanager
from copy import deepcopy
from dataclasses import asdict, dataclass, field
from datetime import datetime, timezone
import hashlib
import json
import math
import os
from pathlib import Path
import sqlite3
import statistics
import sys
from typing import Any, Iterable

import numpy as np

from .agent_registry import TaxonomyAgents
from .agent_shared import (
    semantic_tool,
    validate_atomic_category_names,
    validate_design,
    validate_dimension_progression,
    validate_unmapped_domain_design,
)
from .embedding_semantics import category_embedding_text, tool_embedding_text
from .fixed_r1_refinement_policy import validate_fixed_r1_refinement
from .fixed_taxonomy_loader import load_fixed_taxonomy
from .model_api_client import LLM, Usage
from .postgres_database import connect
from .sampling_experiment_judge_agent import SamplingExperimentJudgeAgent
from .usage_pricing import estimate_usage_cost


RANK_TO_PARENT_DEPTH = {f"R{rank}": rank for rank in range(1, 20)}
EXPERIMENT_SCHEMA_VERSION = 8
PRODUCTION_STATE_TABLES = (
    "taxonomy_versions", "taxonomy_nodes", "node_memberships", "assignments",
    "jobs", "audit_events", "taxonomy_drift_buffer", "category_vectors", "api_usage",
)


@dataclass(frozen=True)
class PilotSettings:
    fixed_taxonomy_path: str = "../taxonomy/mcp_server_two_layer_taxonomy.md"
    classification_batch_size: int = 100
    embedding_batch_size: int = 256
    max_refinements: int = 3
    low_confidence_threshold: float = 0.55
    diagnostic_rate_threshold: float = 0.10
    router_enabled: bool = True
    router_min_similarity: float = 0.55
    router_min_margin: float = 0.08
    model: str = "gpt-5.6-luna"
    embedding_model: str = "text-embedding-3-small"
    input_price_per_million: float = 0.20
    cached_input_price_per_million: float = 0.02
    output_price_per_million: float = 1.20
    embedding_input_price_per_million: float = 0.02
    api_base_url: str = "https://api.openai.com/v1"

    @classmethod
    def load(cls, path: str | Path | None) -> "PilotSettings":
        data = json.loads(Path(path).read_text(encoding="utf-8")) if path else {}
        unknown = set(data) - set(cls.__dataclass_fields__)
        if unknown:
            raise ValueError(f"Unknown pilot runtime settings: {sorted(unknown)}")
        value = cls(**data)
        if value.classification_batch_size < 1 or value.embedding_batch_size < 1 or value.max_refinements < 0:
            raise ValueError("batch sizes must be positive and max_refinements non-negative")
        if not 0 <= value.low_confidence_threshold <= 1:
            raise ValueError("low_confidence_threshold must be between 0 and 1")
        if not 0 <= value.diagnostic_rate_threshold <= 1:
            raise ValueError("diagnostic_rate_threshold must be between 0 and 1")
        if not 0 <= value.router_min_similarity <= 1 or not 0 <= value.router_min_margin <= 1:
            raise ValueError("router thresholds must be between 0 and 1")
        prices = (
            value.input_price_per_million,
            value.cached_input_price_per_million,
            value.output_price_per_million,
            value.embedding_input_price_per_million,
        )
        if any(price < 0 for price in prices):
            raise ValueError("API prices must be non-negative")
        return value

    def as_dict(self) -> dict:
        return asdict(self)


@dataclass(frozen=True)
class ExperimentConfig:
    experiment_name: str = "sampling-size-study"
    sample_size: int = 10_000
    designer_pool_fraction: float = 0.20
    diagnostic_pool_fraction: float = 0.20
    heldout_pool_fraction: float = 0.60
    designer_fractions: tuple[float, ...] = (0.01, 0.025, 0.05, 0.10)
    diagnostic_fractions: tuple[float, ...] = (0.01, 0.025, 0.05, 0.10)
    ranks: tuple[str, ...] = ("R1", "R2", "R3", "R4")
    max_parent_nodes_per_rank: int | None = None
    min_tools_per_parent: int = 60
    min_sample_per_pool_per_parent: int = 10
    stage_two_candidates: int = 4
    repeat_seeds: int = 3
    judge_repeats: int = 3
    judge_max_candidates: int = 4
    seed: int = 20_260_910

    @classmethod
    def load(cls, path: str | Path) -> "ExperimentConfig":
        data = json.loads(Path(path).read_text(encoding="utf-8"))
        unknown = set(data) - set(cls.__dataclass_fields__)
        if unknown:
            raise ValueError(f"Unknown experiment settings: {sorted(unknown)}")
        for key in ("designer_fractions", "diagnostic_fractions", "ranks"):
            if key in data:
                data[key] = tuple(data[key])
        value = cls(**data)
        value.validate()
        return value

    def validate(self) -> None:
        pools = self.designer_pool_fraction + self.diagnostic_pool_fraction + self.heldout_pool_fraction
        if not math.isclose(pools, 1.0, abs_tol=1e-9):
            raise ValueError("designer, diagnostic, and held-out pool fractions must sum to 1")
        if self.sample_size < 100:
            raise ValueError("sample_size must be at least 100")
        if any(f <= 0 or f > self.designer_pool_fraction for f in self.designer_fractions):
            raise ValueError("designer fractions must be positive and fit in the designer pool")
        if any(f <= 0 or f > self.diagnostic_pool_fraction for f in self.diagnostic_fractions):
            raise ValueError("diagnostic fractions must be positive and fit in the diagnostic pool")
        if not self.ranks or any(rank not in RANK_TO_PARENT_DEPTH for rank in self.ranks):
            raise ValueError("ranks must contain values such as R1, R2, or R3")
        expected = tuple(f"R{rank}" for rank in range(1, len(self.ranks) + 1))
        if self.ranks != expected:
            raise ValueError(f"ranks must be contiguous and start at R1: expected {expected}")
        if self.repeat_seeds < 1 or self.stage_two_candidates < 1 or self.judge_repeats < 1:
            raise ValueError("repeat and shortlist counts must be positive")
        if self.min_sample_per_pool_per_parent < 1:
            raise ValueError("min_sample_per_pool_per_parent must be positive")
        if self.max_parent_nodes_per_rank is not None and self.max_parent_nodes_per_rank < 1:
            raise ValueError("max_parent_nodes_per_rank must be null or a positive integer")


@dataclass
class ExperimentState:
    schema_version: int
    experiment_name: str
    database_tool_count: int
    config_hash: str
    created_at: str
    selected_tools: list[dict]
    selected_nodes: dict[str, list[dict]]
    backbone_status: dict[str, str] = field(default_factory=dict)
    backbone_summary: dict[str, dict] = field(default_factory=dict)
    backbone_usage: dict = field(default_factory=dict)
    backbone_checkpoint: dict = field(default_factory=dict)
    design_cache: dict[str, dict] = field(default_factory=dict)
    trials: dict[str, dict] = field(default_factory=dict)
    judges: dict[str, dict] = field(default_factory=dict)
    recommendations: dict[str, dict] = field(default_factory=dict)

    @classmethod
    def from_dict(cls, value: dict) -> "ExperimentState":
        return cls(**value)


@dataclass(frozen=True)
class ExperimentConcurrency:
    """Isolated logical worker counts mirroring the production data plane."""
    classifier_workers: int = 50
    embedding_workers: int = 16
    control_workers: int = 0  # 0 = one logical control task per ready parent

    def validate(self) -> None:
        if self.classifier_workers < 1 or self.embedding_workers < 1:
            raise ValueError("classifier_workers and embedding_workers must be positive")
        if self.control_workers < 0:
            raise ValueError("control_workers must be zero (dynamic) or positive")


class ExperimentWorkerPools:
    """Bounded shared data-plane pools plus dynamic independent parent controls."""

    def __init__(self, concurrency: ExperimentConcurrency):
        concurrency.validate()
        self.concurrency = concurrency
        self.classifier = ThreadPoolExecutor(
            max_workers=concurrency.classifier_workers,
            thread_name_prefix="sampling-classifier",
        )
        self.embedding = ThreadPoolExecutor(
            max_workers=concurrency.embedding_workers,
            thread_name_prefix="sampling-embedding",
        )

    @staticmethod
    def _completed(executor: ThreadPoolExecutor, function, items: list, progress=None) -> list:
        futures = {executor.submit(function, item): index for index, item in enumerate(items)}
        ordered = [None] * len(items)
        completed = 0
        for future in as_completed(futures):
            ordered[futures[future]] = future.result()
            completed += 1
            if progress:
                progress(completed, len(items))
        return ordered

    def classify(self, function, batches: list[list[dict]]) -> list:
        return self._completed(self.classifier, function, batches)

    def embed_many(self, function, batches: list[list[dict]], progress=None) -> list:
        return self._completed(self.embedding, function, batches, progress)

    def embed_one(self, function, item):
        return self.embedding.submit(function, item).result()

    def control(self, function, parents: list[dict], progress=None) -> list:
        if not parents:
            return []
        maximum = self.concurrency.control_workers or len(parents)
        with ThreadPoolExecutor(
            max_workers=max(1, min(maximum, len(parents))),
            thread_name_prefix="sampling-control",
        ) as executor:
            return self._completed(executor, function, parents, progress)

    def close(self) -> None:
        self.classifier.shutdown(wait=True, cancel_futures=False)
        self.embedding.shutdown(wait=True, cancel_futures=False)


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


def _hash_number(*parts: object) -> int:
    value = "|".join(str(part) for part in parts).encode("utf-8")
    return int(hashlib.sha256(value).hexdigest(), 16)


def _config_hash(experiment: ExperimentConfig, settings: PilotSettings) -> str:
    payload = {
        "experiment_schema_version": EXPERIMENT_SCHEMA_VERSION,
        "experiment": asdict(experiment),
        "platform": settings.as_dict(),
    }
    return hashlib.sha256(json.dumps(payload, sort_keys=True).encode()).hexdigest()


def _atomic_json(path: Path, value: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_suffix(path.suffix + ".tmp")
    temporary.write_text(json.dumps(value, ensure_ascii=False, indent=2, default=str), encoding="utf-8")
    temporary.replace(path)


class _ToolsOnlyConnection:
    """Guard the pilot against accidental access to production taxonomy state."""

    def __init__(self, connection):
        self._connection = connection

    def execute(self, query: str, params=None):
        normalized = " ".join(str(query).casefold().split())
        forbidden = [table for table in PRODUCTION_STATE_TABLES if table in normalized]
        if forbidden:
            raise RuntimeError(f"Pilot experiment cannot access production tables: {forbidden}")
        if not normalized.startswith(("select ", "with ")):
            raise RuntimeError("Pilot experiment database access is SELECT-only")
        return self._connection.execute(query, params)


@contextmanager
def _tools_snapshot():
    with connect() as connection:
        connection.rollback()
        connection.execute("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ READ ONLY")
        yield _ToolsOnlyConnection(connection)


class ExperimentEmbeddingRouter:
    """Production-equivalent vector-first classifier with pilot-local vector state.

    Tool vectors are kept in a compact SQLite file under the experiment output,
    never written to the production PostgreSQL database. Diagnostic/refinement
    pilots intentionally do not use this router because production pilots are
    also classified directly by the LLM.
    """

    def __init__(self, output: Path, llm: LLM, settings: PilotSettings,
                 workers: ExperimentWorkerPools | None = None):
        self.llm = llm
        self.settings = settings
        self.workers = workers
        output.mkdir(parents=True, exist_ok=True)
        self.connection = sqlite3.connect(output / "embedding_cache.sqlite3")
        self.connection.execute(
            "CREATE TABLE IF NOT EXISTS metadata(key TEXT PRIMARY KEY,value TEXT NOT NULL)"
        )
        self.connection.execute(
            "CREATE TABLE IF NOT EXISTS tool_embeddings(tool_id TEXT PRIMARY KEY,embedding BLOB NOT NULL)"
        )
        current = self.connection.execute(
            "SELECT value FROM metadata WHERE key='embedding_model'"
        ).fetchone()
        if current and current[0] != settings.embedding_model:
            self.connection.execute("DELETE FROM tool_embeddings")
        self.connection.execute(
            "INSERT OR REPLACE INTO metadata(key,value) VALUES('embedding_model',?)",
            (settings.embedding_model,),
        )
        self.connection.commit()
        self.tool_vectors: dict[str, np.ndarray] = {}
        self.category_vectors: dict[str, np.ndarray] = {}

    @staticmethod
    def _encode(vector: list[float]) -> bytes:
        return np.asarray(vector, dtype=np.float32).tobytes()

    @staticmethod
    def _decode(value: bytes) -> np.ndarray:
        return np.frombuffer(value, dtype=np.float32)

    def prepare_tools(self, tools: list[dict], progress) -> None:
        wanted = {str(tool["id"]): tool for tool in tools}
        existing = {
            str(row[0]) for row in self.connection.execute("SELECT tool_id FROM tool_embeddings")
            if str(row[0]) in wanted
        }
        missing = [wanted[tool_id] for tool_id in sorted(set(wanted) - existing)]
        completed = len(existing)
        batches = [
            missing[start:start + self.settings.embedding_batch_size]
            for start in range(0, len(missing), self.settings.embedding_batch_size)
        ]

        def embed_batch(batch):
            return batch, self.llm.embed(
                [tool_embedding_text(tool) for tool in batch], "tool_embedding"
            )

        embedded_batches = (
            self.workers.embed_many(embed_batch, batches)
            if self.workers else [embed_batch(batch) for batch in batches]
        )
        for batch, vectors in embedded_batches:
            if len(vectors) != len(batch):
                raise RuntimeError("tool embedding response count mismatch")
            self.connection.executemany(
                "INSERT OR REPLACE INTO tool_embeddings(tool_id,embedding) VALUES(?,?)",
                [(str(tool["id"]), self._encode(vector)) for tool, vector in zip(batch, vectors)],
            )
            self.connection.commit()
            completed += len(batch)
            progress(completed, len(tools))
        rows = self.connection.execute(
            "SELECT tool_id,embedding FROM tool_embeddings"
        ).fetchall()
        self.tool_vectors = {
            str(tool_id): self._decode(vector) for tool_id, vector in rows
            if str(tool_id) in wanted
        }
        if len(self.tool_vectors) != len(tools):
            raise RuntimeError(
                f"embedding cache contains {len(self.tool_vectors):,}/{len(tools):,} selected tools"
            )
        if not missing:
            progress(len(tools), len(tools))

    def classify(self, agents: TaxonomyAgents, design: dict,
                 tools: list[dict], batch_size: int, routing_context: str) -> list[dict]:
        if not self.settings.router_enabled or len(design.get("categories") or []) < 2:
            return _classify_llm_batches(
                agents, design, tools, batch_size, self.workers
            )
        # Sorting by key reproduces PostgreSQL's deterministic tie-break in the
        # production router (similarity DESC, category_key ASC).
        categories = sorted(design["categories"], key=lambda item: str(item["key"]))
        category_texts = [category_embedding_text(category) for category in categories]
        digest = hashlib.sha256(
            json.dumps(category_texts, ensure_ascii=False).encode("utf-8")
        ).hexdigest()
        cache_key = f"{routing_context}:{digest}"
        category_vectors = self.category_vectors.get(cache_key)
        if category_vectors is None:
            embed_categories = lambda texts: self.llm.embed(texts, "category_embedding")
            vectors = (
                self.workers.embed_one(embed_categories, category_texts)
                if self.workers else embed_categories(category_texts)
            )
            category_vectors = np.asarray(vectors, dtype=np.float32)
            if len(category_vectors) != len(categories):
                raise RuntimeError("category embedding response count mismatch")
            category_norms = np.linalg.norm(category_vectors, axis=1, keepdims=True)
            category_vectors = category_vectors / np.maximum(category_norms, 1e-12)
            self.category_vectors[cache_key] = category_vectors

        available_tools = [tool for tool in tools if str(tool["id"]) in self.tool_vectors]
        routed: list[dict] = []
        routed_ids: set[str] = set()
        if available_tools:
            tool_matrix = np.stack([
                self.tool_vectors[str(tool["id"])] for tool in available_tools
            ])
            tool_matrix = tool_matrix / np.maximum(
                np.linalg.norm(tool_matrix, axis=1, keepdims=True), 1e-12
            )
            scores = tool_matrix @ category_vectors.T
            for tool, row in zip(available_tools, scores):
                best_index = int(np.argmax(row))
                best = float(row[best_index])
                second_row = row.copy()
                second_row[best_index] = -np.inf
                second = float(np.max(second_row))
                if (
                    best >= self.settings.router_min_similarity
                    and best - second >= self.settings.router_min_margin
                ):
                    tool_id = str(tool["id"])
                    routed_ids.add(tool_id)
                    routed.append({
                        "tool_id": tool_id,
                        "category_key": str(categories[best_index]["key"]),
                        "confidence": min(1.0, max(0.0, best)),
                        "source": "vector",
                    })
        pending = [tool for tool in tools if str(tool["id"]) not in routed_ids]
        llm_assignments = _classify_llm_batches(
            agents, design, pending, batch_size, self.workers
        )
        by_id = {
            str(item["tool_id"]): item for item in routed + llm_assignments
        }
        return [by_id[str(tool["id"])] for tool in tools]

    def close(self) -> None:
        self.connection.close()


def _select_tools(conn, sample_size: int, seed: int,
                  designer_pool_fraction: float, diagnostic_pool_fraction: float) -> list[dict]:
    # Round-robin over (input file/language, server) strata maximizes corpus and
    # server coverage without depending on membership in an older taxonomy.
    rows = conn.execute("""
      WITH candidates AS (
        SELECT t.id,t.function_signature,t.description,t.server_name,
          t.source_file,
          row_number() OVER (
            PARTITION BY t.source_file,coalesce(t.server_name,'')
            ORDER BY md5(t.id || %s)
          ) AS stratum_round
        FROM tools t
      )
      SELECT id,function_signature,description,server_name,source_file
      FROM candidates
      ORDER BY stratum_round,
        md5(source_file || '|' || coalesce(server_name,'') || '|' || %s),
        md5(id || %s)
      LIMIT %s
    """, (str(seed), str(seed), str(seed), sample_size)).fetchall()
    if len(rows) < sample_size:
        raise ValueError(f"Requested {sample_size:,} tools but database contains only {len(rows):,}")
    tools = [dict(row) for row in rows]
    assign_pools(tools, seed, designer_pool_fraction, diagnostic_pool_fraction)
    return tools


def assign_pools(tools: list[dict], seed: int, designer_fraction: float = 0.20,
                 diagnostic_fraction: float = 0.20) -> None:
    """Assign deterministic disjoint pools while preserving input-source strata."""
    grouped: dict[str, list[dict]] = defaultdict(list)
    for tool in tools:
        grouped[str(tool.get("source_file") or "unknown_source")].append(tool)
    def apportion(fraction: float, capacities: dict[str, int], target: int) -> dict[str, int]:
        raw = {key: capacities[key] * fraction for key in capacities}
        allocated = {key: math.floor(value) for key, value in raw.items()}
        remaining = target - sum(allocated.values())
        order = sorted(
            capacities,
            key=lambda key: (-(raw[key] - allocated[key]), _hash_number(seed, key, "apportion")),
        )
        for key in order:
            if remaining <= 0:
                break
            if allocated[key] < capacities[key]:
                allocated[key] += 1
                remaining -= 1
        return allocated

    capacities = {key: len(group) for key, group in grouped.items()}
    designer_target = round(len(tools) * designer_fraction)
    diagnostic_target = round(len(tools) * diagnostic_fraction)
    designer_counts = apportion(designer_fraction, capacities, designer_target)
    remaining_capacities = {key: capacities[key] - designer_counts[key] for key in capacities}
    diagnostic_counts = apportion(
        diagnostic_fraction / max(1e-12, 1 - designer_fraction),
        remaining_capacities,
        diagnostic_target,
    )
    for stratum, group in grouped.items():
        group.sort(key=lambda tool: _hash_number(seed, stratum, tool["id"], "pool"))
        designer_end = designer_counts[stratum]
        diagnostic_end = designer_end + diagnostic_counts[stratum]
        for index, tool in enumerate(group):
            if index < designer_end:
                tool["pool"] = "designer"
            elif index < diagnostic_end:
                tool["pool"] = "diagnostic"
            else:
                tool["pool"] = "heldout"


def select_representative_nodes(nodes: list[dict], maximum: int | None) -> list[dict]:
    """Return every eligible node unless an optional experimental cap is configured."""
    ordered = sorted(nodes, key=lambda node: (len(node["tool_ids"]), node["id"]), reverse=True)
    if maximum is None:
        return ordered
    if len(ordered) <= maximum:
        return ordered
    indexes = {round(index * (len(ordered) - 1) / max(1, maximum - 1)) for index in range(maximum)}
    selected = [ordered[index] for index in sorted(indexes)]
    return sorted(selected, key=lambda node: (len(node["tool_ids"]), node["id"]), reverse=True)


def _routed_candidate_nodes(nodes_by_id: dict[str, dict], memberships: dict[str, list[str]],
                            tools: dict[str, dict], config: ExperimentConfig) -> list[dict]:
    eligible = []
    for node_id, tool_ids in memberships.items():
        source = nodes_by_id.get(node_id)
        if not source:
            continue
        counts = Counter(tools[tool_id]["pool"] for tool_id in tool_ids)
        if len(tool_ids) < config.min_tools_per_parent:
            continue
        if min(counts.get(pool, 0) for pool in ("designer", "diagnostic", "heldout")) < config.min_sample_per_pool_per_parent:
            continue
        eligible.append({
            "id": node_id,
            "category_key": source["category_key"],
            "name": source["name"],
            "definition": source["definition"],
            "depth": int(source["depth"]),
            "tool_ids": list(tool_ids),
            "pool_counts": dict(counts),
            "ancestor_dimensions": list(source.get("ancestor_dimensions") or []),
        })
    return select_representative_nodes(eligible, config.max_parent_nodes_per_rank)


def _add_usage(total: dict, current: dict) -> dict:
    result = dict(total or {})
    for key in ("prompt_tokens", "cached_prompt_tokens", "completion_tokens", "calls"):
        result[key] = int(result.get(key, 0)) + int(current.get(key, 0))
    result["estimated_cost_usd"] = float(result.get("estimated_cost_usd", 0)) + float(current.get("estimated_cost_usd", 0))
    return result


def _node_from_category(parent_id: str, category: dict, depth: int,
                        tool_ids: list[str], tools: dict[str, dict],
                        ancestor_dimensions: list[dict] | None = None) -> dict:
    counts = Counter(tools[tool_id]["pool"] for tool_id in tool_ids)
    return {
        "id": f"{parent_id}/{category['key']}",
        "category_key": str(category["key"]),
        "name": str(category["name"]),
        "definition": str(category["definition"]),
        "depth": depth,
        "tool_ids": list(tool_ids),
        "pool_counts": dict(counts),
        "ancestor_dimensions": list(ancestor_dimensions or []),
    }


def _valid_routed_nodes(parent_id: str, design: dict, assignments: list[dict],
                        depth: int, tools: dict[str, dict],
                        ancestor_dimensions: list[dict] | None = None) -> tuple[list[dict], Counter]:
    category_by_key = {str(item["key"]): item for item in design["categories"]}
    memberships: dict[str, list[str]] = defaultdict(list)
    stats = Counter()
    for assignment in assignments:
        key = assignment.get("category_key")
        if key is None or str(key) not in category_by_key:
            stats["unassigned"] += 1
            continue
        memberships[str(key)].append(str(assignment["tool_id"]))
        stats["routed"] += 1
    nodes = [
        _node_from_category(
            parent_id, category_by_key[key], depth, tool_ids, tools,
            ancestor_dimensions,
        )
        for key, tool_ids in sorted(memberships.items()) if tool_ids
    ]
    stats["nonempty_children"] = len(nodes)
    return nodes, stats


def _ensure_fixed_r0_backbone(state: ExperimentState, agents: TaxonomyAgents,
                              router: ExperimentEmbeddingRouter,
                              settings: PilotSettings, config: ExperimentConfig, save) -> None:
    """Classify the complete 10k sample into the user-provided fixed R0 only."""
    if state.backbone_status.get("R0") == "completed":
        return
    fixed = load_fixed_taxonomy(settings.fixed_taxonomy_path)
    design = fixed["root_design"]
    tools = _tool_index(state)
    ordered = [tools[tool_id] for tool_id in sorted(tools)]
    checkpoint = state.backbone_checkpoint.setdefault("R0", {
        "next_index": 0, "assignments": [],
    })
    state.backbone_status["R0"] = "routing"
    save()
    parallel_batches = (
        router.workers.concurrency.classifier_workers if router.workers else 1
    )
    wave_size = settings.classification_batch_size * parallel_batches
    for start in range(int(checkpoint["next_index"]), len(ordered), wave_size):
        batch_tools = ordered[start:start + wave_size]
        assignments = router.classify(
            agents, design, batch_tools, settings.classification_batch_size,
            "backbone:R0",
        )
        checkpoint["assignments"].extend(assignments)
        checkpoint["next_index"] = start + len(batch_tools)
        state.backbone_usage = _add_usage(
            state.backbone_usage, _usage_summary(agents.llm.drain_usage(), settings)
        )
        save()
        print(
            f"[fixed R0 routing] {checkpoint['next_index']:,}/{len(ordered):,} tools",
            flush=True,
        )
    nodes, stats = _valid_routed_nodes(
        "experiment-root", design, checkpoint["assignments"], 1, tools,
        [{
            "dimension_name": design["dimension_name"],
            "dimension_definition": design["dimension_definition"],
            "depth": 0,
        }],
    )
    state.selected_nodes["R1"] = _routed_candidate_nodes(
        {node["id"]: node for node in nodes},
        {node["id"]: node["tool_ids"] for node in nodes}, tools, config,
    )
    state.backbone_summary["R0"] = {
        **dict(stats), "input_tools": len(ordered),
        "eligible_parent_nodes_for_R1": len(state.selected_nodes["R1"]),
    }
    state.backbone_checkpoint.pop("R0", None)
    state.backbone_status["R0"] = "completed"
    save()


def _representative_trial(state: ExperimentState, recommendation: dict) -> dict:
    selected = recommendation["recommended"]
    candidates = [state.trials[key] for key in selected["trial_keys"]]
    target = float(selected["mean_objective_score"])
    return min(candidates, key=lambda trial: abs(float(trial["metrics"]["objective_score"]) - target))


def _materialize_rank_backbone(state: ExperimentState, rank: str, agents: TaxonomyAgents,
                               router: ExperimentEmbeddingRouter,
                               settings: PilotSettings, config: ExperimentConfig, save,
                               workers: ExperimentWorkerPools | None = None) -> None:
    """Freeze the selected candidate and route all 10k-pool members for the next rank.

    The chosen design is produced entirely inside this experiment. Held-out tools
    never enter Designer, Refiner, or MECE prompts; after evaluation chooses and
    freezes a design, their assignments may define strata for the next rank.
    """
    if state.backbone_status.get(rank) == "completed":
        return
    recommendation = state.recommendations.get(rank) or {}
    if recommendation.get("status") != "recommended":
        state.backbone_status[rank] = "unavailable"
        save()
        return
    trial = _representative_trial(state, recommendation)
    trial_nodes = {str(item["node"]["id"]): item for item in trial["nodes"]}
    tools = _tool_index(state)
    checkpoint = state.backbone_checkpoint.setdefault(rank, {"processed": {}, "usage": {}})
    state.backbone_status[rank] = "routing"
    save()
    parents = state.selected_nodes[rank]
    pending_parents = [
        parent for parent in parents
        if str(parent["id"]) not in checkpoint["processed"]
    ]

    def route_parent(parent: dict) -> dict:
        parent_id = str(parent["id"])
        result = trial_nodes.get(parent_id)
        if not result:
            raise ValueError(f"Selected {rank} trial has no frozen design for parent {parent_id}")
        design = result["design"]
        member_tools = [tools[tool_id] for tool_id in parent["tool_ids"]]
        assignments = router.classify(
            agents, design, member_tools, settings.classification_batch_size,
            f"backbone:{rank}:{parent_id}",
        )
        children, stats = _valid_routed_nodes(
            parent_id, design, assignments, int(parent["depth"]) + 1, tools,
            list(parent.get("ancestor_dimensions") or []) + [{
                "dimension_name": design["dimension_name"],
                "dimension_definition": design["dimension_definition"],
                "depth": int(parent["depth"]),
            }],
        )
        return {
            "parent_id": parent_id,
            "parent_name": parent["name"],
            "children": children,
            "stats": dict(stats),
            "input_tools": len(member_tools),
        }

    routed_parents = (
        workers.control(route_parent, pending_parents)
        if workers else [route_parent(parent) for parent in pending_parents]
    )
    state.backbone_usage = _add_usage(
        state.backbone_usage, _usage_summary(agents.llm.drain_usage(), settings)
    )
    completed_before = len(parents) - len(pending_parents)
    for offset, routed in enumerate(routed_parents, start=1):
        parent_id = routed.pop("parent_id")
        parent_name = routed.pop("parent_name")
        checkpoint["processed"][parent_id] = routed
        save()
        print(
            f"[{rank} frozen-backbone routing {completed_before + offset}/{len(parents)}] "
            f"{parent_name} · {routed['input_tools']:,} tools",
            flush=True,
        )
    all_children = [
        child for item in checkpoint["processed"].values() for child in item["children"]
    ]
    next_rank = f"R{int(rank[1:]) + 1}"
    state.selected_nodes[next_rank] = select_representative_nodes(
        [
            child for child in all_children
            if len(child["tool_ids"]) >= config.min_tools_per_parent
            and min(child["pool_counts"].get(pool, 0) for pool in ("designer", "diagnostic", "heldout"))
            >= config.min_sample_per_pool_per_parent
        ],
        config.max_parent_nodes_per_rank,
    )
    totals = Counter()
    for item in checkpoint["processed"].values():
        totals.update(item["stats"])
        totals["input_tools"] += int(item["input_tools"])
    state.backbone_summary[rank] = {
        **dict(totals), "output_nodes": len(all_children),
        f"eligible_parent_nodes_for_{next_rank}": len(state.selected_nodes[next_rank]),
    }
    state.backbone_checkpoint.pop(rank, None)
    state.backbone_status[rank] = "completed"
    save()


def _prepare_state(config: ExperimentConfig, settings: PilotSettings) -> ExperimentState:
    with _tools_snapshot() as conn:
        database_tool_count = int(conn.execute("SELECT count(*) AS n FROM tools").fetchone()["n"])
        tools = _select_tools(
            conn, config.sample_size, config.seed,
            config.designer_pool_fraction, config.diagnostic_pool_fraction,
        )
    return ExperimentState(
        schema_version=EXPERIMENT_SCHEMA_VERSION,
        experiment_name=config.experiment_name,
        database_tool_count=database_tool_count,
        config_hash=_config_hash(config, settings),
        created_at=_now(),
        selected_tools=tools,
        selected_nodes={},
    )


def _state_path(output: Path) -> Path:
    return output / "experiment_state.json"


def _load_or_prepare(output: Path, config: ExperimentConfig, settings: PilotSettings,
                     resume: bool) -> ExperimentState:
    path = _state_path(output)
    expected = _config_hash(config, settings)
    if path.exists():
        raw = json.loads(path.read_text(encoding="utf-8"))
        if raw.get("schema_version") != EXPERIMENT_SCHEMA_VERSION:
            if raw.get("trials") or raw.get("judges"):
                raise ValueError("Existing experiment uses an older schema and contains paid results; use another output directory")
            state = _prepare_state(config, settings)
            _atomic_json(path, asdict(state))
            return state
        if not resume:
            raise ValueError(f"{path} already exists; pass --resume or use another output directory")
        state = ExperimentState.from_dict(raw)
        if state.config_hash != expected:
            raise ValueError("Experiment/platform configuration changed; resume requires the original configuration")
        with _tools_snapshot() as conn:
            current_tool_count = int(conn.execute("SELECT count(*) AS n FROM tools").fetchone()["n"])
        if current_tool_count != state.database_tool_count:
            if state.trials or state.judges or any(
                status == "completed" for status in state.backbone_status.values()
            ):
                raise ValueError(
                    f"Database changed from {state.database_tool_count:,} to {current_tool_count:,} tools; "
                    "use a new output directory so paid results are not mixed across corpus snapshots"
                )
            state = _prepare_state(config, settings)
            _atomic_json(path, asdict(state))
        return state
    state = _prepare_state(config, settings)
    _atomic_json(path, asdict(state))
    return state


def _tool_index(state: ExperimentState) -> dict[str, dict]:
    return {str(tool["id"]): tool for tool in state.selected_tools}


def _sample_from_pool(node: dict, tools: dict[str, dict], pool: str, fraction: float,
                      seed: int, minimum: int) -> list[dict]:
    candidates = [tools[tool_id] for tool_id in node["tool_ids"] if tools[tool_id]["pool"] == pool]
    candidates.sort(key=lambda tool: _hash_number(seed, node["id"], pool, tool["id"]))
    target = max(minimum, math.ceil(len(node["tool_ids"]) * fraction))
    return candidates[:min(target, len(candidates))]


def _all_from_pool(node: dict, tools: dict[str, dict], pool: str) -> list[dict]:
    return [tools[tool_id] for tool_id in node["tool_ids"] if tools[tool_id]["pool"] == pool]


def _classify_llm_batches(agents: TaxonomyAgents, design: dict, tools: list[dict],
                          batch_size: int,
                          workers: ExperimentWorkerPools | None = None) -> list[dict]:
    batches = [
        tools[start:start + batch_size]
        for start in range(0, len(tools), batch_size)
    ]

    def classify_batch(tool_batch):
        return agents.classifier.classify(design, tool_batch)

    classified = (
        workers.classify(classify_batch, batches)
        if workers else [classify_batch(batch) for batch in batches]
    )
    result = []
    allowed = {str(category["key"]) for category in design["categories"]}
    for batch in classified:
        for item in batch:
            if item.get("category_key") not in allowed:
                item["category_key"] = None
                item["confidence"] = 0.0
        result.extend(batch)
    return result


def _diagnostic_failures(assignments: list[dict], tools: list[dict], threshold: float) -> list[dict]:
    by_id = {str(tool["id"]): tool for tool in tools}
    failures = []
    for item in assignments:
        if item.get("category_key") is None or float(item.get("confidence", 0)) < threshold:
            tool = by_id.get(str(item["tool_id"]))
            if tool:
                failures.append({**semantic_tool(tool), **item})
    return failures


def _mece_examples(design: dict, assignments: list[dict], tools: list[dict]) -> dict:
    by_id = {str(tool["id"]): tool for tool in tools}
    groups: dict[str, list[dict]] = {str(category["key"]): [] for category in design["categories"]}
    groups["unassigned"] = []
    for item in assignments:
        key = item.get("category_key") if item.get("category_key") in groups else "unassigned"
        tool = by_id.get(str(item["tool_id"]))
        if tool and len(groups[key]) < 10:
            groups[key].append(semantic_tool(tool))
    return groups


def _needs_refinement(assignments: list[dict], threshold: float, rate_threshold: float) -> bool:
    failures = sum(
        item.get("category_key") is None or float(item.get("confidence", 0)) < threshold
        for item in assignments
    )
    return failures / max(1, len(assignments)) > rate_threshold


def _refine_design(agents: TaxonomyAgents, rank: str, design: dict, diagnostic: list[dict],
                   settings: PilotSettings, fixed_r1: bool | None = None,
                   ancestor_dimensions: list[dict] | None = None,
                   dynamic_unmapped: bool = False,
                   workers: ExperimentWorkerPools | None = None) -> tuple[dict, list[dict], list[dict]]:
    revisions = []
    assignments: list[dict] = []
    for revision in range(settings.max_refinements + 1):
        assignments = _classify_llm_batches(
            agents, design, diagnostic, settings.classification_batch_size, workers
        )
        failures = _diagnostic_failures(assignments, diagnostic, settings.low_confidence_threshold)
        rate = len(failures) / max(1, len(assignments))
        event = {"revision": revision, "failure_rate": rate, "failures": len(failures)}
        revisions.append(event)
        if rate <= settings.diagnostic_rate_threshold or revision >= settings.max_refinements:
            break
        use_fixed_r1_policy = rank == "R1" if fixed_r1 is None else fixed_r1
        if use_fixed_r1_policy:
            candidate = agents.refiner.refine_fixed_r1(design, failures)
            design = validate_fixed_r1_refinement(design, candidate)
        else:
            candidate = agents.refiner.refine(design, failures, None)
            validate_design(candidate, None, allow_terminal=False)
            validate_atomic_category_names(candidate)
            if dynamic_unmapped:
                validate_unmapped_domain_design(candidate)
            else:
                validate_dimension_progression(candidate, ancestor_dimensions or [])
            design = candidate
        event["refined"] = True
    return design, assignments, revisions


def _assignment_metrics(design: dict, assignments: list[dict], threshold: float) -> dict:
    total = len(assignments)
    unassigned = sum(item.get("category_key") is None for item in assignments)
    low_confidence = sum(
        item.get("category_key") is not None and float(item.get("confidence", 0)) < threshold
        for item in assignments
    )
    good = [item for item in assignments if item.get("category_key") is not None and float(item.get("confidence", 0)) >= threshold]
    counts = Counter(str(item["category_key"]) for item in good)
    category_count = len(design.get("categories") or [])
    nonempty = len(counts)
    if good and nonempty > 1:
        entropy = -sum((count / len(good)) * math.log(count / len(good)) for count in counts.values())
        normalized_entropy = entropy / math.log(category_count) if category_count > 1 else 0.0
    else:
        normalized_entropy = 0.0
    failure_rate = (unassigned + low_confidence) / max(1, total)
    coverage = nonempty / max(1, category_count)
    # Held-out failure rate is the single pre-registered primary endpoint. The
    # balance and coverage metrics remain secondary inputs to the blinded judge;
    # no arbitrary hand-tuned weights are used to choose the shortlist.
    objective_score = failure_rate
    return {
        "heldout_tools": total,
        "unassigned": unassigned,
        "low_confidence": low_confidence,
        "failure_rate": failure_rate,
        "category_count": category_count,
        "nonempty_categories": nonempty,
        "category_coverage": coverage,
        "normalized_entropy": normalized_entropy,
        "largest_category_share": max(counts.values(), default=0) / max(1, len(good)),
        "objective_score": objective_score,
        "counts": dict(counts),
    }


def _usage_summary(rows: Iterable[Usage], settings: PilotSettings) -> dict:
    items = list(rows)
    return {
        "prompt_tokens": sum(item.prompt_tokens for item in items),
        "cached_prompt_tokens": sum(item.cached_prompt_tokens for item in items),
        "completion_tokens": sum(item.completion_tokens for item in items),
        "estimated_cost_usd": sum(estimate_usage_cost(item, settings) for item in items),
        "calls": len(items),
    }


def _merge_metrics(metrics: list[dict]) -> dict:
    total = sum(item["heldout_tools"] for item in metrics)
    unassigned = sum(item["unassigned"] for item in metrics)
    low = sum(item["low_confidence"] for item in metrics)
    weighted = lambda key: sum(item[key] * item["heldout_tools"] for item in metrics) / max(1, total)
    return {
        "heldout_tools": total,
        "unassigned": unassigned,
        "low_confidence": low,
        "failure_rate": (unassigned + low) / max(1, total),
        "category_coverage": weighted("category_coverage"),
        "normalized_entropy": weighted("normalized_entropy"),
        "largest_category_share": weighted("largest_category_share"),
        "mean_category_count": statistics.fmean(item["category_count"] for item in metrics) if metrics else 0,
        "objective_score": weighted("objective_score"),
    }


def _design_digest(design: dict) -> dict:
    return {
        "dimension_name": design.get("dimension_name"),
        "dimension_definition": design.get("dimension_definition"),
        "rationale": design.get("rationale", ""),
        "terminal": bool(design.get("terminal", False)),
        "categories": [
            {
                "key": item.get("key"),
                "name": item.get("name"),
                "definition": item.get("definition"),
                "inclusion_criteria": item.get("inclusion_criteria"),
                "exclusion_criteria": item.get("exclusion_criteria"),
            }
            for item in design.get("categories") or []
        ],
    }


def _trial_key(rank: str, designer_fraction: float | None, diagnostic_fraction: float,
               seed_index: int) -> str:
    designer = "fixed" if designer_fraction is None else f"{designer_fraction:.6f}"
    return f"{rank}:d={designer}:p={diagnostic_fraction:.6f}:seed={seed_index}"


def _run_trial(state: ExperimentState, rank: str, designer_fraction: float | None,
               diagnostic_fraction: float, seed_index: int, agents: TaxonomyAgents,
               router: ExperimentEmbeddingRouter,
               settings: PilotSettings, config: ExperimentConfig,
               workers: ExperimentWorkerPools | None = None) -> dict:
    tools = _tool_index(state)
    fixed = load_fixed_taxonomy(settings.fixed_taxonomy_path)
    experiment_seed = config.seed + seed_index * 1_000_003

    def run_parent(node: dict) -> dict:
        diagnostic = _sample_from_pool(
            node, tools, "diagnostic", diagnostic_fraction, experiment_seed,
            config.min_sample_per_pool_per_parent,
        )
        heldout = _all_from_pool(node, tools, "heldout")
        fixed_r1 = rank == "R1" and node["category_key"] in fixed["layer_two_designs"]
        dynamic_unmapped = (
            rank == "R1"
            and node["category_key"] in set(fixed.get("dynamic_layer_two_parents") or [])
        )
        if fixed_r1:
            design = deepcopy(fixed["layer_two_designs"][node["category_key"]])
            designer_n = 0
        else:
            designer = (
                _all_from_pool(node, tools, "designer")
                if dynamic_unmapped
                else _sample_from_pool(
                    node, tools, "designer", float(designer_fraction), experiment_seed,
                    config.min_sample_per_pool_per_parent,
                )
            )
            designer_n = len(designer)
            fraction_key = "unmapped-full-pool" if dynamic_unmapped else f"{designer_fraction:.6f}"
            cache_key = f"{rank}:{node['id']}:d={fraction_key}:seed={seed_index}"
            if cache_key not in state.design_cache:
                if dynamic_unmapped:
                    fixed_domains = [
                        {"name": category["name"], "definition": category["definition"]}
                        for category in fixed["root_design"]["categories"]
                        if category["key"] != node["category_key"]
                    ]
                    candidate = agents.designer.design_unmapped_domains(
                        node, designer, fixed_domains
                    )
                else:
                    candidate = agents.designer.design(
                        node, designer, None, node.get("ancestor_dimensions") or []
                    )
                validate_design(candidate, None)
                if candidate.get("terminal") is not True:
                    validate_atomic_category_names(candidate)
                    if dynamic_unmapped:
                        validate_unmapped_domain_design(candidate)
                    else:
                        validate_dimension_progression(
                            candidate, node.get("ancestor_dimensions") or []
                        )
                state.design_cache[cache_key] = _design_digest(candidate)
            design = deepcopy(state.design_cache[cache_key])
            validate_design(design, None)
            if design.get("terminal") is not True:
                validate_atomic_category_names(design)
                if dynamic_unmapped:
                    validate_unmapped_domain_design(design)
                else:
                    validate_dimension_progression(
                        design, node.get("ancestor_dimensions") or []
                    )
            if design.get("terminal") is True:
                raise ValueError(f"Designer marked sampled experimental parent {node['name']!r} terminal")
        design, diagnostic_assignments, revisions = _refine_design(
            agents, rank, design, diagnostic, settings, fixed_r1=fixed_r1,
            ancestor_dimensions=node.get("ancestor_dimensions") or [],
            dynamic_unmapped=dynamic_unmapped,
            workers=workers,
        )
        mece = {"valid": None, "issues": []}
        if not fixed_r1:
            mece = agents.mece_validator.validate(
                design, _mece_examples(design, diagnostic_assignments, diagnostic), None
            )
            candidate = mece.get("design")
            if isinstance(candidate, dict):
                validate_design(candidate, None, allow_terminal=False)
                validate_atomic_category_names(candidate)
                if dynamic_unmapped:
                    validate_unmapped_domain_design(candidate)
                else:
                    validate_dimension_progression(
                        candidate, node.get("ancestor_dimensions") or []
                    )
                design = candidate
        heldout_assignments = router.classify(
            agents, design, heldout, settings.classification_batch_size,
            f"trial:{_trial_key(rank, designer_fraction, diagnostic_fraction, seed_index)}:{node['id']}",
        )
        metrics = _assignment_metrics(design, heldout_assignments, settings.low_confidence_threshold)
        failures = _diagnostic_failures(heldout_assignments, heldout, settings.low_confidence_threshold)
        return {
            "node": {key: node[key] for key in ("id", "category_key", "name", "definition", "depth")},
            "designer_sample_size": designer_n,
            "diagnostic_sample_size": len(diagnostic),
            "heldout_sample_size": len(heldout),
            "revisions": revisions,
            "mece_valid": mece.get("valid"),
            "mece_issues": mece.get("issues") or [],
            "design": _design_digest(design),
            "metrics": metrics,
            "heldout_failure_examples": [semantic_tool(item) for item in failures[:8]],
        }

    parents = state.selected_nodes[rank]
    if workers:
        print(
            f"[{rank} parent controls] {len(parents):,} independent parent loop(s); "
            f"control={'dynamic' if workers.concurrency.control_workers == 0 else workers.concurrency.control_workers}, "
            f"classifier={workers.concurrency.classifier_workers}",
            flush=True,
        )
        node_results = workers.control(
            run_parent,
            parents,
            lambda completed, total: print(
                f"[{rank} parent controls] {completed:,}/{total:,} completed",
                flush=True,
            ),
        )
    else:
        node_results = [run_parent(node) for node in parents]
    usage = _usage_summary(agents.llm.drain_usage(), settings)
    return {
        "rank": rank,
        "designer_fraction": designer_fraction,
        "diagnostic_fraction": diagnostic_fraction,
        "seed_index": seed_index,
        "status": "completed",
        "nodes": node_results,
        "metrics": _merge_metrics([node["metrics"] for node in node_results]),
        "usage": usage,
        "completed_at": _now(),
    }


def candidate_grid(rank: str, config: ExperimentConfig) -> list[tuple[float | None, float]]:
    if rank == "R1":
        return [(None, pilot) for pilot in config.diagnostic_fractions]
    return [(designer, pilot) for designer in config.designer_fractions for pilot in config.diagnostic_fractions]


def _trial_group(state: ExperimentState, rank: str, designer: float | None,
                 diagnostic: float) -> list[dict]:
    prefix = _trial_key(rank, designer, diagnostic, 0).rsplit(":seed=", 1)[0]
    return [trial for key, trial in state.trials.items() if key.startswith(prefix + ":seed=") and trial.get("status") == "completed"]


def _aggregate_candidate(state: ExperimentState, rank: str, designer: float | None,
                         diagnostic: float) -> dict | None:
    trials = _trial_group(state, rank, designer, diagnostic)
    if not trials:
        return None
    scores = [trial["metrics"]["objective_score"] for trial in trials]
    failures = [trial["metrics"]["failure_rate"] for trial in trials]
    designer_sizes = [
        node["designer_sample_size"] for trial in trials for node in trial["nodes"]
        if node["designer_sample_size"] > 0
    ]
    diagnostic_sizes = [
        node["diagnostic_sample_size"] for trial in trials for node in trial["nodes"]
    ]
    return {
        "candidate_key": _trial_key(rank, designer, diagnostic, 0).rsplit(":seed=", 1)[0],
        "rank": rank,
        "designer_fraction": designer,
        "diagnostic_fraction": diagnostic,
        "repeats": len(trials),
        "mean_objective_score": statistics.fmean(scores),
        "standard_error": statistics.stdev(scores) / math.sqrt(len(scores)) if len(scores) > 1 else 0.0,
        "mean_failure_rate": statistics.fmean(failures),
        "mean_category_coverage": statistics.fmean(t["metrics"]["category_coverage"] for t in trials),
        "mean_normalized_entropy": statistics.fmean(t["metrics"]["normalized_entropy"] for t in trials),
        "mean_category_count": statistics.fmean(t["metrics"]["mean_category_count"] for t in trials),
        "actual_designer_samples_per_parent": {
            "mean": statistics.fmean(designer_sizes) if designer_sizes else 0,
            "median": statistics.median(designer_sizes) if designer_sizes else 0,
            "min": min(designer_sizes, default=0),
            "max": max(designer_sizes, default=0),
        },
        "actual_diagnostic_samples_per_parent": {
            "mean": statistics.fmean(diagnostic_sizes) if diagnostic_sizes else 0,
            "median": statistics.median(diagnostic_sizes) if diagnostic_sizes else 0,
            "min": min(diagnostic_sizes, default=0),
            "max": max(diagnostic_sizes, default=0),
        },
        "total_cost_usd": sum(t["usage"]["estimated_cost_usd"] for t in trials),
        "total_calls": sum(t["usage"]["calls"] for t in trials),
        "trial_keys": [
            _trial_key(rank, designer, diagnostic, int(trial["seed_index"])) for trial in trials
        ],
    }


def _stage_one_shortlist(state: ExperimentState, rank: str, config: ExperimentConfig) -> list[tuple[float | None, float]]:
    candidates = []
    for designer, diagnostic in candidate_grid(rank, config):
        aggregate = _aggregate_candidate(state, rank, designer, diagnostic)
        if aggregate:
            candidates.append((aggregate["mean_objective_score"], designer or 0.0, diagnostic, designer))
    candidates.sort()
    return [(item[3], item[2]) for item in candidates[:config.stage_two_candidates]]


def _judge_payload(state: ExperimentState, aggregate: dict) -> dict:
    first = state.trials[aggregate["trial_keys"][0]]
    return {
        "sampling": {
            "designer_fraction": aggregate["designer_fraction"],
            "diagnostic_fraction": aggregate["diagnostic_fraction"],
            "repeats": aggregate["repeats"],
        },
        "heldout_metrics": {
            key: aggregate[key] for key in (
                "mean_failure_rate", "mean_category_coverage", "mean_normalized_entropy",
                "mean_category_count", "mean_objective_score", "standard_error",
            )
        },
        "node_designs": [
            {
                "parent": node["node"]["name"],
                "design": node["design"],
                "heldout_metrics": node["metrics"],
                "heldout_failure_examples": node["heldout_failure_examples"],
            }
            for node in first["nodes"]
        ],
    }


def _run_judging(state: ExperimentState, rank: str, shortlist: list[tuple[float | None, float]],
                 judge: SamplingExperimentJudgeAgent, settings: PilotSettings, config: ExperimentConfig,
                 save) -> None:
    aggregates = [
        _aggregate_candidate(state, rank, designer, diagnostic)
        for designer, diagnostic in shortlist[:config.judge_max_candidates]
    ]
    aggregates = [item for item in aggregates if item]
    for left in range(len(aggregates)):
        for right in range(left + 1, len(aggregates)):
            for repeat in range(config.judge_repeats):
                for swapped in (False, True):
                    a, b = (aggregates[right], aggregates[left]) if swapped else (aggregates[left], aggregates[right])
                    key = f"{rank}:{a['candidate_key']}:{b['candidate_key']}:repeat={repeat}"
                    if key in state.judges:
                        continue
                    result = judge.compare(rank, _judge_payload(state, a), _judge_payload(state, b))
                    winner = str(result.get("winner", "tie")).strip().upper()
                    if winner not in {"A", "B", "TIE"}:
                        winner = "TIE"
                    state.judges[key] = {
                        "rank": rank,
                        "candidate_a": a["candidate_key"],
                        "candidate_b": b["candidate_key"],
                        "winner": winner,
                        "confidence": min(1.0, max(0.0, float(result.get("confidence") or 0))),
                        "rationale": str(result.get("rationale") or ""),
                        "usage": _usage_summary(judge.llm.drain_usage(), settings),
                    }
                    save()


def _recommend(state: ExperimentState, rank: str, shortlist: list[tuple[float | None, float]]) -> dict:
    aggregates = [
        _aggregate_candidate(state, rank, designer, diagnostic)
        for designer, diagnostic in shortlist
    ]
    aggregates = [item for item in aggregates if item]
    if not aggregates:
        return {"rank": rank, "status": "no_successful_candidates"}
    best = min(aggregates, key=lambda item: item["mean_objective_score"])
    one_se_limit = best["mean_objective_score"] + best["standard_error"]
    eligible = [item for item in aggregates if item["mean_objective_score"] <= one_se_limit + 1e-12]
    votes = Counter()
    for item in state.judges.values():
        if item["rank"] != rank:
            continue
        if item["winner"] == "A":
            votes[item["candidate_a"]] += 1
        elif item["winner"] == "B":
            votes[item["candidate_b"]] += 1
        else:
            votes[item["candidate_a"]] += 0.5
            votes[item["candidate_b"]] += 0.5
    def sample_load(item: dict) -> float:
        return float(item["designer_fraction"] or 0) + float(item["diagnostic_fraction"])
    selected = min(
        eligible,
        key=lambda item: (-votes[item["candidate_key"]], sample_load(item), item["mean_objective_score"]),
    )
    suggested_counts = {
        "designer_sample_size": (
            None if selected["designer_fraction"] is None
            else round(float(selected["actual_designer_samples_per_parent"]["median"]))
        ),
        "pilot_sample_size": round(
            float(selected["actual_diagnostic_samples_per_parent"]["median"])
        ),
    }
    return {
        "rank": rank,
        "status": "recommended",
        "rule": "best LLM-judge vote among candidates within one standard error of the best held-out score; then smallest sample",
        "one_standard_error_limit": one_se_limit,
        "recommended": selected,
        "suggested_production_counts": suggested_counts,
        "judge_votes": dict(votes),
        "compared_candidates": aggregates,
    }


def _write_report(
    output: Path,
    state: ExperimentState,
    config: ExperimentConfig,
    concurrency: ExperimentConcurrency | None = None,
) -> None:
    concurrency = concurrency or ExperimentConcurrency()
    totals = Counter()
    if state.backbone_usage:
        totals["calls"] += state.backbone_usage.get("calls", 0)
        totals["prompt_tokens"] += state.backbone_usage.get("prompt_tokens", 0)
        totals["cached_prompt_tokens"] += state.backbone_usage.get("cached_prompt_tokens", 0)
        totals["completion_tokens"] += state.backbone_usage.get("completion_tokens", 0)
        totals["cost_micro_usd"] += round(state.backbone_usage.get("estimated_cost_usd", 0) * 1_000_000)
    for trial in state.trials.values():
        if trial.get("usage"):
            totals["calls"] += trial["usage"]["calls"]
            totals["prompt_tokens"] += trial["usage"]["prompt_tokens"]
            totals["cached_prompt_tokens"] += trial["usage"]["cached_prompt_tokens"]
            totals["completion_tokens"] += trial["usage"]["completion_tokens"]
            totals["cost_micro_usd"] += round(trial["usage"]["estimated_cost_usd"] * 1_000_000)
    for item in state.judges.values():
        totals["calls"] += item["usage"]["calls"]
        totals["prompt_tokens"] += item["usage"]["prompt_tokens"]
        totals["cached_prompt_tokens"] += item["usage"]["cached_prompt_tokens"]
        totals["completion_tokens"] += item["usage"]["completion_tokens"]
        totals["cost_micro_usd"] += round(item["usage"]["estimated_cost_usd"] * 1_000_000)
    summary = {
        "experiment_name": state.experiment_name,
        "structure_source": "fixed R0/R1 plus designs generated inside this experiment",
        "database_tool_count": state.database_tool_count,
        "sample_size": len(state.selected_tools),
        "pool_counts": dict(Counter(tool["pool"] for tool in state.selected_tools)),
        "selected_parent_nodes": {rank: len(nodes) for rank, nodes in state.selected_nodes.items()},
        "worker_configuration": asdict(concurrency),
        "backbone_status": state.backbone_status,
        "backbone_summary": state.backbone_summary,
        "recommendations": state.recommendations,
        "manual_production_settings": {
            rank: {
                "node_depth": int(rank[1:]),
                **recommendation["suggested_production_counts"],
            }
            for rank, recommendation in state.recommendations.items()
            if recommendation.get("status") == "recommended"
        },
        "usage": {
            "calls": totals["calls"],
            "prompt_tokens": totals["prompt_tokens"],
            "cached_prompt_tokens": totals["cached_prompt_tokens"],
            "completion_tokens": totals["completion_tokens"],
            "estimated_cost_usd": totals["cost_micro_usd"] / 1_000_000,
        },
        "generated_at": _now(),
    }
    _atomic_json(output / "experiment_summary.json", summary)
    lines = [
        f"# Sampling experiment: {state.experiment_name}", "",
        "- Structure source: fixed R0/R1 plus designs generated inside this experiment (no prior taxonomy)",
        f"- Complete database snapshot: {state.database_tool_count:,} eligible tools",
        f"- Corpus sample: {len(state.selected_tools):,} tools",
        f"- Pools: {summary['pool_counts']}",
        f"- Workers: control {'dynamic per ready parent' if concurrency.control_workers == 0 else concurrency.control_workers}; "
        f"classifier {concurrency.classifier_workers}; embedding {concurrency.embedding_workers}",
        f"- Model calls: {totals['calls']:,}",
        f"- Estimated cost: ${summary['usage']['estimated_cost_usd']:,.4f}", "",
        "## Recommendations", "",
    ]
    for rank in config.ranks:
        recommendation = state.recommendations.get(rank) or {"status": "not_run"}
        if recommendation.get("status") != "recommended":
            lines.append(f"- **{rank}:** {recommendation.get('status')}")
            continue
        selected = recommendation["recommended"]
        counts = recommendation["suggested_production_counts"]
        designer = "fixed / not applicable" if selected["designer_fraction"] is None else f"{selected['designer_fraction']:.1%}"
        lines.append(
            f"- **{rank}:** Designer {designer}; diagnostic {selected['diagnostic_fraction']:.1%}; "
            f"suggested production counts: Designer {counts['designer_sample_size']}, "
            f"pilot {counts['pilot_sample_size']}; "
            f"held-out failure {selected['mean_failure_rate']:.2%}; "
            f"score {selected['mean_objective_score']:.4f} ± {selected['standard_error']:.4f}; "
            f"actual Designer samples/parent {selected['actual_designer_samples_per_parent']['min']}–"
            f"{selected['actual_designer_samples_per_parent']['max']}, diagnostic samples/parent "
            f"{selected['actual_diagnostic_samples_per_parent']['min']}–"
            f"{selected['actual_diagnostic_samples_per_parent']['max']}."
        )
    lines.extend([
        "", "## Interpretation", "",
        "The held-out pool was never shown to Designer, Refiner, or MECE. It was used only after each candidate design was frozen.",
        "R0 is fixed and therefore is not tuned. R1 tunes diagnostic/refinement sample size only; R2 and deeper ranks tune both Designer and diagnostic samples.",
        "Frozen-design routing and held-out evaluation use the same embedding-first router and LLM fallback thresholds as production. Diagnostic/refinement pilots remain direct LLM classifications, matching the production node loop.",
    ])
    (output / "experiment_report.md").write_text("\n".join(lines) + "\n", encoding="utf-8")


def _print_plan(state: ExperimentState, config: ExperimentConfig) -> None:
    pools = Counter(tool["pool"] for tool in state.selected_tools)
    print(f"Experiment: {state.experiment_name}")
    print("Structure: fixed R0/R1 + experiment-generated deeper backbone; no prior taxonomy")
    print(f"Complete database snapshot: {state.database_tool_count:,} eligible tools")
    print(f"Tools: {len(state.selected_tools):,} · designer {pools['designer']:,} · diagnostic {pools['diagnostic']:,} · held-out {pools['heldout']:,}")
    stage_one_heldout = 0
    stage_two_heldout = 0
    judge_calls = 0
    for rank in config.ranks:
        nodes = state.selected_nodes.get(rank, [])
        combinations = len(candidate_grid(rank, config))
        heldout = sum(node["pool_counts"].get("heldout", 0) for node in nodes)
        stage_one_heldout += heldout * combinations
        stage_two_heldout += heldout * min(config.stage_two_candidates, combinations) * max(0, config.repeat_seeds - 1)
        judged = min(config.stage_two_candidates, combinations, config.judge_max_candidates)
        judge_calls += judged * (judged - 1) // 2 * config.judge_repeats * 2
        previous_rank = "R0" if rank == "R1" else f"R{int(rank[1:]) - 1}"
        if state.backbone_status.get(previous_rank) == "completed":
            print(f"{rank}: {len(nodes)} eligible parent nodes · {combinations} stage-one combinations · {heldout:,} held-out assignments/combination")
        else:
            print(f"{rank}: {combinations} stage-one combinations · parent coverage pending prior experimental backbone")
    if state.backbone_status.get("R0") == "completed":
        print(
            f"Planned evaluation volume: {stage_one_heldout + stage_two_heldout:,} held-out tool assignments "
            f"({stage_one_heldout:,} stage 1 + up to {stage_two_heldout:,} repeated shortlist) · "
            f"up to {judge_calls:,} Judge calls; diagnostic/refinement calls are additional."
        )
    else:
        print("Fixed R0 routing is pending; it will classify the 10,000-tool sample using only the user-provided R0 categories.")


def run_experiment(output: Path, config: ExperimentConfig, settings: PilotSettings,
                   execute: bool, resume: bool,
                   concurrency: ExperimentConcurrency | None = None) -> None:
    concurrency = concurrency or ExperimentConcurrency()
    concurrency.validate()
    state = _load_or_prepare(output, config, settings, resume)
    _print_plan(state, config)
    control_label = (
        "dynamic (one per ready parent)" if concurrency.control_workers == 0
        else str(concurrency.control_workers)
    )
    print(
        f"Experiment workers: control {control_label} · "
        f"classifier {concurrency.classifier_workers} · "
        f"embedding {concurrency.embedding_workers}",
        flush=True,
    )
    if not execute:
        _write_report(output, state, config, concurrency)
        print("Prepared only: no LLM calls were made. Re-run with --execute --resume to start paid evaluation.")
        return
    llm = LLM(settings.api_base_url, settings.model, settings.embedding_model)
    agents = TaxonomyAgents.from_llm(llm)
    judge = SamplingExperimentJudgeAgent(llm)
    save = lambda: _atomic_json(_state_path(output), asdict(state))
    workers = ExperimentWorkerPools(concurrency)
    router = ExperimentEmbeddingRouter(output, llm, settings, workers)
    try:
        def embedding_progress(completed: int, total: int) -> None:
            state.backbone_usage = _add_usage(
                state.backbone_usage, _usage_summary(llm.drain_usage(), settings)
            )
            save()
            print(f"[tool embeddings] {completed:,}/{total:,} tools", flush=True)

        router.prepare_tools(state.selected_tools, embedding_progress)
        _ensure_fixed_r0_backbone(state, agents, router, settings, config, save)
        _print_plan(state, config)
        for rank in config.ranks:
            if not state.selected_nodes.get(rank):
                state.recommendations[rank] = {"rank": rank, "status": "no_eligible_experimental_nodes"}
                save()
                continue
            grid = candidate_grid(rank, config)
            for index, (designer, diagnostic) in enumerate(grid, start=1):
                key = _trial_key(rank, designer, diagnostic, 0)
                if state.trials.get(key, {}).get("status") == "completed":
                    continue
                print(f"[{rank} stage 1 {index}/{len(grid)}] Designer={designer} diagnostic={diagnostic}", flush=True)
                try:
                    state.trials[key] = _run_trial(
                        state, rank, designer, diagnostic, 0, agents, router,
                        settings, config, workers
                    )
                except Exception as exc:
                    state.trials[key] = {
                        "status": "failed", "error": str(exc), "completed_at": _now(),
                        "usage": _usage_summary(agents.llm.drain_usage(), settings),
                    }
                save()
            shortlist = _stage_one_shortlist(state, rank, config)
            for designer, diagnostic in shortlist:
                for seed_index in range(1, config.repeat_seeds):
                    key = _trial_key(rank, designer, diagnostic, seed_index)
                    if state.trials.get(key, {}).get("status") == "completed":
                        continue
                    print(f"[{rank} stage 2 seed {seed_index + 1}/{config.repeat_seeds}] Designer={designer} diagnostic={diagnostic}", flush=True)
                    try:
                        state.trials[key] = _run_trial(
                            state, rank, designer, diagnostic, seed_index, agents,
                            router, settings, config, workers
                        )
                    except Exception as exc:
                        state.trials[key] = {
                            "status": "failed", "error": str(exc), "completed_at": _now(),
                            "usage": _usage_summary(agents.llm.drain_usage(), settings),
                        }
                    save()
            _run_judging(state, rank, shortlist, judge, settings, config, save)
            state.recommendations[rank] = _recommend(state, rank, shortlist)
            save()
            if rank != config.ranks[-1]:
                _materialize_rank_backbone(
                    state, rank, agents, router, settings, config, save, workers
                )
            _write_report(output, state, config, concurrency)
        _write_report(output, state, config, concurrency)
        print(f"Completed. Report: {output / 'experiment_report.md'}")
    finally:
        router.close()
        workers.close()


def _load_env(path: str | None) -> None:
    if not path:
        return
    for line in Path(path).read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        os.environ.setdefault(key.strip(), value.strip().strip("'\""))


def parser() -> argparse.ArgumentParser:
    root = argparse.ArgumentParser(
        prog="taxonomy-sampling-experiment",
        description="Run an isolated concurrent 10,000-tool sample-size experiment without a prior taxonomy.",
    )
    root.add_argument("--env-file")
    root.add_argument("--config", default="experiments/sampling/runtime.example.json", help="pilot runtime configuration")
    root.add_argument("--experiment-config", default="experiments/sampling/experiment.example.json")
    root.add_argument("--output", default="/exports/pilot-experiment/router-parity")
    root.add_argument("--execute", action="store_true", help="make paid LLM calls; omitted means prepare/dry-run")
    root.add_argument("--resume", action="store_true", help="resume from experiment_state.json")
    root.add_argument(
        "--classifier-workers", type=int,
        default=int(os.environ.get("SAMPLING_CLASSIFIER_WORKERS", "50")),
    )
    root.add_argument(
        "--embedding-workers", type=int,
        default=int(os.environ.get("SAMPLING_EMBEDDING_WORKERS", "16")),
    )
    root.add_argument(
        "--control-workers", type=int,
        default=int(os.environ.get("SAMPLING_CONTROL_WORKERS", "0")),
        help="0 starts one logical control task per ready parent",
    )
    return root


def main() -> None:
    args = parser().parse_args()
    _load_env(args.env_file)
    experiment = ExperimentConfig.load(args.experiment_config)
    settings = PilotSettings.load(args.config)
    concurrency = ExperimentConcurrency(
        classifier_workers=args.classifier_workers,
        embedding_workers=args.embedding_workers,
        control_workers=args.control_workers,
    )
    run_experiment(
        Path(args.output).resolve(), experiment, settings,
        args.execute, args.resume, concurrency,
    )


if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        print("\nExperiment paused. Re-run with --execute --resume.", file=sys.stderr)
