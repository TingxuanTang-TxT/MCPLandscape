from __future__ import annotations

import argparse
import json
import os
import sys
import time
from pathlib import Path

import psycopg

from .platform_settings import Settings
from .postgres_database import apply_schema, connect
from .taxonomy_exporter import export_version, resolve_version, summary_document, sync_website
from .dataset_ingestion import ingest, validate_input_stability
from .bfs_orchestration_engine import (
    CONTROL_JOB_TYPES,
    create_classifier_only_run,
    create_run,
    enqueue_cluster_coverage_repair,
    enqueue_classifier_only_review_repair,
    enqueue_embedding_jobs,
    enqueue_reuse_embedding_jobs,
    reconcile_classifier_only_review_buffer,
    run_worker,
)
from .router_category_vector_backfill import backfill_category_vectors
from .router_prototype_refresh import refresh_category_prototypes
from .direct_leaf_vector_router import (
    enqueue_direct_leaf_jobs,
    pause_hierarchical_classification,
    prepare_leaf_vectors,
    resume_hierarchical_classification,
)
from .dynamic_control_worker import run_dynamic_control_pool
from .structural_taxonomy_consolidator import (
    apply_high_confidence_consolidation,
    structural_audit,
)
from .small_leaf_vector_auditor import audit_all_terminal_leaves, audit_small_leaves
from .small_leaf_semantic_remediator import (
    apply_small_leaf_review_file,
    remediate_high_risk_small_leaves,
)
from .terminal_leaf_semantic_reviewer import review_terminal_leaf_candidates
from .global_leaf_rehomer import (
    apply_global_leaf_rehoming,
    filter_global_leaf_rehome_proposal,
    prepare_global_rehome_prototypes,
    propose_global_leaf_rehoming,
    propose_singleton_leaf_rehoming,
)


PROJECT_ROOT = Path(os.environ.get("TAXONOMY_PROJECT_ROOT", Path.cwd())).resolve()


def load_env(path: str | None) -> None:
    if not path:
        return
    for line in Path(path).read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        os.environ.setdefault(key.strip(), value.strip().strip("'\""))


def reset_input() -> None:
    with connect() as conn:
        conn.execute("TRUNCATE taxonomy_versions,tools,excluded_tools,jobs RESTART IDENTITY CASCADE")
        conn.commit()


def reset_taxonomy_state() -> dict:
    """Delete constructed taxonomy state while preserving tools and embeddings."""
    with connect() as conn:
        before = conn.execute("""
          SELECT
            (SELECT count(*) FROM tools) AS tools,
            (SELECT count(*) FROM tools WHERE embedding IS NOT NULL) AS embeddings,
            (SELECT count(*) FROM excluded_tools) AS excluded_tools,
            (SELECT count(*) FROM taxonomy_versions) AS versions,
            (SELECT count(*) FROM taxonomy_nodes) AS nodes,
            (SELECT count(*) FROM jobs) AS jobs
        """).fetchone()
        if not before or int(before["tools"]) == 0:
            raise ValueError("Cannot rerun taxonomy because the database contains no tools")
        # CASCADE clears nodes, memberships, assignments, reviews, vectors,
        # audits, and API usage associated with the old taxonomy. The tools and
        # excluded_tools tables are deliberately not truncation targets.
        conn.execute("TRUNCATE taxonomy_versions,jobs RESTART IDENTITY CASCADE")
        conn.commit()
        return {
            "preserved_tools": int(before["tools"]),
            "preserved_embeddings": int(before["embeddings"]),
            "preserved_excluded_tools": int(before["excluded_tools"]),
            "removed_versions": int(before["versions"]),
            "removed_nodes": int(before["nodes"]),
            "removed_jobs": int(before["jobs"]),
        }


def resume_run(version: str | None, requeue_running: bool = False) -> dict:
    """Requeue failed jobs and, after a controlled worker stop, leased jobs."""
    with connect() as conn:
        selected = resolve_version(conn, version)
        failed_types = [row["type"] for row in conn.execute(
            "SELECT type FROM jobs WHERE version_id=%s AND status='failed'",
            (selected["id"],),
        ).fetchall()]
        if not failed_types and not requeue_running:
            return {
                "version_id": str(selected["id"]),
                "name": selected["name"],
                "requeued_jobs": 0,
                "requeued_running_jobs": 0,
                "status": selected["status"],
            }
        cursor = conn.execute("""
          UPDATE jobs SET status='queued',attempt=0,leased_by=NULL,lease_until=NULL,
            available_at=now(),last_error=NULL,updated_at=now()
          WHERE version_id=%s AND status='failed'
        """, (selected["id"],))
        requeued_running = 0
        if requeue_running:
            running_cursor = conn.execute("""
              UPDATE jobs SET status='queued',attempt=greatest(0,attempt-1),
                leased_by=NULL,lease_until=NULL,available_at=now(),
                last_error='requeued after controlled worker stop',updated_at=now()
              WHERE version_id=%s AND status='running'
            """, (selected["id"],))
            requeued_running = running_cursor.rowcount
        failed_set = set(failed_types)
        if failed_set == {"align"}:
            next_status = "aligning"
        elif failed_set == {"recover"}:
            next_status = "recovering"
        elif failed_set == {"repair"}:
            next_status = "repairing"
        elif failed_set:
            next_status = "building"
        else:
            next_status = selected["status"]
        conn.execute(
            "UPDATE taxonomy_versions SET status=%s,completed_at=NULL WHERE id=%s",
            (next_status, selected["id"]),
        )
        conn.commit()
        return {
            "version_id": str(selected["id"]),
            "name": selected["name"],
            "requeued_jobs": cursor.rowcount,
            "requeued_running_jobs": requeued_running,
            "status": next_status,
        }


def status(version: str | None) -> dict:
    with connect() as conn:
        selected = resolve_version(conn, version)
        jobs = conn.execute("""
          SELECT type,status,count(*) AS n FROM jobs WHERE version_id=%s GROUP BY type,status
        """, (selected["id"],)).fetchall()
        nodes = conn.execute("""
          SELECT status,count(*) AS n FROM taxonomy_nodes WHERE version_id=%s GROUP BY status
        """, (selected["id"],)).fetchall()
        embedding = conn.execute("""
          SELECT count(*) AS total,count(*) FILTER(WHERE embedding IS NOT NULL) AS completed FROM tools
        """).fetchone()
        summary = summary_document(conn, selected["id"])
    job_counts = {f"{row['type']}:{row['status']}": row["n"] for row in jobs}
    total = sum(row["n"] for row in jobs)
    completed = sum(row["n"] for row in jobs if row["status"] == "completed")
    return {
        **summary, "jobs": job_counts,
        "nodes_by_status": {row["status"]: row["n"] for row in nodes},
        "completed_jobs": completed, "known_jobs": total,
        "job_progress_percent": round(completed * 100 / max(1, total), 1),
        "embedded_tools": embedding["completed"], "embedding_total": embedding["total"],
    }


def progress_line(value: dict) -> str:
    width = 24
    percent = value["job_progress_percent"]
    filled = min(width, int(width * percent / 100))
    bar = "█" * filled + "░" * (width - filled)
    cost = float(value.get("estimated_cost_usd") or 0)
    reuse = (
        f" · reused {int(value['reused_tool_count']):,}"
        if int(value.get("reused_tool_count") or 0) else ""
    )
    return (f"[{bar}] {percent:5.1f}% · {value['status']} · jobs "
            f"{value['completed_jobs']:,}/{value['known_jobs']:,} · nodes {value['node_count']:,} · "
            f"review {value['human_review_count']:,}{reuse} · ${cost:,.4f}")


def parser() -> argparse.ArgumentParser:
    root = argparse.ArgumentParser(prog="taxonomy-platform")
    root.add_argument("--env-file", default=None)
    root.add_argument("--config", default=str(PROJECT_ROOT / "config.example.json"))
    commands = root.add_subparsers(dest="command", required=True)
    commands.add_parser("init-db")
    validate_inputs = commands.add_parser("validate-inputs")
    validate_inputs.add_argument("inputs", nargs="+")
    validate_inputs.add_argument("--stable-seconds", type=float, default=5.0)
    ingest_parser = commands.add_parser("ingest")
    ingest_parser.add_argument("inputs", nargs="+")
    ingest_parser.add_argument("--replace", action="store_true", help="delete prior platform input and runs first")
    ingest_parser.add_argument("--skip-embeddings", action="store_true")
    ingest_parser.add_argument("--chunk-size", type=int, default=500)
    run_parser = commands.add_parser("create-run")
    run_parser.add_argument("--name", required=True)
    classifier_only = commands.add_parser(
        "create-classifier-only-run",
        help="map all database tools into a supplied frozen taxonomy",
    )
    classifier_only.add_argument("--name", required=True)
    classifier_only.add_argument("--taxonomy", required=True)
    classifier_only.add_argument(
        "--reuse-assignments",
        help="reuse exact-content leaf paths exported with the supplied taxonomy",
    )
    classifier_only.add_argument("--skip-embeddings", action="store_true")
    repair_reviews = commands.add_parser(
        "repair-reviews",
        help="retry classifier-only human-review tools and allow bounded additive repairs",
    )
    repair_reviews.add_argument("--run", default="latest")
    repair_reviews.add_argument(
        "--top-n", type=int, default=2,
        help="repair only the N nodes with the largest review populations (default: 2)",
    )
    repair_reviews.add_argument(
        "--sample-size", type=int, default=200,
        help="review-tool diagnostic sample per selected node (default: 200)",
    )
    reconcile_reviews = commands.add_parser(
        "reconcile-reviews",
        help="rebuild human-review records from current assignments",
    )
    reconcile_reviews.add_argument("--run", default="latest")
    cluster_repair = commands.add_parser(
        "cluster-repair-reviews",
        help="add clustered coverage categories for high-impact unresolved nodes",
    )
    cluster_repair.add_argument("--run", default="latest")
    cluster_repair.add_argument("--target-tools", type=int, required=True)
    enqueue_embeddings = commands.add_parser(
        "enqueue-embeddings",
        help="create any missing embedding jobs for an existing run",
    )
    enqueue_embeddings.add_argument("--run", default="latest")
    prime_router = commands.add_parser(
        "prime-router-prototypes",
        help="embed verified reusable tools and refresh only category routing prototypes",
    )
    prime_router.add_argument("--run", default="latest")
    backfill_router = commands.add_parser(
        "backfill-category-vectors",
        help="add missing category embeddings to an existing frozen taxonomy",
    )
    backfill_router.add_argument("--run", default="latest")
    refresh_router = commands.add_parser(
        "refresh-category-prototypes",
        help="blend category vectors with trusted LLM assignment prototypes",
    )
    refresh_router.add_argument("--run", default="latest")
    prepare_leaf = commands.add_parser(
        "prepare-leaf-vectors",
        help="embed frozen root-to-leaf paths and build local leaf prototypes",
    )
    prepare_leaf.add_argument("--run", default="latest")
    pause_leaf = commands.add_parser(
        "pause-hierarchical-classification",
        help="pause queued classifier jobs while leased work drains for safe direct-leaf routing",
    )
    pause_leaf.add_argument("--run", default="latest")
    resume_leaf = commands.add_parser(
        "resume-hierarchical-classification",
        help="resume queued classifier jobs; ambiguous direct-leaf candidates use this LLM fallback",
    )
    resume_leaf.add_argument("--run", default="latest")
    enqueue_leaf = commands.add_parser(
        "enqueue-direct-leaf-routing",
        help="queue high-confidence direct-to-leaf vector routes after classifier jobs have drained",
    )
    enqueue_leaf.add_argument("--run", default="latest")
    rerun_parser = commands.add_parser(
        "rerun-taxonomy",
        help="replace taxonomy runs while preserving imported tools and embeddings",
    )
    rerun_parser.add_argument("--name", required=True)
    resume_parser = commands.add_parser("resume-run")
    resume_parser.add_argument("--run", default="latest")
    resume_parser.add_argument(
        "--requeue-running", action="store_true",
        help="requeue leased jobs; use only after all workers have been stopped",
    )
    bootstrap = commands.add_parser("bootstrap")
    bootstrap.add_argument("inputs", nargs="+")
    bootstrap.add_argument("--name", required=True)
    bootstrap.add_argument("--replace", action="store_true")
    bootstrap.add_argument("--skip-embeddings", action="store_true")
    bootstrap.add_argument("--chunk-size", type=int, default=500)
    worker = commands.add_parser("worker")
    worker.add_argument(
        "--types", nargs="+", choices=["control", "classify", "recover", "repair", "embed", "direct_leaf"], required=True
    )
    worker.add_argument("--once", action="store_true")
    control_pool = commands.add_parser(
        "control-pool",
        help="dynamically run one logical control worker per newly ready taxonomy node",
    )
    control_pool.add_argument("--poll-interval", type=float, default=2.0)
    control_pool.add_argument(
        "--max-workers", type=int,
        default=int(os.environ.get("CONTROL_MAX_WORKERS", "64")),
        help="maximum concurrent logical control jobs (default: CONTROL_MAX_WORKERS or 64)",
    )
    show = commands.add_parser("status")
    show.add_argument("--run", default="latest")
    show.add_argument("--watch", action="store_true")
    show.add_argument("--interval", type=float, default=5)
    export = commands.add_parser("export")
    export.add_argument("--run", default="latest")
    export.add_argument("--output", required=True)
    export.add_argument("--no-full-assignments", action="store_true")
    export.add_argument("--website")
    structural_audit_parser = commands.add_parser(
        "structural-audit",
        help="audit full-tree duplicate and cross-root reparenting candidates without changing the taxonomy",
    )
    structural_audit_parser.add_argument("--run", default="latest")
    structural_audit_parser.add_argument("--limit", type=int, default=500)
    structural_apply = commands.add_parser(
        "apply-structural-consolidation",
        help="apply only the pre-defined, definition-grounded subtree reparenting rules",
    )
    structural_apply.add_argument("--run", default="latest")
    small_leaf_audit = commands.add_parser(
        "audit-small-leaves",
        help="read-only vector audit of every small terminal category; never changes the taxonomy",
    )
    small_leaf_audit.add_argument("--run", default="latest")
    small_leaf_audit.add_argument("--max-tools", type=int, default=30)
    small_leaf_audit.add_argument("--output", required=True)
    terminal_leaf_audit = commands.add_parser(
        "audit-terminal-leaves",
        help="read-only vector screen of every terminal category, sampling only large leaves",
    )
    terminal_leaf_audit.add_argument("--run", default="latest")
    terminal_leaf_audit.add_argument("--sample-size", type=int, default=30)
    terminal_leaf_audit.add_argument("--output", required=True)
    terminal_leaf_review = commands.add_parser(
        "review-terminal-leaf-candidates",
        help="LLM semantic confirmation for high-risk leaves; read-only and never edits taxonomy",
    )
    terminal_leaf_review.add_argument("--run", default="latest")
    terminal_leaf_review.add_argument("--audit", required=True)
    terminal_leaf_review.add_argument("--output", required=True)
    terminal_leaf_review.add_argument("--fraction", type=float, default=0.05)
    terminal_leaf_review.add_argument("--sample-size", type=int, default=30)
    terminal_leaf_review.add_argument("--workers", type=int, default=16)
    global_rehome_proposal = commands.add_parser(
        "propose-global-leaf-rehoming",
        help="locally propose moves from reviewed mixed leaves into existing compatible leaves; never edits taxonomy",
    )
    global_rehome_proposal.add_argument("--run", default="latest")
    global_rehome_proposal.add_argument("--reviews", required=True)
    global_rehome_proposal.add_argument("--output", required=True)
    global_rehome_proposal.add_argument("--minimum-confidence", type=float, default=0.90)
    global_rehome_proposal.add_argument("--minimum-similarity", type=float, default=0.68)
    global_rehome_proposal.add_argument("--minimum-margin", type=float, default=0.035)
    global_rehome_proposal.add_argument("--candidate-limit", type=int, default=96)
    global_rehome_proposal.add_argument("--target-min-tools", type=int, default=2)
    global_rehome_prototypes = commands.add_parser(
        "prepare-global-leaf-rehome-prototypes",
        help="compute leaf centroids from existing tool embeddings locally; no model API call",
    )
    global_rehome_prototypes.add_argument("--run", default="latest")
    singleton_rehome_proposal = commands.add_parser(
        "propose-singleton-leaf-rehoming",
        help="locally propose only high-precision moves from singleton leaves into established leaves; never edits taxonomy",
    )
    singleton_rehome_proposal.add_argument("--run", default="latest")
    singleton_rehome_proposal.add_argument("--output", required=True)
    singleton_rehome_proposal.add_argument("--minimum-similarity", type=float, default=0.74)
    singleton_rehome_proposal.add_argument("--minimum-margin", type=float, default=0.06)
    singleton_rehome_proposal.add_argument("--candidate-limit", type=int, default=96)
    singleton_rehome_proposal.add_argument("--target-min-tools", type=int, default=2)
    global_rehome_filter = commands.add_parser(
        "filter-global-leaf-rehome-proposal",
        help="retain only rehomes whose destination leaf is independently coherent; read-only",
    )
    global_rehome_filter.add_argument("--proposal", required=True)
    global_rehome_filter.add_argument("--audit", required=True)
    global_rehome_filter.add_argument("--reviews")
    global_rehome_filter.add_argument("--output", required=True)
    global_rehome_filter.add_argument("--maximum-target-risk", type=float, default=0.45)
    global_rehome_filter.add_argument("--minimum-target-mean-similarity", type=float, default=0.55)
    global_rehome_apply = commands.add_parser(
        "apply-global-leaf-rehoming",
        help="apply a high-confidence existing-leaf rehoming proposal; never creates new nodes",
    )
    global_rehome_apply.add_argument("--run", default="latest")
    global_rehome_apply.add_argument("--proposal", required=True)
    global_rehome_apply.add_argument("--output", required=True)
    global_rehome_apply.add_argument("--minimum-similarity", type=float, default=0.68)
    global_rehome_apply.add_argument("--minimum-margin", type=float, default=0.035)
    global_rehome_apply.add_argument("--target-min-tools", type=int, default=2)
    small_leaf_remediate = commands.add_parser(
        "remediate-small-leaves",
        help="LLM-review high-risk small leaves and optionally apply only validated additive splits",
    )
    small_leaf_remediate.add_argument("--run", default="latest")
    small_leaf_remediate.add_argument("--audit", required=True)
    small_leaf_remediate.add_argument("--output", required=True)
    small_leaf_remediate.add_argument("--fraction", type=float, default=0.05)
    small_leaf_remediate.add_argument("--limit", type=int)
    small_leaf_remediate.add_argument("--workers", type=int, default=12)
    small_leaf_remediate.add_argument("--apply", action="store_true")
    small_leaf_remediate.add_argument("--min-apply-confidence", type=float, default=0.85)
    apply_small_leaf_reviews = commands.add_parser(
        "apply-small-leaf-reviews",
        help="apply a previously generated small-leaf review file without calling the model again",
    )
    apply_small_leaf_reviews.add_argument("--run", default="latest")
    apply_small_leaf_reviews.add_argument("--reviews", required=True)
    apply_small_leaf_reviews.add_argument("--output", required=True)
    apply_small_leaf_reviews.add_argument("--min-apply-confidence", type=float, default=0.85)
    return root


def main() -> None:
    args = parser().parse_args()
    load_env(args.env_file)
    settings = Settings.load(args.config)
    schema = PROJECT_ROOT / "db" / "schema.sql"
    if args.command == "init-db":
        apply_schema(schema)
        print(json.dumps({"database": "initialized"}))
    elif args.command == "validate-inputs":
        print(json.dumps(
            validate_input_stability(args.inputs, args.stable_seconds),
            ensure_ascii=False, indent=2,
        ))
    elif args.command in {"ingest", "bootstrap"}:
        apply_schema(schema)
        if args.replace:
            reset_input()
        result = ingest(args.inputs, chunk_size=args.chunk_size)
        version_id = None
        if args.command == "bootstrap":
            version_id = create_run(args.name, settings)
            result["version_id"] = version_id
        if not args.skip_embeddings:
            result["embedding_jobs_created"] = enqueue_embedding_jobs(settings, version_id)
        print(json.dumps(result, ensure_ascii=False, indent=2, default=str))
    elif args.command == "create-run":
        apply_schema(schema)
        print(create_run(args.name, settings))
    elif args.command == "create-classifier-only-run":
        apply_schema(schema)
        result = create_classifier_only_run(
            args.name,
            args.taxonomy,
            settings,
            args.reuse_assignments,
        )
        if not args.skip_embeddings:
            result["embedding_jobs_created"] = enqueue_embedding_jobs(
                settings, result["version_id"]
            )
        print(json.dumps(result, ensure_ascii=False, indent=2, default=str))
    elif args.command == "repair-reviews":
        with connect() as conn:
            selected = resolve_version(conn, args.run)
        result = enqueue_classifier_only_review_repair(
            selected["id"], args.top_n, args.sample_size
        )
        print(json.dumps(result, ensure_ascii=False, indent=2, default=str))
    elif args.command == "reconcile-reviews":
        with connect() as conn:
            selected = resolve_version(conn, args.run)
        print(json.dumps(
            reconcile_classifier_only_review_buffer(selected["id"]),
            ensure_ascii=False, indent=2, default=str,
        ))
    elif args.command == "cluster-repair-reviews":
        with connect() as conn:
            selected = resolve_version(conn, args.run)
        print(json.dumps(
            enqueue_cluster_coverage_repair(selected["id"], args.target_tools),
            ensure_ascii=False, indent=2, default=str,
        ))
    elif args.command == "structural-audit":
        print(json.dumps(
            structural_audit(args.run, args.limit),
            ensure_ascii=False, indent=2, default=str,
        ))
    elif args.command == "apply-structural-consolidation":
        print(json.dumps(
            apply_high_confidence_consolidation(args.run),
            ensure_ascii=False, indent=2, default=str,
        ))
    elif args.command == "audit-small-leaves":
        print(json.dumps(
            audit_small_leaves(args.run, args.output, args.max_tools),
            ensure_ascii=False, indent=2, default=str,
        ))
    elif args.command == "audit-terminal-leaves":
        print(json.dumps(
            audit_all_terminal_leaves(args.run, args.output, args.sample_size),
            ensure_ascii=False, indent=2, default=str,
        ))
    elif args.command == "review-terminal-leaf-candidates":
        print(json.dumps(
            review_terminal_leaf_candidates(
                args.run, args.audit, args.output, settings,
                args.fraction, args.sample_size, args.workers,
            ),
            ensure_ascii=False, indent=2, default=str,
        ))
    elif args.command == "propose-global-leaf-rehoming":
        print(json.dumps(
            propose_global_leaf_rehoming(
                args.run, args.reviews, args.output,
                args.minimum_confidence, args.minimum_similarity, args.minimum_margin,
                args.candidate_limit, args.target_min_tools,
            ),
            ensure_ascii=False, indent=2, default=str,
        ))
    elif args.command == "prepare-global-leaf-rehome-prototypes":
        print(json.dumps(
            prepare_global_rehome_prototypes(args.run),
            ensure_ascii=False, indent=2, default=str,
        ))
    elif args.command == "propose-singleton-leaf-rehoming":
        print(json.dumps(
            propose_singleton_leaf_rehoming(
                args.run, args.output, args.minimum_similarity, args.minimum_margin,
                args.candidate_limit, args.target_min_tools,
            ),
            ensure_ascii=False, indent=2, default=str,
        ))
    elif args.command == "filter-global-leaf-rehome-proposal":
        print(json.dumps(
            filter_global_leaf_rehome_proposal(
                args.proposal, args.audit, args.output, args.reviews,
                args.maximum_target_risk, args.minimum_target_mean_similarity,
            ),
            ensure_ascii=False, indent=2, default=str,
        ))
    elif args.command == "apply-global-leaf-rehoming":
        print(json.dumps(
            apply_global_leaf_rehoming(
                args.run, args.proposal, args.output,
                args.minimum_similarity, args.minimum_margin, args.target_min_tools,
            ),
            ensure_ascii=False, indent=2, default=str,
        ))
    elif args.command == "remediate-small-leaves":
        print(json.dumps(
            remediate_high_risk_small_leaves(
                args.run, args.audit, args.output, settings,
                args.fraction, args.limit, args.workers, args.apply,
                args.min_apply_confidence,
            ),
            ensure_ascii=False, indent=2, default=str,
        ))
    elif args.command == "apply-small-leaf-reviews":
        print(json.dumps(
            apply_small_leaf_review_file(
                args.run, args.reviews, args.output, args.min_apply_confidence,
            ),
            ensure_ascii=False, indent=2, default=str,
        ))
    elif args.command == "enqueue-embeddings":
        with connect() as conn:
            selected = resolve_version(conn, args.run)
        result = {
            "version_id": str(selected["id"]),
            "embedding_jobs_created": enqueue_embedding_jobs(settings, selected["id"]),
        }
        print(json.dumps(result, ensure_ascii=False, indent=2, default=str))
    elif args.command == "prime-router-prototypes":
        with connect() as conn:
            selected = resolve_version(conn, args.run)
        result = {
            "version_id": str(selected["id"]),
            "reuse_embedding_jobs_created": enqueue_reuse_embedding_jobs(settings, selected["id"]),
        }
        print(json.dumps(result, ensure_ascii=False, indent=2, default=str))
    elif args.command == "backfill-category-vectors":
        print(json.dumps(
            backfill_category_vectors(args.run, settings),
            ensure_ascii=False, indent=2, default=str,
        ))
    elif args.command == "refresh-category-prototypes":
        print(json.dumps(
            refresh_category_prototypes(args.run, settings),
            ensure_ascii=False, indent=2, default=str,
        ))
    elif args.command == "prepare-leaf-vectors":
        apply_schema(schema)
        print(json.dumps(
            prepare_leaf_vectors(args.run, settings),
            ensure_ascii=False, indent=2, default=str,
        ))
    elif args.command == "pause-hierarchical-classification":
        print(json.dumps(
            pause_hierarchical_classification(args.run),
            ensure_ascii=False, indent=2, default=str,
        ))
    elif args.command == "resume-hierarchical-classification":
        print(json.dumps(
            resume_hierarchical_classification(args.run),
            ensure_ascii=False, indent=2, default=str,
        ))
    elif args.command == "enqueue-direct-leaf-routing":
        print(json.dumps(
            enqueue_direct_leaf_jobs(args.run, settings),
            ensure_ascii=False, indent=2, default=str,
        ))
    elif args.command == "rerun-taxonomy":
        apply_schema(schema)
        result = reset_taxonomy_state()
        version_id = create_run(args.name, settings)
        result["version_id"] = version_id
        result["embedding_jobs_created"] = enqueue_embedding_jobs(settings, version_id)
        print(json.dumps(result, ensure_ascii=False, indent=2, default=str))
    elif args.command == "resume-run":
        print(json.dumps(
            resume_run(args.run, args.requeue_running),
            ensure_ascii=False, indent=2, default=str,
        ))
    elif args.command == "worker":
        types = []
        for item in args.types:
            types.extend(CONTROL_JOB_TYPES if item == "control" else [item])
        selected_types = sorted(set(types))
        run_worker(
            selected_types,
            settings,
            once=args.once,
            ready_control=set(selected_types) == set(CONTROL_JOB_TYPES),
        )
    elif args.command == "control-pool":
        run_dynamic_control_pool(
            settings, max(0.25, args.poll_interval), args.max_workers
        )
    elif args.command == "status":
        while True:
            try:
                value = status(args.run)
            except psycopg.OperationalError:
                if not args.watch:
                    raise
                print(
                    "\rPostgreSQL is at its connection limit; status will retry...",
                    end="", flush=True,
                )
                time.sleep(max(1, args.interval))
                continue
            if not args.watch:
                print(json.dumps(value, ensure_ascii=False, indent=2, default=str))
                break
            print("\r" + progress_line(value), end="", flush=True)
            if value["status"] in {"review_ready", "completed", "failed"}:
                print()
                tokens = int(value["prompt_tokens"]) + int(value["completion_tokens"])
                print(f"Servers: {int(value['server_count']):,} · Runtime: {float(value['elapsed_seconds']) / 3600:.2f} h · "
                      f"Tokens: {tokens:,} ({int(value['cached_prompt_tokens']):,} cached input) · "
                      f"Estimated cost: ${float(value['estimated_cost_usd']):,.4f}")
                break
            time.sleep(max(1, args.interval))
    elif args.command == "export":
        result = export_version(args.run, args.output, not args.no_full_assignments)
        if args.website:
            result["website_files"] = sync_website(args.output, args.website)
        print(json.dumps(result, ensure_ascii=False, indent=2, default=str))


if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        print("\nStopped.", file=sys.stderr)
