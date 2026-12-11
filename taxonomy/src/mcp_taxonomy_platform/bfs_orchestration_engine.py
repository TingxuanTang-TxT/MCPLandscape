from __future__ import annotations

import hashlib
import json
import math
import os
import threading
import time
import uuid

import numpy as np

from .agent_registry import TaxonomyAgents
from .classification_reuse import (
    iter_seed_assignments,
    read_seed_metadata,
    taxonomy_fingerprint,
)
from .classifier_taxonomy_cache import ClassifierTaxonomyCache
from .agent_shared import (
    complete_leaf_grounded_refinement_definition,
    semantic_tool,
    single_axis_split_guidance,
    validate_atomic_category_names,
    validate_design,
    validate_dimension_progression,
    validate_unmapped_domain_design,
)
from .fixed_taxonomy_loader import load_fixed_taxonomy
from .fixed_r1_refinement_policy import validate_fixed_r1_refinement
from .level_alignment_agent import compact_alignment_dimensions
from .supplied_taxonomy_loader import load_supplied_taxonomy, node_design
from .embedding_semantics import category_embedding_text, tool_embedding_text
from .platform_settings import Settings
from .postgres_database import (
    audit,
    claim_job,
    claim_ready_control_job,
    connect,
    defer_job,
    fail_job,
    finish_job,
    record_usage,
)
from .model_api_client import LLM
from .tool_input_quality_filter import semantic_quality_reason


CONTROL_JOB_TYPES = ["control", "materialize", "align", "prototype"]

class JobDeferred(Exception):
    def __init__(self, reason: str, seconds: int = 30):
        super().__init__(reason)
        self.seconds = seconds


def create_run(name: str, settings: Settings) -> str:
    with connect() as conn:
        # A run is an immutable, transactionally consistent snapshot of every
        # eligible tool currently in PostgreSQL. Block concurrent ingestion for
        # the few statements needed to create the root membership.
        conn.execute("LOCK TABLE tools IN SHARE MODE")
        database_tool_count = int(conn.execute("SELECT count(*) AS n FROM tools").fetchone()["n"])
        version = conn.execute(
            "INSERT INTO taxonomy_versions(name,config) VALUES(%s,%s::jsonb) RETURNING id",
            (name, json.dumps(settings.as_dict())),
        ).fetchone()["id"]
        if settings.exclude_placeholder_descriptions:
            _buffer_semantically_invalid_tools(conn, version)
        eligible_tool_count = int(conn.execute("""
          SELECT count(*) AS n FROM tools t
          WHERE NOT EXISTS(
            SELECT 1 FROM taxonomy_data_quality_buffer q
            WHERE q.version_id=%s AND q.tool_id=t.id
          )
        """, (version,)).fetchone()["n"])
        root = conn.execute("""
          INSERT INTO taxonomy_nodes(version_id,category_key,name,definition,depth,tool_count)
          VALUES(%s,'root','MCP Tools','All eligible MCP tools',0,%s) RETURNING id
        """, (version, eligible_tool_count)).fetchone()["id"]
        conn.execute("""
          INSERT INTO node_memberships(version_id,node_id,tool_id)
          SELECT %s,%s,t.id FROM tools t
          WHERE NOT EXISTS(
            SELECT 1 FROM taxonomy_data_quality_buffer q
            WHERE q.version_id=%s AND q.tool_id=t.id
          )
        """, (version, root, version))
        membership_count = _member_count(conn, root)
        if membership_count != eligible_tool_count:
            raise RuntimeError(
                f"Incomplete eligible-tool snapshot: expected {eligible_tool_count}, materialized {membership_count}"
            )
        _enqueue(conn, version, root, "control", {}, f"control:{root}")
        audit(conn, version, root, "orchestrator", "run_created", {
            "tool_count": membership_count,
            "database_tool_count": database_tool_count,
            "data_quality_excluded": database_tool_count - eligible_tool_count,
            "source": "complete_tools_table_snapshot",
            "completeness_verified": True,
        })
        conn.commit()
    return str(version)


def create_classifier_only_run(name: str, taxonomy_path: str, settings: Settings,
                               reuse_assignments_path: str | None = None) -> dict:
    """Create a frozen-tree run that maps every eligible database tool."""
    supplied = load_supplied_taxonomy(taxonomy_path)
    target_fingerprint = taxonomy_fingerprint(supplied["root"])
    seed_metadata = None
    if reuse_assignments_path:
        seed_metadata = read_seed_metadata(reuse_assignments_path)
        if seed_metadata.get("source_version_status") not in {"completed", "review_ready"}:
            raise ValueError(
                "Reusable assignments must come from a completed or review-ready source run"
            )
        if seed_metadata["taxonomy_fingerprint"] != target_fingerprint:
            raise ValueError(
                "Reusable assignments were exported from a different taxonomy; "
                "refusing to import stale category paths"
            )
    with connect() as conn:
        conn.execute("LOCK TABLE tools IN SHARE MODE")
        database_tool_count = int(conn.execute("SELECT count(*) AS n FROM tools").fetchone()["n"])
        if database_tool_count == 0:
            raise ValueError("Cannot create a classifier-only run because the database contains no tools")
        config = {
            **settings.as_dict(),
            "run_mode": "classifier_only",
            "supplied_taxonomy_source": supplied["source"],
            "supplied_taxonomy_fingerprint": target_fingerprint,
            "reuse_assignments_source": seed_metadata["source"] if seed_metadata else None,
        }
        version = conn.execute(
            """INSERT INTO taxonomy_versions(name,config,semantic_ranks)
               VALUES(%s,%s::jsonb,%s::jsonb) RETURNING id""",
            (name, json.dumps(config), json.dumps(supplied["semantic_ranks"])),
        ).fetchone()["id"]
        if settings.exclude_placeholder_descriptions:
            _buffer_semantically_invalid_tools(conn, version)
        eligible_tool_count = int(conn.execute("""
          SELECT count(*) AS n FROM tools t
          WHERE NOT EXISTS(
            SELECT 1 FROM taxonomy_data_quality_buffer q
            WHERE q.version_id=%s AND q.tool_id=t.id
          )
        """, (version,)).fetchone()["n"])

        node_count = 0
        leaf_count = 0
        node_ids_by_path: dict[tuple[str, ...], object] = {}
        leaf_paths: set[tuple[str, ...]] = set()

        def insert_node(node: dict, parent_id=None, depth: int = 0,
                        parent_path: tuple[str, ...] = ()):
            nonlocal node_count, leaf_count
            node_path = (*parent_path, str(node["category_key"]))
            design = node_design(node, supplied["source"])
            status = "terminal" if not node["children"] else ("queued" if depth == 0 else "waiting")
            row = conn.execute("""
              INSERT INTO taxonomy_nodes(
                version_id,parent_id,category_key,name,definition,depth,status,
                splitting_dimension,dimension_definition,semantic_rank,design,tool_count
              ) VALUES(%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s::jsonb,0)
              RETURNING id
            """, (
                version, parent_id, node["category_key"], node["name"],
                node["definition"], depth, status, node["splitting_dimension"],
                node["dimension_definition"], node["semantic_rank"],
                json.dumps(design) if design else None,
            )).fetchone()
            node_id = row["id"]
            node_ids_by_path[node_path] = node_id
            node_count += 1
            if not node["children"]:
                leaf_count += 1
                leaf_paths.add(node_path)
            for child in node["children"]:
                insert_node(child, node_id, depth + 1, node_path)
            return node_id

        root_id = insert_node(supplied["root"])
        conn.execute("UPDATE taxonomy_nodes SET tool_count=%s WHERE id=%s", (eligible_tool_count, root_id))
        conn.execute("""
          INSERT INTO node_memberships(version_id,node_id,tool_id)
          SELECT %s,%s,t.id FROM tools t
          WHERE NOT EXISTS(
            SELECT 1 FROM taxonomy_data_quality_buffer q
            WHERE q.version_id=%s AND q.tool_id=t.id
          )
        """, (version, root_id, version))
        if _member_count(conn, root_id) != eligible_tool_count:
            raise RuntimeError("Classifier-only root membership snapshot is incomplete")
        reuse_summary = {
            "reused_tools": 0,
            "reused_assignments": 0,
            "seed_records": 0,
            "rejected_seed_records": 0,
        }
        if reuse_assignments_path:
            reuse_summary = _restore_reusable_assignments(
                conn,
                version,
                root_id,
                reuse_assignments_path,
                node_ids_by_path,
                leaf_paths,
            )
        _enqueue(conn, version, root_id, "control", {"classifier_only": True}, f"control:{root_id}")
        audit(conn, version, root_id, "orchestrator", "classifier_only_run_created", {
            "tool_count": eligible_tool_count,
            "database_tool_count": database_tool_count,
            "taxonomy_nodes": node_count,
            "taxonomy_leaves": leaf_count,
            "taxonomy_source": supplied["source"],
            "designer_enabled": False,
            "initial_refiner_enabled": False,
            "taxonomy_fingerprint": target_fingerprint,
            **reuse_summary,
        })
        conn.commit()
    return {
        "version_id": str(version),
        "name": name,
        "mode": "classifier_only",
        "database_tools": database_tool_count,
        "eligible_tools": eligible_tool_count,
        "taxonomy_nodes": node_count,
        "taxonomy_leaves": leaf_count,
        "taxonomy_source": supplied["source"],
        "taxonomy_fingerprint": target_fingerprint,
        **reuse_summary,
    }


def _restore_reusable_assignments(conn, version_id, root_id,
                                  reuse_assignments_path: str,
                                  node_ids_by_path: dict[tuple[str, ...], object],
                                  leaf_paths: set[tuple[str, ...]],
                                  batch_size: int = 1_000) -> dict:
    """Restore exact-content, resolved root-to-leaf paths into a new run."""
    counters = {
        "reused_tools": 0,
        "reused_assignments": 0,
        "seed_records": 0,
        "rejected_seed_records": 0,
    }
    seen: set[str] = set()
    batch: list[dict] = []

    def flush(records: list[dict]) -> None:
        if not records:
            return
        ids = [str(record.get("tool_id") or "") for record in records]
        rows = conn.execute("""
          SELECT t.id,t.content_hash FROM tools t
          JOIN node_memberships m ON m.tool_id=t.id AND m.node_id=%s
          WHERE t.id=ANY(%s)
        """, (root_id, ids)).fetchall()
        available = {str(row["id"]): str(row["content_hash"]) for row in rows}
        assignment_rows = []
        for record in records:
            counters["seed_records"] += 1
            tool_id = str(record.get("tool_id") or "")
            content_hash = str(record.get("content_hash") or "")
            raw_path = record.get("category_path")
            node_path = tuple(str(item) for item in raw_path) if isinstance(raw_path, list) else ()
            if (
                not tool_id
                or tool_id in seen
                or not content_hash
                or available.get(tool_id) != content_hash
                or node_path not in leaf_paths
            ):
                counters["rejected_seed_records"] += 1
                continue
            tool_assignments = []
            for index in range(len(node_path) - 1):
                parent_path = node_path[:index + 1]
                parent_id = node_ids_by_path.get(parent_path)
                if parent_id is None:
                    break
                tool_assignments.append((
                    version_id,
                    parent_id,
                    tool_id,
                    node_path[index + 1],
                    1.0,
                    "verified_reuse",
                ))
            else:
                seen.add(tool_id)
                assignment_rows.extend(tool_assignments)
                counters["reused_tools"] += 1
                counters["reused_assignments"] += len(node_path) - 1
                continue
            counters["rejected_seed_records"] += 1
        if assignment_rows:
            with conn.cursor() as cursor:
                cursor.executemany("""
                  INSERT INTO assignments(
                    version_id,parent_node_id,tool_id,category_key,confidence,source,reason
                  ) VALUES(%s,%s,%s,%s,%s,%s,NULL)
                  ON CONFLICT(parent_node_id,tool_id) DO NOTHING
                """, assignment_rows)

    for _, record in iter_seed_assignments(reuse_assignments_path):
        batch.append(record)
        if len(batch) >= batch_size:
            flush(batch)
            batch = []
    flush(batch)
    return counters


def _run_mode(conn, version_id, taxonomy_cache: ClassifierTaxonomyCache | None = None) -> str:
    if taxonomy_cache is not None:
        return taxonomy_cache.run_mode(conn, version_id)
    row = conn.execute(
        "SELECT config->>'run_mode' AS mode FROM taxonomy_versions WHERE id=%s",
        (version_id,),
    ).fetchone()
    return str(row["mode"] or "build") if row else "build"


def _buffer_semantically_invalid_tools(conn, version_id, batch_size: int = 10_000) -> int:
    """Recheck existing database rows in bounded batches before snapshotting a run."""
    rejected_count = 0
    last_id = ""
    while True:
        rows = conn.execute("""
          SELECT id,function_signature,description FROM tools
          WHERE id>%s ORDER BY id LIMIT %s
        """, (last_id, batch_size)).fetchall()
        if not rows:
            break
        last_id = str(rows[-1]["id"])
        rejected = []
        for row in rows:
            reason = semantic_quality_reason(row["function_signature"], row["description"])
            if reason:
                rejected.append((version_id, row["id"], reason))
        if rejected:
            with conn.cursor() as cursor:
                cursor.executemany("""
                  INSERT INTO taxonomy_data_quality_buffer(version_id,tool_id,reason)
                  VALUES(%s,%s,%s)
                  ON CONFLICT(version_id,tool_id) DO UPDATE SET reason=excluded.reason
                """, rejected)
            rejected_count += len(rejected)
    return rejected_count


def enqueue_embedding_jobs(settings: Settings, version_id: str | None = None) -> int:
    """Create resumable embedding batches and associate them with a run when available."""
    created = 0
    with connect() as reader, connect() as writer:
        with reader.cursor(name="embedding_job_source") as cursor:
            if version_id:
                # A verified reused leaf path needs neither routing nor an LLM
                # classification call. Do not generate a redundant embedding.
                cursor.execute("""
                  SELECT DISTINCT t.id,t.content_hash FROM tools t
                  JOIN node_memberships m ON m.tool_id=t.id
                  JOIN taxonomy_nodes root ON root.id=m.node_id AND root.parent_id IS NULL
                  WHERE root.version_id=%s AND t.embedding IS NULL
                    AND NOT EXISTS(
                      SELECT 1 FROM assignments a
                      WHERE a.version_id=%s AND a.tool_id=t.id
                        AND a.source='verified_reuse'
                    )
                  ORDER BY t.id
                """, (version_id, version_id))
            else:
                cursor.execute("SELECT id,content_hash FROM tools WHERE embedding IS NULL ORDER BY id")
            while True:
                batch = cursor.fetchmany(settings.embedding_batch_size)
                if not batch:
                    break
                ids = [row["id"] for row in batch]
                digest = hashlib.sha256("|".join(f"{row['id']}:{row['content_hash']}" for row in batch).encode()).hexdigest()[:24]
                created += int(_enqueue(writer, version_id, None, "embed", {"tool_ids": ids}, f"embed:{digest}"))
        writer.commit()
    return created


def enqueue_reuse_embedding_jobs(settings: Settings, version_id: str) -> int:
    """Embed verified seed tools without changing their final assignments."""
    created = 0
    with connect() as reader, connect() as writer:
        with reader.cursor(name="reuse_embedding_job_source") as cursor:
            cursor.execute("""
              SELECT DISTINCT t.id,t.content_hash FROM tools t
              JOIN assignments a ON a.tool_id=t.id
              WHERE a.version_id=%s AND a.source='verified_reuse'
                AND t.embedding IS NULL
              ORDER BY t.id
            """, (version_id,))
            while True:
                batch = cursor.fetchmany(settings.embedding_batch_size)
                if not batch:
                    break
                ids = [row["id"] for row in batch]
                digest = hashlib.sha256(
                    "|".join(f"{row['id']}:{row['content_hash']}" for row in batch).encode()
                ).hexdigest()[:24]
                created += int(_enqueue(
                    writer, version_id, None, "embed",
                    {"tool_ids": ids, "purpose": "verified_reuse_prototype_seed"},
                    f"embed-reuse:{digest}",
                ))
        _enqueue(
            writer, version_id, None, "prototype",
            {"source": "verified_reuse"},
            f"prototype-refresh:{version_id}:verified-reuse",
        )
        writer.commit()
    return created


def run_worker(types: list[str], settings: Settings, once: bool = False,
               ready_control: bool = False) -> int:
    worker = os.environ.get("WORKER_ID") or f"worker-{uuid.uuid4().hex[:8]}"
    llm = LLM(
        settings.api_base_url, settings.model, settings.embedding_model,
        settings.classifier_only_batch_api,
        settings.batch_poll_seconds,
        settings.batch_timeout_seconds,
    )
    agents = TaxonomyAgents.from_llm(llm)
    taxonomy_cache = ClassifierTaxonomyCache(settings.classifier_taxonomy_cache_nodes)
    handled = 0
    while True:
        with connect() as conn:
            job = (
                claim_ready_control_job(conn, worker, settings.job_lease_seconds)
                if ready_control
                else claim_job(conn, worker, types, settings.job_lease_seconds)
            )
        if not job:
            if once:
                return handled
            time.sleep(2)
            continue
        handled += _execute_claimed_job(
            job, agents, llm, settings, raise_errors=once, taxonomy_cache=taxonomy_cache
        )
        if once:
            return handled


def run_claimed_job(job: dict, settings: Settings, raise_errors: bool = True) -> int:
    """Execute a job already leased by the dynamic control supervisor."""
    llm = LLM(
        settings.api_base_url, settings.model, settings.embedding_model,
        settings.classifier_only_batch_api,
        settings.batch_poll_seconds,
        settings.batch_timeout_seconds,
    )
    agents = TaxonomyAgents.from_llm(llm)
    return _execute_claimed_job(
        job, agents, llm, settings, raise_errors,
        taxonomy_cache=ClassifierTaxonomyCache(settings.classifier_taxonomy_cache_nodes),
    )


def _execute_claimed_job(job: dict, agents: TaxonomyAgents, llm: LLM,
                         settings: Settings, raise_errors: bool,
                         taxonomy_cache: ClassifierTaxonomyCache | None = None) -> int:
    heartbeat_stop = threading.Event()
    heartbeat = threading.Thread(
        target=_job_lease_heartbeat,
        args=(job, settings, heartbeat_stop),
        name=f"lease-{job.get('id')}",
        daemon=True,
    )
    heartbeat.start()
    try:
        with connect() as conn:
            if job["type"] == "control":
                _control(conn, job, agents, settings)
            elif job["type"] == "classify":
                _classify(conn, job, agents, settings, taxonomy_cache)
            elif job["type"] == "materialize":
                _materialize(conn, job, agents, settings)
            elif job["type"] == "recover":
                _recover_parent_routes(conn, job, agents, settings)
            elif job["type"] == "repair":
                _repair_classifier_only_reviews(conn, job, agents, settings)
            elif job["type"] == "align":
                _align(conn, job, agents, settings)
            elif job["type"] == "embed":
                _embed(conn, job, llm)
            elif job["type"] == "prototype":
                _refresh_verified_reuse_prototypes(conn, job, settings)
            elif job["type"] == "direct_leaf":
                # Imported lazily to keep the optional accelerated data plane
                # independent from the ordinary BFS control plane.
                from .direct_leaf_vector_router import route_direct_leaf_job
                route_direct_leaf_job(conn, job, settings)
            else:
                raise ValueError(f"unknown job type: {job['type']}")
            record_usage(
                conn,
                llm.drain_usage(),
                job.get("version_id"),
                job.get("node_id"),
                job["id"],
                settings,
            )
            conn.commit()
        with connect() as conn:
            finish_job(conn, job["id"])
        _after_job(job, settings)
        return 1
    except JobDeferred as exc:
        with connect() as conn:
            record_usage(
                conn,
                llm.drain_usage(),
                job.get("version_id"),
                job.get("node_id"),
                job["id"],
                settings,
            )
            defer_job(conn, job["id"], exc.seconds, str(exc))
        return 0
    except Exception as exc:
        with connect() as conn:
            record_usage(
                conn,
                llm.drain_usage(),
                job.get("version_id"),
                job.get("node_id"),
                job["id"],
                settings,
            )
            status = fail_job(conn, job["id"], str(exc))
            if status == "failed" and job.get("version_id"):
                conn.execute(
                    "UPDATE taxonomy_versions SET status='failed' "
                    "WHERE id=%s AND status NOT IN ('completed','failed')",
                    (job["version_id"],),
                )
                conn.commit()
        if raise_errors:
            raise
        return 0
    finally:
        heartbeat_stop.set()
        heartbeat.join(timeout=1)


def _job_lease_heartbeat(job: dict, settings: Settings, stop: threading.Event) -> None:
    """Prevent a live Batch API job from becoming claimable a second time."""
    interval = max(5.0, min(300.0, settings.job_lease_seconds / 3))
    while not stop.wait(interval):
        try:
            _renew_job_lease(job, settings)
        except Exception:
            continue


def _enqueue(conn, version_id, node_id, job_type: str, payload: dict, batch_key: str) -> bool:
    cursor = conn.execute("""
      INSERT INTO jobs(version_id,node_id,type,payload,batch_key) VALUES(%s,%s,%s,%s::jsonb,%s)
      ON CONFLICT(batch_key) WHERE batch_key IS NOT NULL DO NOTHING
    """, (version_id, node_id, job_type, json.dumps(payload), batch_key))
    return cursor.rowcount == 1


def _renew_job_lease(job: dict, settings: Settings) -> None:
    """Keep an intentionally long review-repair job from being claimed twice."""
    if not job.get("id") or not job.get("leased_by"):
        return
    with connect() as heartbeat:
        heartbeat.execute("""
          UPDATE jobs SET lease_until=now()+(%s||' seconds')::interval,updated_at=now()
          WHERE id=%s AND status='running' AND leased_by=%s
        """, (settings.job_lease_seconds, job["id"], job["leased_by"]))
        heartbeat.commit()


def _member_count(conn, node_id) -> int:
    return int(conn.execute("SELECT count(*) AS n FROM node_memberships WHERE node_id=%s", (node_id,)).fetchone()["n"])


def _tools(conn, node_id, limit=None) -> list[dict]:
    sql = """
      SELECT t.id,t.function_signature,t.description
      FROM node_memberships m JOIN tools t ON t.id=m.tool_id
      WHERE m.node_id=%s ORDER BY md5(t.content_hash || t.id)
    """
    params = [node_id]
    if limit:
        sql += " LIMIT %s"
        params.append(limit)
    return [dict(row) for row in conn.execute(sql, params).fetchall()]


def _disjoint_design_and_pilot_samples(tools: list[dict], designer_size: int,
                                       pilot_size: int) -> tuple[list[dict], list[dict]]:
    """Split one deterministic draw without leaking pilot evidence to Designer."""
    if len(tools) >= designer_size + pilot_size:
        designer_count = designer_size
    elif len(tools) < 2:
        designer_count = len(tools)
    else:
        share = designer_size / max(1, designer_size + pilot_size)
        designer_count = min(designer_size, max(1, round(len(tools) * share)))
        designer_count = min(designer_count, len(tools) - 1)
    return tools[:designer_count], tools[designer_count:designer_count + pilot_size]


def _fixed_design_for_node(node, settings: Settings) -> dict | None:
    fixed = load_fixed_taxonomy(settings.fixed_taxonomy_path)
    if int(node["depth"]) == 0:
        return fixed["root_design"]
    if int(node["depth"]) == 1:
        if str(node["category_key"]) in set(fixed.get("dynamic_layer_two_parents") or []):
            return None
        design = fixed["layer_two_designs"].get(str(node["category_key"]))
        if design is None:
            raise ValueError(f"No fixed R1 design for R0 category {node['category_key']!r}")
        return design
    return None


def _is_dynamic_unmapped_node(node, settings: Settings) -> bool:
    fixed = load_fixed_taxonomy(settings.fixed_taxonomy_path)
    return (
        int(node["depth"]) == 1
        and str(node["category_key"]) in set(fixed.get("dynamic_layer_two_parents") or [])
    )


def _ancestor_dimensions(conn, node_id) -> list[dict]:
    rows = conn.execute("""
      WITH RECURSIVE path AS (
        SELECT id,parent_id,depth,splitting_dimension,dimension_definition
        FROM taxonomy_nodes WHERE id=%s
        UNION ALL
        SELECT n.id,n.parent_id,n.depth,n.splitting_dimension,n.dimension_definition
        FROM taxonomy_nodes n JOIN path p ON p.parent_id=n.id
      )
      SELECT splitting_dimension AS dimension_name,
        dimension_definition,depth
      FROM path
      WHERE id<>%s AND splitting_dimension IS NOT NULL
      ORDER BY depth
    """, (node_id, node_id)).fetchall()
    return [dict(row) for row in rows]


def _propose_dynamic_design(agents: TaxonomyAgents, node, sample: list[dict], maximum,
                            ancestor_dimensions: list[dict], dynamic_unmapped: bool,
                            fixed_domains: list[dict],
                            initial_feedback: list[str] | None = None,
                            leaf_assessment: dict | None = None) -> dict:
    feedback = list(initial_feedback or [])
    for _attempt in range(3):
        if dynamic_unmapped:
            candidate = agents.designer.design_unmapped_domains(
                node, sample, fixed_domains, feedback
            )
        else:
            candidate = agents.designer.design(
                node, sample, maximum, ancestor_dimensions, feedback
            )
        try:
            validate_design(candidate, maximum)
            if candidate.get("terminal") is not True:
                validate_atomic_category_names(candidate)
                if dynamic_unmapped:
                    validate_unmapped_domain_design(candidate)
                else:
                    complete_leaf_grounded_refinement_definition(
                        candidate, ancestor_dimensions, leaf_assessment
                    )
                    validate_dimension_progression(candidate, ancestor_dimensions)
            return candidate
        except ValueError as exc:
            feedback.append(str(exc))
    raise ValueError("Designer could not produce a clear non-repeating dimension: " + "; ".join(feedback))


def _assess_candidate_leaf(agents: TaxonomyAgents, node, tools: list[dict]) -> dict:
    """Obtain a schema-valid, conservative functional-substitutability decision."""
    if len(tools) <= 1:
        return {
            "interchangeable": True,
            "rationale": "A singleton node is interchangeable by definition.",
            "incompatible_pairs": [],
            "suggested_dimension": None,
        }
    feedback = []
    for _attempt in range(3):
        try:
            return agents.leaf_interchangeability_validator.validate(
                node, tools, feedback
            )
        except ValueError as exc:
            feedback.append(str(exc))
    raise ValueError(
        "Leaf Interchangeability Validator failed schema validation: "
        + "; ".join(feedback)
    )


def _refine_fixed_r1_design(agents: TaxonomyAgents, design: dict, pilot: list[dict],
                            settings: Settings, population_size: int) -> tuple[dict, list[dict]]:
    revision_events = []
    for revision in range(settings.max_refinements + 1):
        assigned, triggered = _classify_pilot(
            agents, design, pilot, settings, population_size=population_size
        )
        failures = _failure_evidence(assigned, pilot, settings)
        failure_rate = len(failures) / max(1, len(assigned))
        event = {"revision": revision, "failure_rate": failure_rate, "early_stop": triggered}
        revision_events.append(event)
        if not triggered or revision >= settings.max_refinements:
            break
        candidate = agents.refiner.refine_fixed_r1(design, failures)
        try:
            revised = validate_fixed_r1_refinement(design, candidate)
            event["categories_before"] = len(design["categories"])
            event["categories_after"] = len(revised["categories"])
            event["accepted"] = True
            design = revised
        except ValueError as exc:
            event["accepted"] = False
            event["invalid_refiner_output"] = str(exc)
    return design, revision_events


def _freeze_design(conn, job, node, design: dict, agents: TaxonomyAgents, settings: Settings,
                   audit_agent: str, audit_payload: dict) -> None:
    _store_category_vectors(conn, node["id"], design, agents.llm, job, settings)
    if _run_mode(conn, job["version_id"]) == "classifier_only":
        _refresh_category_prototypes(
            conn, job, node["id"], design, settings,
            assignment_source="verified_reuse",
        )
    conn.execute("""
      UPDATE taxonomy_nodes SET status='frozen',splitting_dimension=%s,
        dimension_definition=%s,design=%s::jsonb WHERE id=%s
    """, (design.get("dimension_name"), design.get("dimension_definition"), json.dumps(design), node["id"]))
    batch_count = 0
    scheduled_tools = 0
    classifier_only = _run_mode(conn, job["version_id"]) == "classifier_only"
    allowed = [str(category["key"]) for category in design["categories"]]
    with connect() as reader:
        with reader.cursor(name=f"node_{str(node['id']).replace('-', '')[:20]}_ids") as cursor:
            if classifier_only:
                cursor.execute("""
                  SELECT m.tool_id FROM node_memberships m
                  WHERE m.node_id=%s
                    AND NOT EXISTS(
                      SELECT 1 FROM assignments a
                      WHERE a.parent_node_id=m.node_id AND a.tool_id=m.tool_id
                        AND a.category_key=ANY(%s) AND a.confidence >= %s
                    )
                  ORDER BY m.tool_id
                """, (node["id"], allowed, settings.low_confidence_threshold))
            else:
                cursor.execute(
                    "SELECT tool_id FROM node_memberships WHERE node_id=%s ORDER BY tool_id",
                    (node["id"],),
                )
            while True:
                rows = cursor.fetchmany(settings.classification_batch_size)
                if not rows:
                    break
                _enqueue(conn, job["version_id"], node["id"], "classify",
                         {"tool_ids": [row["tool_id"] for row in rows]},
                         f"classify:{node['id']}:{batch_count}")
                scheduled_tools += len(rows)
                batch_count += 1
    if batch_count == 0:
        _enqueue(conn, job["version_id"], node["id"], "materialize", {}, f"materialize:{node['id']}")
    audit(conn, job["version_id"], node["id"], audit_agent, "node_frozen", {
        "categories": len(design["categories"]),
        "batches": batch_count,
        "scheduled_tools": scheduled_tools,
        "preassigned_tools": max(0, int(node["tool_count"]) - scheduled_tools),
        **audit_payload,
    })


def _control(conn, job, agents: TaxonomyAgents, settings: Settings) -> None:
    node = conn.execute("SELECT * FROM taxonomy_nodes WHERE id=%s", (job["node_id"],)).fetchone()
    if not node or node["status"] in {"completed", "terminal", "frozen"}:
        return
    if _run_mode(conn, job["version_id"]) == "classifier_only":
        children = int(conn.execute(
            "SELECT count(*) AS n FROM taxonomy_nodes WHERE parent_id=%s",
            (node["id"],),
        ).fetchone()["n"])
        if not children:
            conn.execute("UPDATE taxonomy_nodes SET status='terminal' WHERE id=%s", (node["id"],))
            return
        if not node.get("design"):
            raise ValueError("Supplied internal taxonomy node has no classifier design")
        validate_design(node["design"], None, allow_terminal=False)
        _freeze_design(conn, job, node, node["design"], agents, settings, "classifier_only", {
            "designer_called": False,
            "refiner_called": False,
            "mece_called": False,
            "taxonomy_frozen": True,
        })
        return
    fixed_design = _fixed_design_for_node(node, settings)
    if fixed_design is not None:
        validate_design(fixed_design, None, allow_terminal=False)
        conn.execute("UPDATE taxonomy_nodes SET status='designing' WHERE id=%s", (node["id"],))
        if fixed_design["fixed_rank"] == "R1":
            # Do not hold a database transaction open across pilot/refiner API calls.
            conn.commit()
            pilot = _tools(conn, node["id"], settings.pilot_sample_size(node["depth"]))
            fixed_design, revision_events = _refine_fixed_r1_design(
                agents, fixed_design, pilot, settings, int(node["tool_count"])
            )
            _freeze_design(conn, job, node, fixed_design, agents, settings, "fixed_taxonomy", {
                "fixed_rank": "R1",
                "source": fixed_design["fixed_source"],
                "designer_called": False,
                "refiner_called": any(event.get("accepted") for event in revision_events),
                "mece_called": False,
                "allowed_refiner_actions": ["add_category", "modify_definition"],
                "pilot_revisions": revision_events,
            })
            return
        _freeze_design(conn, job, node, fixed_design, agents, settings, "fixed_taxonomy", {
            "fixed_rank": fixed_design["fixed_rank"],
            "source": fixed_design["fixed_source"],
            "designer_called": False,
            "refiner_called": False,
            "mece_called": False,
        })
        return
    dynamic_unmapped = _is_dynamic_unmapped_node(node, settings)
    too_small = node["tool_count"] < settings.min_tools_to_split
    reached_configured_depth = (
        settings.max_depth is not None and node["depth"] >= settings.max_depth
    )
    if node["tool_count"] <= 1:
        conn.execute("UPDATE taxonomy_nodes SET status='terminal' WHERE id=%s", (node["id"],))
        audit(conn, job["version_id"], node["id"], "orchestrator", "terminal", {
            "reason": "singleton", "interchangeable": True,
        })
        return

    # Leaf-validation feedback must know the full path before the Designer is
    # called. Otherwise a suggested fine-grained axis can accidentally look
    # like an unexplained rename of an ancestor dimension. Singletons return
    # above, avoiding an unnecessary recursive path query for terminal leaves.
    ancestor_dimensions = _ancestor_dimensions(conn, node["id"])
    leaf_assessment = None
    designer_feedback: list[str] = list(
        (job.get("payload") or {}).get("revision_feedback") or []
    )
    if settings.enforce_interchangeable_leaves and (too_small or reached_configured_depth):
        leaf_tools = _tools(conn, node["id"], settings.leaf_validation_sample_size)
        conn.commit()
        leaf_assessment = _assess_candidate_leaf(agents, node, leaf_tools)
        audit(conn, job["version_id"], node["id"], "leaf_validator", "candidate_leaf_checked", {
            **leaf_assessment,
            "sample_size": len(leaf_tools),
            "trigger": "configured_depth_limit" if reached_configured_depth else "below_split_threshold",
        })
        if leaf_assessment["interchangeable"]:
            conn.execute("UPDATE taxonomy_nodes SET status='terminal' WHERE id=%s", (node["id"],))
            audit(conn, job["version_id"], node["id"], "orchestrator", "terminal", {
                "reason": "validated_interchangeable_leaf",
                "sample_size": len(leaf_tools),
                "rationale": leaf_assessment["rationale"],
            })
            return
        if reached_configured_depth:
            raise ValueError(
                "Configured max_depth would force a non-interchangeable leaf: "
                + str(leaf_assessment["rationale"])
            )
        designer_feedback.append(
            "Do not mark this node terminal. The independent leaf validator found "
            f"non-interchangeable tools: {leaf_assessment['rationale']}. "
            + single_axis_split_guidance(
                str(leaf_assessment["suggested_dimension"]), ancestor_dimensions
            )
        )
    elif not settings.enforce_interchangeable_leaves and (too_small or reached_configured_depth):
        conn.execute("UPDATE taxonomy_nodes SET status='terminal' WHERE id=%s", (node["id"],))
        reason = "size" if too_small else "configured_depth_limit"
        audit(conn, job["version_id"], node["id"], "orchestrator", "terminal", {"reason": reason})
        return

    conn.execute("UPDATE taxonomy_nodes SET status='designing' WHERE id=%s", (node["id"],))
    conn.commit()
    maximum = settings.root_max_categories if node["depth"] == 0 else None
    designer_size = settings.designer_sample_size(node["depth"])
    pilot_size = settings.pilot_sample_size(node["depth"])
    sample_limit = max(
        designer_size + pilot_size,
        settings.leaf_validation_sample_size if settings.enforce_interchangeable_leaves else 0,
    )
    sampled_tools = _tools(conn, node["id"], sample_limit)
    designer_sample, pilot = _disjoint_design_and_pilot_samples(
        sampled_tools, designer_size, pilot_size
    )
    fixed_domains = []
    if dynamic_unmapped:
        fixed_domains = [
            {"name": category["name"], "definition": category["definition"]}
            for category in load_fixed_taxonomy(settings.fixed_taxonomy_path)["root_design"]["categories"]
            if str(category["key"]) != str(node["category_key"])
        ]
    design = _propose_dynamic_design(
        agents, node, designer_sample, maximum, ancestor_dimensions,
        dynamic_unmapped, fixed_domains, designer_feedback, leaf_assessment,
    )
    if design.get("terminal") is True:
        if not settings.enforce_interchangeable_leaves:
            conn.execute("UPDATE taxonomy_nodes SET status='terminal' WHERE id=%s", (node["id"],))
            audit(conn, job["version_id"], node["id"], "designer", "terminal", {"reason": "semantic_terminal"})
            return
        leaf_tools = sampled_tools[:settings.leaf_validation_sample_size]
        if leaf_assessment is None:
            leaf_assessment = _assess_candidate_leaf(agents, node, leaf_tools)
            audit(conn, job["version_id"], node["id"], "leaf_validator", "candidate_leaf_checked", {
                **leaf_assessment,
                "sample_size": len(leaf_tools),
                "trigger": "designer_terminal",
            })
        if leaf_assessment["interchangeable"]:
            conn.execute("UPDATE taxonomy_nodes SET status='terminal' WHERE id=%s", (node["id"],))
            audit(conn, job["version_id"], node["id"], "designer", "terminal", {
                "reason": "validated_interchangeable_leaf",
                "sample_size": len(leaf_tools),
                "rationale": leaf_assessment["rationale"],
            })
            return
        retry_feedback = [
            *designer_feedback,
            "Your terminal decision was rejected by the independent leaf validator: "
            f"{leaf_assessment['rationale']}. "
            + single_axis_split_guidance(
                str(leaf_assessment["suggested_dimension"]), ancestor_dimensions
            ),
        ]
        design = _propose_dynamic_design(
            agents, node, designer_sample, maximum, ancestor_dimensions,
            dynamic_unmapped, fixed_domains, retry_feedback, leaf_assessment,
        )
        if design.get("terminal") is True:
            raise ValueError(
                "Designer repeatedly marked a non-interchangeable node terminal"
            )
    validate_atomic_category_names(design)
    if dynamic_unmapped:
        validate_unmapped_domain_design(design)

    assigned: list[dict] = []
    revision_events = []
    for revision in range(settings.max_refinements + 1):
        assigned, triggered = _classify_pilot(
            agents, design, pilot, settings, population_size=int(node["tool_count"])
        )
        failures = _failure_evidence(assigned, pilot, settings)
        failure_rate = len(failures) / max(1, len(assigned))
        revision_events.append({"revision": revision, "failure_rate": failure_rate, "early_stop": triggered})
        if not triggered or revision >= settings.max_refinements:
            break
        candidate = agents.refiner.refine(design, failures, maximum)
        try:
            validate_design(candidate, maximum, allow_terminal=False)
            validate_atomic_category_names(candidate)
            if dynamic_unmapped:
                validate_unmapped_domain_design(candidate)
            else:
                validate_dimension_progression(candidate, ancestor_dimensions)
            design = candidate
        except ValueError as exc:
            revision_events[-1]["invalid_refiner_output"] = str(exc)

    examples = _mece_examples(design, assigned, pilot)
    checked = agents.mece_validator.validate(design, examples, maximum)
    candidate = checked.get("design")
    if isinstance(candidate, dict):
        try:
            validate_design(candidate, maximum, allow_terminal=False)
            validate_atomic_category_names(candidate)
            if dynamic_unmapped:
                validate_unmapped_domain_design(candidate)
            else:
                validate_dimension_progression(candidate, ancestor_dimensions)
            design = candidate
        except ValueError as exc:
            revision_events.append({"invalid_mece_repair": str(exc)})

    _freeze_design(conn, job, node, design, agents, settings, "control", {
        "pilot_revisions": revision_events,
        "mece_valid": bool(checked.get("valid")),
        "mece_issues": checked.get("issues") or [],
    })


def _classify_pilot(agents: TaxonomyAgents, design: dict, pilot: list[dict], settings: Settings,
                    population_size: int | None = None) -> tuple[list[dict], bool]:
    assigned: list[dict] = []
    allowed = {str(category["key"]) for category in design["categories"]}
    minimum = min(len(pilot), max(90, settings.classification_batch_size))
    for start in range(0, len(pilot), settings.classification_batch_size):
        batch = pilot[start:start + settings.classification_batch_size]
        result = _classify_tools_with_retries(agents, design, batch, allowed, settings)
        assigned.extend(result)
        failures = sum(_is_failure(item, settings) for item in assigned)
        if len(assigned) >= minimum:
            rate = failures / len(assigned)
            boundary = settings.diagnostic_rate_threshold + 1.96 * math.sqrt(
                settings.diagnostic_rate_threshold * (1 - settings.diagnostic_rate_threshold) / len(assigned)
            )
            estimated = rate * max(len(assigned), population_size or len(pilot))
            if rate > boundary or estimated > settings.pilot_estimated_failure_limit:
                return assigned, True
    failures = sum(_is_failure(item, settings) for item in assigned)
    final_rate = failures / max(1, len(assigned))
    estimated = final_rate * max(len(assigned), population_size or len(pilot))
    return assigned, (
        final_rate > settings.diagnostic_rate_threshold
        or estimated > settings.pilot_estimated_failure_limit
    )


def _is_failure(item: dict, settings: Settings) -> bool:
    return (
        item.get("category_key") is None
        or float(item.get("confidence", 0)) < settings.low_confidence_threshold
    )


def _sanitize_assignments(items: list[dict], allowed: set[str]) -> None:
    for item in items:
        category = item.get("category_key")
        if category is not None and category not in allowed:
            item["category_key"] = None
            item["confidence"] = 0.0
            item["reason"] = "invalid_category_key"
        elif category is None:
            item.setdefault("reason", "no_applicable_category")
        else:
            item["reason"] = None


def _prefer_assignment(current: dict, candidate: dict, settings: Settings) -> dict:
    """Keep a valid or higher-confidence retry without replacing it with a worse null."""
    current_valid = current.get("category_key") is not None
    candidate_valid = candidate.get("category_key") is not None
    if candidate_valid and not current_valid:
        return candidate
    if current_valid and not candidate_valid:
        return current
    if float(candidate.get("confidence", 0)) > float(current.get("confidence", 0)):
        return candidate
    # A semantic null is more informative than an omitted or malformed output.
    if not current_valid and current.get("reason") in {"llm_output_missing", "invalid_category_key"}:
        if candidate.get("reason") == "no_applicable_category":
            return candidate
    return current


def _classify_tools_with_retries(agents: TaxonomyAgents, design: dict, tools: list[dict],
                                 allowed: set[str], settings: Settings) -> list[dict]:
    if not tools:
        return []
    result = agents.classifier.classify(design, tools)
    _sanitize_assignments(result, allowed)
    for item in result:
        item.setdefault("source", "llm")
    tools_by_id = {str(tool["id"]): tool for tool in tools}
    by_id = {str(item["tool_id"]): item for item in result}
    retry_count = (
        settings.classifier_only_retry_count
        if design.get("classifier_only") else settings.classifier_retry_count
    )
    for attempt in range(1, retry_count + 1):
        retry_tools = [
            tools_by_id[tool_id] for tool_id, item in by_id.items()
            if tool_id in tools_by_id and _is_failure(item, settings)
        ]
        if not retry_tools:
            break
        for start in range(0, len(retry_tools), settings.classifier_retry_batch_size):
            batch = retry_tools[start:start + settings.classifier_retry_batch_size]
            retried = agents.classifier.classify(design, batch)
            _sanitize_assignments(retried, allowed)
            for candidate in retried:
                candidate["source"] = f"llm_retry_{attempt}"
                tool_id = str(candidate["tool_id"])
                by_id[tool_id] = _prefer_assignment(by_id[tool_id], candidate, settings)
    return [by_id[str(tool["id"])] for tool in tools]


def _failure_evidence(assigned: list[dict], tools: list[dict], settings: Settings) -> list[dict]:
    by_id = {str(tool["id"]): tool for tool in tools}
    result = []
    for item in assigned:
        if item.get("category_key") is None or float(item.get("confidence", 0)) < settings.low_confidence_threshold:
            tool = by_id.get(str(item["tool_id"]))
            if tool:
                result.append({**semantic_tool(tool), **item})
    return result


def _mece_examples(design: dict, assigned: list[dict], tools: list[dict]) -> dict:
    by_id = {str(tool["id"]): tool for tool in tools}
    grouped: dict[str, list[dict]] = {str(category["key"]): [] for category in design["categories"]}
    grouped["unassigned"] = []
    for item in assigned:
        key = item.get("category_key") if item.get("category_key") in grouped else "unassigned"
        if len(grouped[key]) < 10 and str(item["tool_id"]) in by_id:
            grouped[key].append(semantic_tool(by_id[str(item["tool_id"])]))
    return grouped


def _store_category_vectors(conn, node_id, design, llm: LLM, job, settings: Settings) -> None:
    if not settings.router_enabled:
        return
    try:
        conn.execute("DELETE FROM category_vectors WHERE node_id=%s", (node_id,))
        vectors = llm.embed(
            [category_embedding_text(category) for category in design["categories"]],
            "category_embedding",
        )
        if len(vectors) != len(design["categories"]):
            raise RuntimeError("category embedding response count mismatch")
        for category, vector in zip(design["categories"], vectors):
            conn.execute("""
              INSERT INTO category_vectors(node_id,category_key,embedding) VALUES(%s,%s,%s)
              ON CONFLICT(node_id,category_key) DO UPDATE SET embedding=excluded.embedding
            """, (node_id, str(category["key"]), vector))
    except Exception as exc:
        audit(conn, job["version_id"], node_id, "router", "category_embedding_failed", {"error": str(exc)})


def _float32_vector(value) -> np.ndarray:
    """Normalize pgvector and ordinary sequence results into a NumPy vector."""
    if hasattr(value, "to_numpy"):
        value = value.to_numpy()
    elif hasattr(value, "to_list"):
        value = value.to_list()
    return np.asarray(value, dtype=np.float32)


def _normalized_prototype(definition_vector, tool_vectors, weight: float) -> np.ndarray:
    """Blend category semantics with the centroid of confidently assigned tools."""
    definition = _float32_vector(definition_vector)
    tools = np.asarray([_float32_vector(vector) for vector in tool_vectors], dtype=np.float32)
    definition_norm = float(np.linalg.norm(definition))
    if definition_norm == 0 or tools.size == 0:
        return definition
    centroid = tools.mean(axis=0)
    centroid_norm = float(np.linalg.norm(centroid))
    if centroid_norm == 0:
        return definition
    mixed = (1.0 - weight) * (definition / definition_norm) + weight * (centroid / centroid_norm)
    mixed_norm = float(np.linalg.norm(mixed))
    return mixed / mixed_norm if mixed_norm else definition


def _refresh_category_prototypes(conn, job, node_id, design: dict, settings: Settings,
                                 assignment_source: str | None = None) -> int:
    """Improve routing vectors using successful assignments without another API call."""
    if not settings.router_enabled or settings.category_prototype_weight == 0:
        return 0
    allowed = [str(category["key"]) for category in design["categories"]]
    if not allowed:
        return 0
    definitions = {
        str(row["category_key"]): row["embedding"]
        for row in conn.execute(
            "SELECT category_key,embedding FROM category_vectors WHERE node_id=%s",
            (node_id,),
        ).fetchall()
    }
    rows = conn.execute("""
      WITH candidates AS (
        SELECT a.category_key,t.embedding,
          row_number() OVER(
            PARTITION BY a.category_key ORDER BY md5(t.id || %s::text)
          ) AS sample_position
        FROM assignments a JOIN tools t ON t.id=a.tool_id
        WHERE a.parent_node_id=%s AND a.category_key=ANY(%s)
          AND a.confidence >= %s AND t.embedding IS NOT NULL
          AND (%s::text IS NULL OR a.source=%s)
      )
      SELECT category_key,embedding FROM candidates WHERE sample_position <= %s
      ORDER BY category_key,sample_position
    """, (
        node_id,
        node_id,
        allowed,
        settings.low_confidence_threshold,
        assignment_source,
        assignment_source,
        settings.category_prototype_max_tools,
    )).fetchall()
    grouped: dict[str, list] = {}
    for row in rows:
        grouped.setdefault(str(row["category_key"]), []).append(row["embedding"])
    updated = 0
    sample_counts = {}
    for key, vectors in grouped.items():
        definition = definitions.get(key)
        if definition is None:
            continue
        prototype = _normalized_prototype(
            definition,
            vectors,
            settings.category_prototype_weight,
        )
        conn.execute(
            "UPDATE category_vectors SET embedding=%s,created_at=now() WHERE node_id=%s AND category_key=%s",
            (prototype, node_id, key),
        )
        updated += 1
        sample_counts[key] = len(vectors)
    if updated:
        audit(conn, job["version_id"], node_id, "router", "category_prototypes_refreshed", {
            "categories": updated,
            "prototype_weight": settings.category_prototype_weight,
            "tool_samples": sample_counts,
        })
    return updated


def _refresh_verified_reuse_prototypes(conn, job, settings: Settings) -> None:
    """Refresh auxiliary routing vectors after verified seed embeddings finish."""
    outstanding = conn.execute("""
      SELECT count(*) AS n FROM jobs
      WHERE version_id=%s AND type='embed'
        AND payload->>'purpose'='verified_reuse_prototype_seed'
        AND status<>'completed'
    """, (job["version_id"],)).fetchone()["n"]
    if outstanding:
        raise JobDeferred(
            f"waiting for {outstanding} verified-reuse embedding jobs", seconds=30
        )
    nodes = conn.execute("""
      SELECT n.id,n.design FROM taxonomy_nodes n
      WHERE n.version_id=%s AND n.design IS NOT NULL
        AND EXISTS(SELECT 1 FROM category_vectors c WHERE c.node_id=n.id)
    """, (job["version_id"],)).fetchall()
    updated = 0
    for node in nodes:
        updated += _refresh_category_prototypes(
            conn, job, node["id"], dict(node["design"] or {}), settings,
            assignment_source="verified_reuse",
        )
    if nodes:
        audit(conn, job["version_id"], nodes[0]["id"], "router", "verified_reuse_prototypes_refreshed", {
            "nodes": len(nodes), "categories": updated,
        })


def _vector_routes(conn, node_id, tools: list[dict], settings: Settings,
                   taxonomy_cache: ClassifierTaxonomyCache | None = None,
                   version_id=None,
                   force_category_keys: set[str] | None = None) -> tuple[list[dict], list[dict]]:
    """Route tools by category-vector similarity.

    ``force_category_keys`` is used only by a frozen classifier-only taxonomy.
    It represents child branches which still have descendants.  Those
    intermediate decisions are structural routing decisions rather than final
    semantic judgements, so the best cosine match is accepted directly.  A
    possible final (leaf) category continues to require the usual similarity
    and margin thresholds before the LLM fallback is considered.
    """
    if not settings.router_enabled:
        return [], tools
    force_category_keys = force_category_keys or set()
    if taxonomy_cache is not None:
        cached = taxonomy_cache.category_vectors(conn, version_id, node_id)
        if cached is None:
            return [], tools
        category_keys, category_matrix = cached
        routed = []
        for tool in tools:
            embedding = tool.get("embedding")
            if embedding is None:
                continue
            vector = _float32_vector(embedding)
            if vector.ndim != 1 or vector.shape[0] != category_matrix.shape[1]:
                continue
            vector = vector / max(float(np.linalg.norm(vector)), 1e-12)
            similarities = category_matrix @ vector
            ranking = sorted(
                range(len(category_keys)),
                key=lambda index: (-float(similarities[index]), category_keys[index]),
            )
            if len(ranking) < 2:
                continue
            first, second = ranking[:2]
            top, runner_up = float(similarities[first]), float(similarities[second])
            forced = category_keys[first] in force_category_keys
            if forced or (
                top >= settings.router_min_similarity
                and top - runner_up >= settings.router_min_margin
            ):
                routed.append(_vector_assignment(
                    str(tool["id"]), category_keys[first], top, runner_up, settings,
                    forced=forced,
                ))
        routed_ids = {item["tool_id"] for item in routed}
        return routed, [tool for tool in tools if str(tool["id"]) not in routed_ids]
    category_count = conn.execute(
        "SELECT count(*) AS n FROM category_vectors WHERE node_id=%s", (node_id,)
    ).fetchone()["n"]
    if category_count < 2:
        return [], tools
    ids = [str(tool["id"]) for tool in tools]
    scores = conn.execute("""
      WITH scored AS (
        SELECT t.id AS tool_id,c.category_key,1-(t.embedding <=> c.embedding) AS similarity
        FROM tools t CROSS JOIN category_vectors c
        WHERE t.id=ANY(%s) AND t.embedding IS NOT NULL AND c.node_id=%s
      ), ranked AS (
        SELECT *,row_number() OVER(PARTITION BY tool_id ORDER BY similarity DESC,category_key) AS position
        FROM scored
      )
      SELECT tool_id,
        max(category_key) FILTER(WHERE position=1) AS top_category,
        max(similarity) FILTER(WHERE position=1) AS top_score,
        max(similarity) FILTER(WHERE position=2) AS second_score
      FROM ranked WHERE position<=2 GROUP BY tool_id
    """, (ids, node_id)).fetchall()
    routed = []
    for row in scores:
        top, second = float(row["top_score"]), float(row["second_score"])
        forced = str(row["top_category"]) in force_category_keys
        if forced or (
            top >= settings.router_min_similarity
            and top - second >= settings.router_min_margin
        ):
            routed.append(_vector_assignment(
                str(row["tool_id"]), row["top_category"], top, second, settings,
                forced=forced,
            ))
    routed_ids = {item["tool_id"] for item in routed}
    pending = [tool for tool in tools if str(tool["id"]) not in routed_ids]
    return routed, pending


def _vector_assignment(tool_id: str, category_key: str, top: float, runner_up: float,
                       settings: Settings, forced: bool = False) -> dict:
    """Record a threshold-accepted vector route without sending it to review.

    Cosine similarity is not calibrated to the LLM confidence scale.  The raw
    score and separation remain auditable in ``reason``; ``confidence`` records
    that this route passed the configured vector acceptance rule.
    """
    return {
        "tool_id": tool_id,
        "category_key": category_key,
        "confidence": max(settings.low_confidence_threshold, min(1.0, max(0.0, top))),
        "source": "vector",
        "reason": (
            "vector_nonleaf_top1=" + category_key + "; "
            if forced else ""
        ) + f"cosine_similarity={top:.4f}; cosine_margin={top - runner_up:.4f}",
    }


def _nonleaf_child_category_keys(conn, node_id) -> set[str]:
    """Return direct child categories that have another level below them."""
    return {
        str(row["category_key"])
        for row in conn.execute("""
          SELECT child.category_key
          FROM taxonomy_nodes child
          WHERE child.parent_id=%s
            AND EXISTS(SELECT 1 FROM taxonomy_nodes grandchild WHERE grandchild.parent_id=child.id)
        """, (node_id,)).fetchall()
    }


def _classify(conn, job, agents: TaxonomyAgents, settings: Settings,
              taxonomy_cache: ClassifierTaxonomyCache | None = None) -> None:
    if taxonomy_cache is not None:
        design = taxonomy_cache.design(conn, job["version_id"], job["node_id"])
    else:
        node = conn.execute("SELECT design FROM taxonomy_nodes WHERE id=%s", (job["node_id"],)).fetchone()
        if not node or not node["design"]:
            raise ValueError(f"taxonomy node {job['node_id']} has no classifier design")
        design = dict(node["design"])
    ids = [str(value) for value in job["payload"]["tool_ids"]]
    classifier_only = _run_mode(conn, job["version_id"], taxonomy_cache) == "classifier_only"
    allowed = [str(category["key"]) for category in design["categories"]]
    rows = conn.execute("""
      SELECT id,function_signature,description,embedding FROM tools
      WHERE id=ANY(%s)
        AND NOT EXISTS(
          SELECT 1 FROM direct_leaf_routes r
          WHERE r.version_id=%s AND r.tool_id=tools.id
        )
        AND (
          NOT %s OR NOT EXISTS(
            SELECT 1 FROM assignments a
            WHERE a.parent_node_id=%s AND a.tool_id=tools.id
              AND a.category_key=ANY(%s) AND a.confidence >= %s
          )
        )
      ORDER BY array_position(%s::text[],id)
    """, (
        ids, job["version_id"], classifier_only, job["node_id"], allowed,
        settings.low_confidence_threshold, ids,
    )).fetchall()
    tools = [dict(row) for row in rows]
    for tool in tools:
        tool["has_embedding"] = tool.get("embedding") is not None
    if not tools:
        return
    if settings.router_enabled:
        missing = sum(not tool.get("has_embedding") for tool in tools)
        active_embedding = conn.execute(
            "SELECT count(*) AS n FROM jobs WHERE type='embed' AND status IN ('queued','running')"
        ).fetchone()["n"]
        if missing and active_embedding:
            raise JobDeferred(f"waiting for embeddings for {missing}/{len(tools)} tools")
    allowed_set = set(allowed)
    # In classifier-only mode the supplied tree is frozen.  A category with
    # descendants is only an intermediate route, so we always take its top-1
    # cosine match and reserve LLM calls for ambiguous decisions that would
    # terminate at a leaf category.
    nonleaf_categories = (
        _nonleaf_child_category_keys(conn, job["node_id"])
        if classifier_only else set()
    )
    routed, pending = _vector_routes(
        conn, job["node_id"], tools, settings, taxonomy_cache, job["version_id"],
        force_category_keys=nonleaf_categories,
    )
    classified = _classify_tools_with_retries(
        agents, design, pending, allowed_set, settings
    )
    result = routed + classified
    by_id = {str(item["tool_id"]): item for item in result}
    for tool_id in (str(tool["id"]) for tool in tools):
        item = by_id.get(tool_id, {
            "tool_id": tool_id,
            "category_key": None,
            "confidence": 0.0,
            "source": "missing",
            "reason": "input_record_missing",
        })
        conn.execute("""
          INSERT INTO assignments(version_id,parent_node_id,tool_id,category_key,confidence,source,reason)
          VALUES(%s,%s,%s,%s,%s,%s,%s)
          ON CONFLICT(parent_node_id,tool_id) DO UPDATE SET category_key=excluded.category_key,
            confidence=excluded.confidence,source=excluded.source,reason=excluded.reason,created_at=now()
        """, (job["version_id"], job["node_id"], tool_id, item.get("category_key"),
              float(item.get("confidence", 0)), item.get("source", "llm"), item.get("reason")))


def _embed(conn, job, llm: LLM) -> None:
    ids = [str(value) for value in job["payload"]["tool_ids"]]
    rows = conn.execute("""
      SELECT id,function_signature,description FROM tools WHERE id=ANY(%s) AND embedding IS NULL
      ORDER BY array_position(%s::text[],id)
    """, (ids, ids)).fetchall()
    texts = [tool_embedding_text(row) for row in rows]
    vectors = llm.embed(texts, "tool_embedding")
    if len(vectors) != len(rows):
        raise RuntimeError("tool embedding response count mismatch")
    for row, vector in zip(rows, vectors):
        conn.execute("UPDATE tools SET embedding=%s,updated_at=now() WHERE id=%s", (vector, row["id"]))


def _assignment_failure_clause() -> str:
    return "(a.category_key IS NULL OR NOT (a.category_key=ANY(%s)) OR a.confidence < %s)"


def _failure_count(conn, node_id, allowed: set[str], settings: Settings) -> int:
    return int(conn.execute(f"""
      SELECT count(*) AS n FROM assignments a
      WHERE a.parent_node_id=%s AND {_assignment_failure_clause()}
    """, (node_id, list(allowed), settings.low_confidence_threshold)).fetchone()["n"])


def _cluster_failure_representatives(rows: list[dict], limit: int) -> list[dict]:
    """Choose deterministic representatives from embedding clusters of failures."""
    if len(rows) <= limit:
        return rows
    embedded = [(index, row) for index, row in enumerate(rows) if row.get("embedding") is not None]
    if not embedded:
        return rows[:limit]
    indices = [index for index, _ in embedded]
    matrix = np.asarray(
        [_float32_vector(row["embedding"]) for _, row in embedded],
        dtype=np.float32,
    )
    norms = np.linalg.norm(matrix, axis=1, keepdims=True)
    matrix = matrix / np.maximum(norms, 1e-12)
    cluster_count = min(20, limit, max(2, round(math.sqrt(len(matrix)))))
    seeds = np.linspace(0, len(matrix) - 1, cluster_count, dtype=int)
    centers = matrix[seeds].copy()
    labels = np.zeros(len(matrix), dtype=np.int32)
    for _ in range(4):
        labels = np.argmax(matrix @ centers.T, axis=1)
        for cluster in range(cluster_count):
            members = matrix[labels == cluster]
            if len(members):
                center = members.mean(axis=0)
                centers[cluster] = center / max(float(np.linalg.norm(center)), 1e-12)
    ranked: list[list[int]] = []
    for cluster in range(cluster_count):
        member_positions = np.flatnonzero(labels == cluster)
        if not len(member_positions):
            ranked.append([])
            continue
        similarities = matrix[member_positions] @ centers[cluster]
        ranked.append(member_positions[np.argsort(-similarities)].tolist())
    selected_positions = []
    while len(selected_positions) < min(limit, len(matrix)):
        added = False
        for members in ranked:
            if members and len(selected_positions) < limit:
                selected_positions.append(members.pop(0))
                added = True
        if not added:
            break
    selected = [rows[indices[position]] for position in selected_positions]
    if len(selected) < limit:
        selected_ids = {str(row["id"]) for row in selected}
        selected.extend(row for row in rows if str(row["id"]) not in selected_ids)
    return selected[:limit]


def _failure_representatives(conn, node_id, allowed: set[str], settings: Settings) -> list[dict]:
    rows = conn.execute(f"""
      SELECT t.id,t.function_signature,t.description,t.embedding,
        a.category_key,a.confidence,a.reason
      FROM assignments a JOIN tools t ON t.id=a.tool_id
      WHERE a.parent_node_id=%s AND {_assignment_failure_clause()}
      ORDER BY md5(t.content_hash || t.id)
      LIMIT %s
    """, (
        node_id,
        list(allowed),
        settings.low_confidence_threshold,
        settings.post_classification_cluster_candidates,
    )).fetchall()
    representatives = _cluster_failure_representatives(
        [dict(row) for row in rows], settings.post_classification_refiner_sample_size
    )
    for row in representatives:
        row.pop("embedding", None)
    return representatives


def _store_assignment(conn, version_id, node_id, item: dict) -> None:
    conn.execute("""
      INSERT INTO assignments(version_id,parent_node_id,tool_id,category_key,confidence,source,reason)
      VALUES(%s,%s,%s,%s,%s,%s,%s)
      ON CONFLICT(parent_node_id,tool_id) DO UPDATE SET category_key=excluded.category_key,
        confidence=excluded.confidence,source=excluded.source,reason=excluded.reason,created_at=now()
    """, (
        version_id,
        node_id,
        str(item["tool_id"]),
        item.get("category_key"),
        float(item.get("confidence", 0)),
        item.get("source", "llm"),
        item.get("reason"),
    ))


def _reclassify_failures(conn, job, node: dict, design: dict,
                         agents: TaxonomyAgents, settings: Settings,
                         force_vector: bool = False) -> int:
    allowed = {str(category["key"]) for category in design["categories"]}
    updated = 0
    last_id = ""
    while True:
        if job.get("type") == "repair":
            _renew_job_lease(job, settings)
        rows = conn.execute(f"""
          SELECT t.id,t.function_signature,t.description,
            (t.embedding IS NOT NULL) AS has_embedding
          FROM assignments a JOIN tools t ON t.id=a.tool_id
          WHERE a.parent_node_id=%s AND t.id>%s AND {_assignment_failure_clause()}
          ORDER BY t.id LIMIT %s
        """, (
            node["id"],
            last_id,
            list(allowed),
            settings.low_confidence_threshold,
            settings.classification_batch_size,
        )).fetchall()
        if not rows:
            break
        tools = [dict(row) for row in rows]
        last_id = str(tools[-1]["id"])
        routed, pending = _vector_routes(
            conn, node["id"], tools, settings,
            force_category_keys=allowed if force_vector else None,
        )
        results = routed + _classify_tools_with_retries(
            agents, design, pending, allowed, settings
        )
        for item in results:
            if item.get("source", "").startswith("llm"):
                item["source"] = "post_refiner_" + item.get("source", "llm")
            _store_assignment(conn, job["version_id"], node["id"], item)
            updated += 1
    return updated


def _complete_category_schema(design: dict, baseline: dict | None = None) -> dict:
    """Keep legacy supplied categories schema-valid during additive repairs."""
    result = json.loads(json.dumps(design))
    baseline_by_key = {
        str(category.get("key")): category
        for category in (baseline or {}).get("categories", [])
    }
    for category in result.get("categories") or []:
        name = str(category.get("name") or "").strip()
        prior = baseline_by_key.get(str(category.get("key"))) or {}
        defaults = {
            "definition": f"Tools whose primary capability is {name} within this parent category.",
            "inclusion_criteria": f"Use when the tool's primary capability is {name}.",
            "exclusion_criteria": "Exclude tools whose primary capability belongs to a different sibling category.",
        }
        for field, fallback in defaults.items():
            if not str(category.get(field) or "").strip():
                category[field] = str(prior.get(field) or fallback).strip()
    return result


def _post_classification_refine(conn, job, node: dict, agents: TaxonomyAgents,
                                settings: Settings, allow_root: bool = False,
                                force_vector: bool = False) -> list[dict]:
    """Use complete-node failures to add coverage, then retry only affected tools."""
    if (int(node["depth"]) == 0 and not allow_root) or settings.post_classification_max_refinements == 0:
        return []
    design = _complete_category_schema(dict(node["design"]))
    events = []
    for revision in range(settings.post_classification_max_refinements):
        allowed = {str(category["key"]) for category in design["categories"]}
        failures = _failure_count(conn, node["id"], allowed, settings)
        rate = failures / max(1, int(node["tool_count"]))
        triggered = (
            failures >= settings.post_classification_failure_count
            or rate >= settings.post_classification_failure_rate
        )
        event = {
            "revision": revision,
            "failures_before": failures,
            "failure_rate": rate,
            "triggered": triggered,
        }
        events.append(event)
        if not triggered:
            break
        representatives = _failure_representatives(conn, node["id"], allowed, settings)
        if not representatives:
            break
        candidate = agents.refiner.refine_coverage(design, representatives)
        try:
            revised = validate_fixed_r1_refinement(
                design, _complete_category_schema(candidate, baseline=design)
            )
        except ValueError as exc:
            event["accepted"] = False
            event["invalid_refiner_output"] = str(exc)
            break
        if revised == design:
            event["accepted"] = False
            event["unchanged"] = True
            break
        event["accepted"] = True
        event["categories_before"] = len(design["categories"])
        event["categories_after"] = len(revised["categories"])
        event["representatives"] = len(representatives)
        design = revised
        conn.execute("""
          UPDATE taxonomy_nodes SET splitting_dimension=%s,dimension_definition=%s,design=%s::jsonb
          WHERE id=%s
        """, (
            design.get("dimension_name"),
            design.get("dimension_definition"),
            json.dumps(design),
            node["id"],
        ))
        _store_category_vectors(conn, node["id"], design, agents.llm, job, settings)
        _refresh_category_prototypes(conn, job, node["id"], design, settings)
        # Review repair is a small interactive diagnostic pass. It must not
        # submit a 24-hour Batch API request when reclassifying tools affected
        # by a local category repair.
        routing_design = dict(design)
        if job.get("type") == "repair":
            routing_design["classifier_only"] = False
        event["reclassified"] = _reclassify_failures(
            conn, job, node, routing_design, agents, settings,
            force_vector=force_vector,
        )
        updated_allowed = {str(category["key"]) for category in design["categories"]}
        event["failures_after"] = _failure_count(
            conn, node["id"], updated_allowed, settings
        )
    node["design"] = design
    return events


def _after_job(job, settings: Settings) -> None:
    if not job.get("version_id"):
        return
    with connect() as conn:
        if job["type"] == "classify":
            remaining = conn.execute("""
              SELECT count(*) AS n FROM jobs WHERE node_id=%s AND type='classify' AND status<>'completed'
            """, (job["node_id"],)).fetchone()["n"]
            if remaining == 0:
                _enqueue(conn, job["version_id"], job["node_id"], "materialize", {}, f"materialize:{job['node_id']}")
                conn.commit()
        _advance_version(conn, job["version_id"], settings)


def _materialize_classifier_only(conn, job, node: dict,
                                 agents: TaxonomyAgents, settings: Settings) -> None:
    """Populate the supplied children without designing or restructuring the tree."""
    design = dict(node["design"] or {})
    allowed = {str(category["key"]): category for category in design.get("categories", [])}
    if not allowed:
        raise ValueError("Classifier-only internal node has no categories")
    _refresh_category_prototypes(conn, job, node["id"], design, settings)
    conn.execute("DELETE FROM taxonomy_drift_buffer WHERE node_id=%s", (node["id"],))
    conn.execute("""
      INSERT INTO taxonomy_drift_buffer(version_id,node_id,tool_id,reason,confidence)
      SELECT a.version_id,a.parent_node_id,a.tool_id,
        CASE WHEN a.category_key IS NULL THEN coalesce(a.reason,'no_applicable_category')
             WHEN a.confidence < %s THEN 'low_confidence' ELSE 'invalid_category' END,
        a.confidence
      FROM assignments a WHERE a.parent_node_id=%s
        AND (a.category_key IS NULL OR NOT (a.category_key=ANY(%s)) OR a.confidence < %s)
    """, (settings.low_confidence_threshold, node["id"], list(allowed), settings.low_confidence_threshold))

    existing_children = {
        str(row["category_key"]): dict(row)
        for row in conn.execute(
            "SELECT id,category_key,semantic_rank FROM taxonomy_nodes WHERE parent_id=%s",
            (node["id"],),
        ).fetchall()
    }
    missing = set(allowed) - set(existing_children)
    extra = set(existing_children) - set(allowed)
    if missing or extra:
        raise ValueError(
            f"Supplied taxonomy/design mismatch below {node['name']!r}: "
            f"missing children={sorted(missing)}, extra children={sorted(extra)}"
        )

    children = []
    for key, child in existing_children.items():
        child_id = child["id"]
        category = allowed[key]
        conn.execute("""
          INSERT INTO node_memberships(version_id,node_id,tool_id)
          SELECT version_id,%s,tool_id FROM assignments
          WHERE parent_node_id=%s AND category_key=%s AND confidence >= %s
          ON CONFLICT(node_id,tool_id) DO NOTHING
        """, (child_id, node["id"], key, settings.low_confidence_threshold))
        count = _member_count(conn, child_id)
        has_children = bool(conn.execute(
            "SELECT EXISTS(SELECT 1 FROM taxonomy_nodes WHERE parent_id=%s) AS value",
            (child_id,),
        ).fetchone()["value"])
        next_status = "waiting" if has_children and count else ("completed" if has_children else "terminal")
        conn.execute("""
          UPDATE taxonomy_nodes SET name=%s,definition=%s,tool_count=%s,status=%s WHERE id=%s
        """, (category["name"], category["definition"], count, next_status, child_id))
        if has_children and count:
            _enqueue(
                conn, job["version_id"], child_id, "control", {"classifier_only": True},
                f"control:{child_id}",
            )
        children.append({"id": str(child_id), "key": key, "tools": count})
    conn.execute("UPDATE taxonomy_nodes SET status='completed' WHERE id=%s", (node["id"],))
    audit(conn, job["version_id"], node["id"], "classifier_only", "children_mapped", {
        "children": children,
        "designer_called": False,
        "refiner_called": False,
        "mece_called": False,
    })


def _materialize(conn, job, agents: TaxonomyAgents, settings: Settings) -> None:
    node = conn.execute("SELECT * FROM taxonomy_nodes WHERE id=%s FOR UPDATE", (job["node_id"],)).fetchone()
    if not node or node["status"] in {"completed", "terminal"}:
        return
    active = conn.execute("""
      SELECT count(*) AS n FROM jobs WHERE node_id=%s AND type='classify' AND status<>'completed'
    """, (node["id"],)).fetchone()["n"]
    if active:
        raise RuntimeError(f"cannot materialize node with {active} unfinished classification batches")

    if _run_mode(conn, job["version_id"]) == "classifier_only":
        _materialize_classifier_only(conn, job, node, agents, settings)
        return

    _refresh_category_prototypes(conn, job, node["id"], node["design"], settings)
    post_refiner_events = _post_classification_refine(conn, job, node, agents, settings)
    allowed = {str(category["key"]): category for category in node["design"]["categories"]}
    conn.execute("""
      INSERT INTO taxonomy_drift_buffer(version_id,node_id,tool_id,reason,confidence)
      SELECT a.version_id,a.parent_node_id,a.tool_id,
        CASE WHEN a.category_key IS NULL THEN coalesce(a.reason,'no_applicable_category')
             WHEN a.confidence < %s THEN 'low_confidence' ELSE 'invalid_category' END,
        a.confidence
      FROM assignments a WHERE a.parent_node_id=%s
        AND (a.category_key IS NULL OR NOT (a.category_key=ANY(%s)) OR a.confidence < %s)
      ON CONFLICT(node_id,tool_id) DO UPDATE SET reason=excluded.reason,confidence=excluded.confidence
    """, (settings.low_confidence_threshold, node["id"], list(allowed), settings.low_confidence_threshold))
    observed_counts = conn.execute("""
      SELECT category_key,count(*) AS n FROM assignments
      WHERE parent_node_id=%s AND category_key=ANY(%s) GROUP BY category_key
    """, (node["id"], list(allowed))).fetchall()
    fixed_layer = bool(node["design"].get("fixed_rank"))
    if not fixed_layer and len(observed_counts) < 2:
        if not settings.enforce_interchangeable_leaves:
            conn.execute("UPDATE taxonomy_nodes SET status='terminal' WHERE id=%s", (node["id"],))
            audit(conn, job["version_id"], node["id"], "materializer", "degenerate_split", {"nonempty_categories": len(observed_counts)})
            return
        leaf_tools = _tools(conn, node["id"], settings.leaf_validation_sample_size)
        conn.commit()
        assessment = _assess_candidate_leaf(agents, node, leaf_tools)
        audit(conn, job["version_id"], node["id"], "leaf_validator", "degenerate_split_checked", {
            **assessment,
            "sample_size": len(leaf_tools),
            "nonempty_categories": len(observed_counts),
        })
        if assessment["interchangeable"]:
            conn.execute("UPDATE taxonomy_nodes SET status='terminal' WHERE id=%s", (node["id"],))
            audit(conn, job["version_id"], node["id"], "orchestrator", "terminal", {
                "reason": "validated_interchangeable_degenerate_split",
                "sample_size": len(leaf_tools),
                "rationale": assessment["rationale"],
            })
            return
        prior_redesigns = int(conn.execute("""
          SELECT count(*) AS n FROM audit_events
          WHERE version_id=%s AND node_id=%s
            AND agent='materializer' AND event='degenerate_split_redesign'
        """, (job["version_id"], node["id"])).fetchone()["n"])
        if prior_redesigns >= settings.max_refinements:
            raise ValueError(
                "Repeated degenerate splits could not produce interchangeable leaves: "
                + str(assessment["rationale"])
            )
        feedback = (
            "The previous split was degenerate and the independent leaf validator "
            f"found non-interchangeable tools: {assessment['rationale']}. "
            f"Replace it with a split on {assessment['suggested_dimension']!r}."
        )
        conn.execute("DELETE FROM assignments WHERE parent_node_id=%s", (node["id"],))
        conn.execute("DELETE FROM taxonomy_drift_buffer WHERE node_id=%s", (node["id"],))
        conn.execute("DELETE FROM category_vectors WHERE node_id=%s", (node["id"],))
        conn.execute("""
          UPDATE taxonomy_nodes
          SET status='queued',splitting_dimension=NULL,dimension_definition=NULL,design=NULL
          WHERE id=%s
        """, (node["id"],))
        redesign_number = prior_redesigns + 1
        _enqueue(
            conn, job["version_id"], node["id"], "control",
            {"revision_feedback": [feedback], "redesign_number": redesign_number},
            f"control-redesign:{node['id']}:{redesign_number}",
        )
        audit(conn, job["version_id"], node["id"], "materializer", "degenerate_split_redesign", {
            "redesign_number": redesign_number,
            "nonempty_categories": len(observed_counts),
            "rationale": assessment["rationale"],
            "suggested_dimension": assessment["suggested_dimension"],
        })
        return
    observed_by_key = {row["category_key"]: int(row["n"]) for row in observed_counts}
    counts = (
        [{"category_key": key, "n": observed_by_key.get(key, 0)} for key in allowed]
        if fixed_layer else observed_counts
    )

    children = []
    for count in counts:
        category = allowed[count["category_key"]]
        child = conn.execute("""
          INSERT INTO taxonomy_nodes(version_id,parent_id,category_key,name,definition,depth,tool_count)
          VALUES(%s,%s,%s,%s,%s,%s,%s)
          ON CONFLICT(version_id,parent_id,category_key) DO UPDATE SET name=excluded.name,
            definition=excluded.definition,tool_count=excluded.tool_count RETURNING id
        """, (job["version_id"], node["id"], count["category_key"], category["name"], category["definition"],
              node["depth"] + 1, count["n"])).fetchone()["id"]
        conn.execute("""
          INSERT INTO node_memberships(version_id,node_id,tool_id)
          SELECT version_id,%s,tool_id FROM assignments
          WHERE parent_node_id=%s AND category_key=%s
          ON CONFLICT(node_id,tool_id) DO NOTHING
        """, (child, node["id"], count["category_key"]))
        _enqueue(conn, job["version_id"], child, "control", {}, f"control:{child}")
        children.append({"id": str(child), "key": count["category_key"], "tools": count["n"]})
    conn.execute("UPDATE taxonomy_nodes SET status='completed' WHERE id=%s", (node["id"],))
    audit(conn, job["version_id"], node["id"], "materializer", "children_created", {
        "children": children,
        "post_classification_refinements": post_refiner_events,
    })


def enqueue_classifier_only_review_repair(version_id, top_n: int = 2,
                                           sample_size: int = 200) -> dict:
    """Start a bounded retry/light-refinement pass over finalized review items.

    A repair pass is deliberately a *diagnostic* operation, not a second
    full-scale classification run: it samples review tools at the largest
    unresolved nodes, then changes a design only when that sample demonstrates
    a coherent coverage gap. If a design changes, the existing vector-first
    reclassifier revisits the affected unresolved assignments only.
    """
    if top_n < 1:
        raise ValueError("top_n must be a positive integer")
    if sample_size < 1:
        raise ValueError("sample_size must be a positive integer")
    with connect() as conn:
        version = conn.execute(
            "SELECT id,name,status,config FROM taxonomy_versions WHERE id=%s FOR UPDATE",
            (version_id,),
        ).fetchone()
        if not version:
            raise ValueError("taxonomy version not found")
        if str((version["config"] or {}).get("run_mode") or "") != "classifier_only":
            raise ValueError("review repair is only available for classifier-only runs")
        if version["status"] not in {"review_ready", "completed"}:
            raise ValueError(
                f"classifier-only run must be review_ready or completed, not {version['status']!r}"
            )
        cycle = int(conn.execute(
            "SELECT coalesce(max((payload->>'repair_cycle')::int),0)+1 AS n "
            "FROM jobs WHERE version_id=%s AND type='repair'",
            (version_id,),
        ).fetchone()["n"])
        query = """
          SELECT d.node_id,count(*) AS tools
          FROM taxonomy_drift_buffer d
          JOIN taxonomy_nodes n ON n.id=d.node_id
          WHERE d.version_id=%s AND n.design IS NOT NULL
          GROUP BY d.node_id ORDER BY tools DESC,d.node_id
        """
        params: list[object] = [version_id, top_n]
        query += " LIMIT %s"
        rows = conn.execute(query, params).fetchall()
        created = 0
        for row in rows:
            created += int(_enqueue(
                conn, version_id, row["node_id"], "repair",
                {"repair_cycle": cycle, "sample_size": sample_size},
                f"repair:{version_id}:{cycle}:{row['node_id']}",
            ))
        if created:
            conn.execute(
                "UPDATE taxonomy_versions SET status='repairing',completed_at=NULL WHERE id=%s",
                (version_id,),
            )
        else:
            conn.execute(
                "UPDATE taxonomy_versions SET status='completed',completed_at=now() WHERE id=%s",
                (version_id,),
            )
        audit(conn, version_id, None, "orchestrator", "review_repair_started", {
            "repair_cycle": cycle,
            "nodes": created,
            "review_tools_before": int(conn.execute(
                "SELECT count(DISTINCT tool_id) AS n FROM taxonomy_drift_buffer WHERE version_id=%s",
                (version_id,),
            ).fetchone()["n"]),
            "top_n": top_n,
            "sample_size": sample_size,
            "allowed_taxonomy_changes": ["add_category", "modify_definition"],
        })
        conn.commit()
    return {
        "version_id": str(version_id),
        "name": version["name"],
        "repair_cycle": cycle,
        "repair_jobs_created": created,
        "top_n": top_n,
        "sample_size": sample_size,
        "status": "repairing" if created else "completed",
    }


def reconcile_classifier_only_review_buffer(version_id) -> dict:
    """Rebuild the review buffer from the current assignments.

    Taxonomy repair can make an old unresolved assignment valid.  The buffer is
    an index for human review, not source-of-truth; rebuilding it prevents the
    UI from reporting historical failures as current ones.
    """
    with connect() as conn:
        before = int(conn.execute(
            "SELECT count(*) AS n FROM taxonomy_drift_buffer WHERE version_id=%s",
            (version_id,),
        ).fetchone()["n"])
        conn.execute("DELETE FROM taxonomy_drift_buffer WHERE version_id=%s", (version_id,))
        conn.execute("""
          INSERT INTO taxonomy_drift_buffer(version_id,node_id,tool_id,reason,confidence)
          SELECT a.version_id,a.parent_node_id,a.tool_id,
            CASE WHEN a.category_key IS NULL THEN coalesce(a.reason,'no_applicable_category')
                 WHEN a.confidence < %s THEN 'low_confidence'
                 ELSE 'invalid_category_key' END,
            a.confidence
          FROM assignments a
          JOIN taxonomy_nodes n ON n.id=a.parent_node_id
          WHERE a.version_id=%s AND n.design IS NOT NULL
            AND (a.category_key IS NULL OR a.confidence < %s OR NOT EXISTS (
              SELECT 1 FROM jsonb_array_elements(coalesce(n.design->'categories','[]'::jsonb)) c
              WHERE c->>'key'=a.category_key
            ))
          ON CONFLICT(node_id,tool_id) DO UPDATE SET
            reason=excluded.reason,confidence=excluded.confidence,created_at=now()
        """, (Settings().low_confidence_threshold, version_id, Settings().low_confidence_threshold))
        after = int(conn.execute(
            "SELECT count(*) AS n FROM taxonomy_drift_buffer WHERE version_id=%s",
            (version_id,),
        ).fetchone()["n"])
        audit(conn, version_id, None, "review_reconciler", "review_buffer_rebuilt", {
            "before_rows": before, "after_rows": after,
        })
        conn.commit()
    return {"version_id": str(version_id), "before_rows": before, "after_rows": after}


def enqueue_cluster_coverage_repair(version_id, target_tools: int) -> dict:
    """Schedule clustered coverage repairs for enough high-impact nodes.

    Each job clusters unresolved tool embeddings at one parent node, asks the
    Coverage Refiner to name the recurring missing capabilities, and routes
    only those unresolved tools into the resulting additive categories.
    """
    if target_tools < 1:
        raise ValueError("target_tools must be a positive integer")
    with connect() as conn:
        version = conn.execute(
            "SELECT id,name,status,config FROM taxonomy_versions WHERE id=%s FOR UPDATE",
            (version_id,),
        ).fetchone()
        if not version or str((version["config"] or {}).get("run_mode") or "") != "classifier_only":
            raise ValueError("cluster coverage repair is only available for classifier-only runs")
        if version["status"] not in {"review_ready", "completed"}:
            raise ValueError(f"run must be review_ready or completed, not {version['status']!r}")
        rows = conn.execute("""
          SELECT d.node_id,count(*) AS tools
          FROM taxonomy_drift_buffer d JOIN taxonomy_nodes n ON n.id=d.node_id
          WHERE d.version_id=%s AND d.reason='no_applicable_category' AND n.design IS NOT NULL
          GROUP BY d.node_id ORDER BY tools DESC,d.node_id
        """, (version_id,)).fetchall()
        selected, covered = [], 0
        for row in rows:
            selected.append(row)
            covered += int(row["tools"])
            if covered >= target_tools:
                break
        cycle = int(conn.execute(
            "SELECT coalesce(max((payload->>'repair_cycle')::int),0)+1 AS n FROM jobs "
            "WHERE version_id=%s AND type='repair'", (version_id,)
        ).fetchone()["n"])
        created = 0
        for row in selected:
            created += int(_enqueue(
                conn, version_id, row["node_id"], "repair",
                {"repair_cycle": cycle, "mode": "cluster_coverage", "sample_size": 0},
                f"repair:{version_id}:{cycle}:{row['node_id']}",
            ))
        if created:
            conn.execute("UPDATE taxonomy_versions SET status='repairing',completed_at=NULL WHERE id=%s", (version_id,))
        audit(conn, version_id, None, "cluster_coverage", "cluster_repair_started", {
            "repair_cycle": cycle, "nodes": created, "target_tools": target_tools,
            "selected_review_tools": covered,
        })
        conn.commit()
    return {"version_id": str(version_id), "repair_cycle": cycle, "nodes": created,
            "selected_review_tools": covered, "target_tools": target_tools}


def _repair_classifier_only_reviews(conn, job, agents: TaxonomyAgents,
                                    settings: Settings) -> None:
    """Diagnose one review-heavy node, then make a bounded coverage repair."""
    node = conn.execute(
        "SELECT * FROM taxonomy_nodes WHERE id=%s", (job["node_id"],)
    ).fetchone()
    if not node or not node.get("design"):
        return
    payload = job.get("payload") or {}
    cluster_coverage = payload.get("mode") == "cluster_coverage"
    sample_size = int(payload.get("sample_size") or 200)
    review_rows = conn.execute("""
      SELECT t.id,t.function_signature,t.description
      FROM taxonomy_drift_buffer d JOIN tools t ON t.id=d.tool_id
      WHERE d.version_id=%s AND d.node_id=%s
      ORDER BY md5(t.content_hash || t.id)
    """ + ("" if cluster_coverage else " LIMIT %s"),
        (job["version_id"], node["id"])
        if cluster_coverage else (job["version_id"], node["id"], sample_size),
    ).fetchall()
    if not review_rows:
        return
    # The diagnostic sample is now in memory. Commit before the first model
    # call so a slow or retried request never leaves PostgreSQL idle in an open
    # transaction.
    conn.commit()
    tools = [dict(row) for row in review_rows]
    reviewed_ids = [str(tool["id"]) for tool in tools]
    design = dict(node["design"])
    # This is an interactive diagnostic sample, not the high-throughput data
    # plane. Force it through synchronous requests so repair does not wait for
    # the Batch API's 24-hour completion window.
    retry_design = dict(design)
    retry_design["classifier_only"] = False
    allowed = {str(category["key"]) for category in design["categories"]}

    if not cluster_coverage:
        # A fresh direct-LLM attempt comes first. Only unresolved results can
        # justify changing the supplied taxonomy.
        for start in range(0, len(tools), settings.classification_batch_size):
            _renew_job_lease(job, settings)
            retried = _classify_tools_with_retries(
                agents, retry_design,
                tools[start:start + settings.classification_batch_size],
                allowed, settings,
            )
            for item in retried:
                item["source"] = "human_review_" + str(item.get("source") or "llm")
                _store_assignment(conn, job["version_id"], node["id"], item)
            # Do not retain a database transaction while the next LLM batch is
            # in flight.
            conn.commit()

    # Keep the review buffer synchronized before trying the already-built parent
    # alternatives. This prevents a successful local retry from being rerouted.
    conn.execute(
        "DELETE FROM taxonomy_drift_buffer WHERE version_id=%s AND node_id=%s AND tool_id=ANY(%s)",
        (job["version_id"], node["id"], reviewed_ids),
    )
    conn.execute("""
      INSERT INTO taxonomy_drift_buffer(version_id,node_id,tool_id,reason,confidence)
      SELECT a.version_id,a.parent_node_id,a.tool_id,
        CASE WHEN a.category_key IS NULL THEN coalesce(a.reason,'no_applicable_category')
             WHEN a.confidence < %s THEN 'low_confidence' ELSE 'invalid_category' END,
        a.confidence
      FROM assignments a WHERE a.parent_node_id=%s AND a.tool_id=ANY(%s)
        AND (a.category_key IS NULL OR NOT (a.category_key=ANY(%s)) OR a.confidence < %s)
      ON CONFLICT(node_id,tool_id) DO UPDATE SET
        reason=excluded.reason,confidence=excluded.confidence,created_at=now()
    """, (
        settings.low_confidence_threshold, node["id"], reviewed_ids,
        list(allowed), settings.low_confidence_threshold,
    ))
    remaining_ids = [str(row["tool_id"]) for row in conn.execute("""
      SELECT tool_id FROM taxonomy_drift_buffer
      WHERE version_id=%s AND node_id=%s AND tool_id=ANY(%s)
    """, (job["version_id"], node["id"], reviewed_ids)).fetchall()]
    if remaining_ids and node.get("parent_id") is not None and not cluster_coverage:
        for start in range(0, len(remaining_ids), settings.parent_reroute_batch_size):
            _renew_job_lease(job, settings)
            _recover_parent_routes(
                conn,
                {
                    **job,
                    "payload": {
                        "tool_ids": remaining_ids[
                            start:start + settings.parent_reroute_batch_size
                        ]
                    },
                },
                agents,
                settings,
            )

    remaining_here = int(conn.execute("""
      SELECT count(*) AS n FROM taxonomy_drift_buffer
      WHERE version_id=%s AND node_id=%s AND tool_id=ANY(%s)
    """, (job["version_id"], node["id"], reviewed_ids)).fetchone()["n"])
    refinement_events = (
        _post_classification_refine(
            conn, job, node, agents, settings, allow_root=True,
            force_vector=cluster_coverage,
        )
        if remaining_here else []
    )
    design = dict(node["design"])
    categories = {str(category["key"]): category for category in design["categories"]}
    children = {
        str(row["category_key"]): dict(row)
        for row in conn.execute(
            "SELECT id,category_key,semantic_rank FROM taxonomy_nodes WHERE parent_id=%s",
            (node["id"],),
        ).fetchall()
    }

    # Coverage Refiner output is constrained by validate_fixed_r1_refinement:
    # existing keys/names and the dimension are immutable. A newly added category
    # becomes a leaf because classifier-only mode never invokes Designer.
    added_rank = next(
        (child.get("semantic_rank") for child in children.values() if child.get("semantic_rank")),
        node.get("semantic_rank"),
    )
    for key, category in categories.items():
        child = children.get(key)
        if child:
            conn.execute(
                "UPDATE taxonomy_nodes SET definition=%s WHERE id=%s",
                (category["definition"], child["id"]),
            )
            continue
        child_id = conn.execute("""
          INSERT INTO taxonomy_nodes(
            version_id,parent_id,category_key,name,definition,depth,status,semantic_rank,tool_count
          ) VALUES(%s,%s,%s,%s,%s,%s,'terminal',%s,0) RETURNING id
        """, (
            job["version_id"], node["id"], key, category["name"],
            category["definition"], int(node["depth"]) + 1, added_rank,
        )).fetchone()["id"]
        children[key] = {"id": child_id, "category_key": key}

    conn.execute(
        "DELETE FROM taxonomy_drift_buffer WHERE version_id=%s AND node_id=%s AND tool_id=ANY(%s)",
        (job["version_id"], node["id"], reviewed_ids),
    )
    assignment_rows = conn.execute("""
      SELECT tool_id,category_key,confidence,reason
      FROM assignments WHERE parent_node_id=%s AND tool_id=ANY(%s)
    """, (node["id"], reviewed_ids)).fetchall()
    tool_by_id = {str(tool["id"]): tool for tool in tools}
    routed: dict[str, list[dict]] = {}
    unresolved = 0
    for row in assignment_rows:
        item = dict(row)
        tool_id = str(item["tool_id"])
        key = item.get("category_key")
        if key not in categories or float(item.get("confidence") or 0) < settings.low_confidence_threshold:
            _insert_recovery_review(conn, job["version_id"], node["id"], item, settings)
            unresolved += 1
            continue
        child = children[key]
        routed.setdefault(str(child["id"]), []).append(tool_by_id[tool_id])

    for child_id, child_tools in routed.items():
        child = conn.execute(
            "SELECT status,design FROM taxonomy_nodes WHERE id=%s", (child_id,)
        ).fetchone()
        if child and child.get("design") and child["status"] != "terminal":
            for start in range(0, len(child_tools), settings.classification_batch_size):
                _renew_job_lease(job, settings)
                _route_existing_subtree(
                    conn,
                    job["version_id"],
                    child_id,
                    child_tools[start:start + settings.classification_batch_size],
                    agents, settings, synchronous=True,
                )
        else:
            for tool in child_tools:
                conn.execute("""
                  INSERT INTO node_memberships(version_id,node_id,tool_id)
                  VALUES(%s,%s,%s) ON CONFLICT(node_id,tool_id) DO NOTHING
                """, (job["version_id"], child_id, str(tool["id"])))
    audit(conn, job["version_id"], node["id"], "review_repair", "node_repaired", {
        "repair_cycle": (job.get("payload") or {}).get("repair_cycle"),
        "mode": "cluster_coverage" if cluster_coverage else "sampled_retry",
        "sample_size": sample_size,
        "reviewed": len(reviewed_ids),
        "resolved_at_this_node": len(reviewed_ids) - unresolved,
        "remaining_at_this_node": unresolved,
        "refinement_events": refinement_events,
        "allowed_taxonomy_changes": ["add_category", "modify_definition"],
    })


def _enqueue_parent_recovery_jobs(conn, version_id, settings: Settings) -> int:
    rows = conn.execute("""
      SELECT d.tool_id
      FROM taxonomy_drift_buffer d JOIN taxonomy_nodes n ON n.id=d.node_id
      WHERE d.version_id=%s AND n.parent_id IS NOT NULL
      GROUP BY d.tool_id ORDER BY d.tool_id
    """, (version_id,)).fetchall()
    created = 0
    size = settings.parent_reroute_batch_size
    for start in range(0, len(rows), size):
        ids = [str(row["tool_id"]) for row in rows[start:start + size]]
        created += int(_enqueue(
            conn,
            version_id,
            None,
            "recover",
            {"tool_ids": ids},
            f"recover:{version_id}:{start // size}",
        ))
    return created


def _parent_reclassify_with_retries(agents: TaxonomyAgents, design: dict,
                                    tools: list[dict], rejected: dict[str, str],
                                    allowed: set[str], settings: Settings) -> list[dict]:
    result = agents.classifier.reclassify_parent(design, tools, rejected)
    _sanitize_assignments(result, allowed)
    by_id = {str(item["tool_id"]): item for item in result}
    tools_by_id = {str(tool["id"]): tool for tool in tools}
    for item in by_id.values():
        item["source"] = "parent_reroute"
    for attempt in range(1, settings.classifier_retry_count + 1):
        pending = [
            tools_by_id[tool_id] for tool_id, item in by_id.items()
            if tool_id in tools_by_id and _is_failure(item, settings)
        ]
        if not pending:
            break
        retried = agents.classifier.reclassify_parent(design, pending, rejected)
        _sanitize_assignments(retried, allowed)
        for candidate in retried:
            candidate["source"] = f"parent_reroute_retry_{attempt}"
            tool_id = str(candidate["tool_id"])
            by_id[tool_id] = _prefer_assignment(by_id[tool_id], candidate, settings)
    return [by_id[str(tool["id"])] for tool in tools]


def _remove_old_branch_membership(conn, version_id, old_node_id, tool_id) -> None:
    conn.execute("""
      WITH RECURSIVE subtree AS (
        SELECT id FROM taxonomy_nodes WHERE id=%s
        UNION ALL
        SELECT n.id FROM taxonomy_nodes n JOIN subtree s ON n.parent_id=s.id
      )
      DELETE FROM assignments a USING subtree s
      WHERE a.version_id=%s AND a.parent_node_id=s.id AND a.tool_id=%s
    """, (old_node_id, version_id, tool_id))
    conn.execute("""
      WITH RECURSIVE subtree AS (
        SELECT id FROM taxonomy_nodes WHERE id=%s
        UNION ALL
        SELECT n.id FROM taxonomy_nodes n JOIN subtree s ON n.parent_id=s.id
      )
      DELETE FROM node_memberships m USING subtree s
      WHERE m.version_id=%s AND m.node_id=s.id AND m.tool_id=%s
    """, (old_node_id, version_id, tool_id))
    conn.execute(
        "DELETE FROM taxonomy_drift_buffer WHERE version_id=%s AND tool_id=%s",
        (version_id, tool_id),
    )


def _recovery_reason(item: dict, settings: Settings) -> str:
    if item.get("category_key") is None:
        return str(item.get("reason") or "no_applicable_category")
    if float(item.get("confidence", 0)) < settings.low_confidence_threshold:
        return "low_confidence"
    return "invalid_category"


def _insert_recovery_review(conn, version_id, node_id, item: dict,
                            settings: Settings, reason: str | None = None) -> None:
    conn.execute("""
      INSERT INTO taxonomy_drift_buffer(version_id,node_id,tool_id,reason,confidence)
      VALUES(%s,%s,%s,%s,%s)
      ON CONFLICT(node_id,tool_id) DO UPDATE SET reason=excluded.reason,
        confidence=excluded.confidence,created_at=now()
    """, (
        version_id,
        node_id,
        str(item["tool_id"]),
        reason or _recovery_reason(item, settings),
        float(item.get("confidence", 0)),
    ))


def _route_existing_subtree(conn, version_id, node_id, tools: list[dict],
                            agents: TaxonomyAgents, settings: Settings,
                            synchronous: bool = False) -> None:
    """Route recovered tools through an already-built branch without redesigning it."""
    if not tools:
        return
    node = conn.execute(
        "SELECT id,status,design FROM taxonomy_nodes WHERE id=%s", (node_id,)
    ).fetchone()
    for tool in tools:
        conn.execute("""
          INSERT INTO node_memberships(version_id,node_id,tool_id) VALUES(%s,%s,%s)
          ON CONFLICT(node_id,tool_id) DO NOTHING
        """, (version_id, node_id, str(tool["id"])))
    if not node or node["status"] == "terminal" or not node.get("design"):
        return
    children = {
        str(row["category_key"]): row["id"]
        for row in conn.execute(
            "SELECT id,category_key FROM taxonomy_nodes WHERE parent_id=%s", (node_id,)
        ).fetchall()
    }
    design = dict(node["design"])
    if synchronous:
        design["classifier_only"] = False
    allowed = {str(category["key"]) for category in design["categories"]}
    routed, pending = _vector_routes(conn, node_id, tools, settings)
    results = routed + _classify_tools_with_retries(agents, design, pending, allowed, settings)
    by_tool = {str(tool["id"]): tool for tool in tools}
    child_groups: dict[str, list[dict]] = {}
    for item in results:
        if item.get("source") == "vector":
            item["source"] = "recovery_vector"
        elif item.get("source", "").startswith("llm"):
            item["source"] = "recovery_" + item["source"]
        _store_assignment(conn, version_id, node_id, item)
        if _is_failure(item, settings):
            _insert_recovery_review(conn, version_id, node_id, item, settings)
            continue
        child_id = children.get(str(item.get("category_key")))
        if child_id is None:
            _insert_recovery_review(
                conn, version_id, node_id, item, settings,
                reason="missing_materialized_category",
            )
            continue
        child_groups.setdefault(str(child_id), []).append(by_tool[str(item["tool_id"])])
    for child_id, child_tools in child_groups.items():
        _route_existing_subtree(
            conn, version_id, child_id, child_tools, agents, settings,
            synchronous=synchronous,
        )


def _recover_parent_routes(conn, job, agents: TaxonomyAgents, settings: Settings) -> None:
    ids = [str(value) for value in job["payload"].get("tool_ids", [])]
    if not ids:
        return
    rows = conn.execute("""
      SELECT DISTINCT ON (d.tool_id)
        d.tool_id,d.node_id AS failed_node_id,n.parent_id,n.category_key AS rejected_category,
        p.design AS parent_design,t.function_signature,t.description,
        (t.embedding IS NOT NULL) AS has_embedding
      FROM taxonomy_drift_buffer d
      JOIN taxonomy_nodes n ON n.id=d.node_id
      JOIN taxonomy_nodes p ON p.id=n.parent_id
      JOIN tools t ON t.id=d.tool_id
      WHERE d.version_id=%s AND d.tool_id=ANY(%s) AND n.parent_id IS NOT NULL
      ORDER BY d.tool_id,n.depth,d.created_at
    """, (job["version_id"], ids)).fetchall()
    grouped: dict[str, list[dict]] = {}
    for row in rows:
        grouped.setdefault(str(row["parent_id"]), []).append(dict(row))
    recovered = 0
    attempted = 0
    for parent_id, items in grouped.items():
        design = items[0]["parent_design"]
        if not design:
            continue
        allowed = {str(category["key"]) for category in design["categories"]}
        tools = [{
            "id": item["tool_id"],
            "function_signature": item["function_signature"],
            "description": item["description"],
            "has_embedding": item["has_embedding"],
        } for item in items]
        rejected = {str(item["tool_id"]): str(item["rejected_category"]) for item in items}
        routing_design = dict(design)
        if job.get("type") == "repair":
            routing_design["classifier_only"] = False
        results = _parent_reclassify_with_retries(
            agents, routing_design, tools, rejected, allowed, settings
        )
        metadata = {str(item["tool_id"]): item for item in items}
        tool_by_id = {str(tool["id"]): tool for tool in tools}
        rerouted: dict[str, list[dict]] = {}
        for result in results:
            attempted += 1
            tool_id = str(result["tool_id"])
            old = metadata[tool_id]
            category = result.get("category_key")
            if (
                _is_failure(result, settings)
                or category == old["rejected_category"]
            ):
                continue
            sibling = conn.execute("""
              SELECT id FROM taxonomy_nodes
              WHERE version_id=%s AND parent_id=%s AND category_key=%s
            """, (job["version_id"], parent_id, category)).fetchone()
            if not sibling:
                continue
            _remove_old_branch_membership(
                conn, job["version_id"], old["failed_node_id"], tool_id
            )
            result["source"] = "parent_reroute"
            result["reason"] = None
            _store_assignment(conn, job["version_id"], parent_id, result)
            rerouted.setdefault(str(sibling["id"]), []).append(tool_by_id[tool_id])
            recovered += 1
        for sibling_id, sibling_tools in rerouted.items():
            _route_existing_subtree(
                conn, job["version_id"], sibling_id, sibling_tools, agents, settings,
                synchronous=job.get("type") == "repair",
            )
    audit(conn, job["version_id"], None, "parent_rerouter", "recovery_batch", {
        "attempted": attempted,
        "rerouted": recovered,
    })


def _align(conn, job, agents: TaxonomyAgents, settings: Settings) -> None:
    fixed_ranks = load_fixed_taxonomy(settings.fixed_taxonomy_path)["ranks"]
    rows = conn.execute("""
      WITH variants AS (
        SELECT splitting_dimension,dimension_definition,depth,count(*) AS occurrences
        FROM taxonomy_nodes
        WHERE version_id=%s AND splitting_dimension IS NOT NULL AND depth>=2
        GROUP BY splitting_dimension,dimension_definition,depth
      ), ranked_variants AS (
        SELECT *,
          sum(occurrences) OVER(
            PARTITION BY lower(btrim(splitting_dimension))
          ) AS total_occurrences,
          min(depth) OVER(
            PARTITION BY lower(btrim(splitting_dimension))
          ) AS min_depth,
          max(depth) OVER(
            PARTITION BY lower(btrim(splitting_dimension))
          ) AS max_depth,
          row_number() OVER(
            PARTITION BY lower(btrim(splitting_dimension))
            ORDER BY occurrences DESC,length(dimension_definition) DESC,dimension_definition
          ) AS variant_position
        FROM variants
      ), unique_dimensions AS (
        SELECT splitting_dimension,dimension_definition,depth,
          total_occurrences AS occurrences,min_depth,max_depth
        FROM ranked_variants WHERE variant_position=1
      ), depth_stratified AS (
        SELECT *,row_number() OVER(
          PARTITION BY depth
          ORDER BY occurrences DESC,lower(splitting_dimension)
        ) AS depth_position
        FROM unique_dimensions
      )
      SELECT splitting_dimension,dimension_definition,depth,occurrences,min_depth,max_depth
      FROM depth_stratified
      ORDER BY depth_position,depth,occurrences DESC,lower(splitting_dimension)
      LIMIT %s
    """, (job["version_id"], settings.alignment_sample_nodes)).fetchall()
    dynamic_ranks = []
    mapping = []
    if rows:
        dimensions = compact_alignment_dimensions(
            [dict(row) for row in rows], settings.alignment_prompt_dimensions
        )
        result = agents.level_alignment.align(dimensions, fixed_ranks)
        dynamic_ranks = result.get("ranks") or []
        mapping = result.get("dimension_mapping") or []
    ranks = fixed_ranks + dynamic_ranks
    by_name = {
        str(item.get("dimension_name", "")).casefold(): str(item.get("rank", ""))
        for item in mapping
    }
    conn.execute("UPDATE taxonomy_nodes SET semantic_rank='R0' WHERE version_id=%s AND depth=0", (job["version_id"],))
    conn.execute("UPDATE taxonomy_nodes SET semantic_rank='R1' WHERE version_id=%s AND depth=1", (job["version_id"],))
    dynamic_codes = {item["rank"] for item in dynamic_ranks}
    for row in rows:
        rank = by_name.get(str(row["splitting_dimension"]).casefold())
        if rank not in dynamic_codes:
            rank = f"R{min(int(row['depth']), max(2, len(ranks) - 1))}"
        conn.execute("""
          UPDATE taxonomy_nodes SET semantic_rank=%s
          WHERE version_id=%s AND splitting_dimension=%s AND depth>=2
        """, (rank, job["version_id"], row["splitting_dimension"]))
    conn.execute("UPDATE taxonomy_versions SET semantic_ranks=%s::jsonb WHERE id=%s", (json.dumps(ranks), job["version_id"]))
    audit(conn, job["version_id"], None, "level_alignment", "ranks_aligned", {
        "ranks": ranks, "fixed_ranks": ["R0", "R1"]
    })


def _start_alignment_or_complete(conn, version_id, settings: Settings) -> None:
    if settings.align_levels:
        _enqueue(conn, version_id, None, "align", {}, f"align:{version_id}")
        conn.execute("UPDATE taxonomy_versions SET status='aligning' WHERE id=%s", (version_id,))
    else:
        conn.execute(
            "UPDATE taxonomy_versions SET status='completed',completed_at=now() WHERE id=%s",
            (version_id,),
        )


def _recompute_node_counts(conn, version_id) -> None:
    conn.execute("""
      UPDATE taxonomy_nodes n SET tool_count=(
        SELECT count(*) FROM node_memberships m WHERE m.node_id=n.id
      ) WHERE n.version_id=%s
    """, (version_id,))


def _advance_version(conn, version_id, settings: Settings) -> None:
    version = conn.execute(
        "SELECT status,config FROM taxonomy_versions WHERE id=%s FOR UPDATE", (version_id,)
    ).fetchone()
    if not version or version["status"] in {"completed", "failed"}:
        return
    failed = conn.execute("SELECT count(*) AS n FROM jobs WHERE version_id=%s AND status='failed'", (version_id,)).fetchone()["n"]
    if failed:
        conn.execute("UPDATE taxonomy_versions SET status='failed' WHERE id=%s", (version_id,))
        conn.commit()
        return
    active = conn.execute("""
      SELECT count(*) AS n FROM jobs WHERE version_id=%s AND type=ANY(%s) AND status IN ('queued','running')
    """, (version_id, ["control", "classify", "materialize"])).fetchone()["n"]
    if version["status"] == "building" and active == 0:
        if str((version["config"] or {}).get("run_mode") or "") == "classifier_only":
            _recompute_node_counts(conn, version_id)
            conn.execute(
                "UPDATE taxonomy_versions SET status='review_ready',completed_at=now() WHERE id=%s",
                (version_id,),
            )
            conn.commit()
            return
        recovery_count = 0
        if settings.parent_reroute_enabled:
            recovery_count = _enqueue_parent_recovery_jobs(conn, version_id, settings)
        if recovery_count:
            conn.execute("UPDATE taxonomy_versions SET status='recovering' WHERE id=%s", (version_id,))
        else:
            _start_alignment_or_complete(conn, version_id, settings)
    elif version["status"] == "recovering":
        recovery_active = conn.execute("""
          SELECT count(*) AS n FROM jobs
          WHERE version_id=%s AND type='recover' AND status IN ('queued','running')
        """, (version_id,)).fetchone()["n"]
        if recovery_active == 0:
            _recompute_node_counts(conn, version_id)
            _start_alignment_or_complete(conn, version_id, settings)
    elif version["status"] == "aligning":
        align_active = conn.execute("""
          SELECT count(*) AS n FROM jobs WHERE version_id=%s AND type='align' AND status IN ('queued','running')
        """, (version_id,)).fetchone()["n"]
        if align_active == 0:
            conn.execute("UPDATE taxonomy_versions SET status='completed',completed_at=now() WHERE id=%s", (version_id,))
    elif version["status"] == "repairing":
        repair_active = conn.execute("""
          SELECT count(*) AS n FROM jobs
          WHERE version_id=%s AND type='repair' AND status IN ('queued','running')
        """, (version_id,)).fetchone()["n"]
        if repair_active == 0:
            _recompute_node_counts(conn, version_id)
            conn.execute(
                "UPDATE taxonomy_versions SET status='completed',completed_at=now() WHERE id=%s",
                (version_id,),
            )
    conn.commit()
