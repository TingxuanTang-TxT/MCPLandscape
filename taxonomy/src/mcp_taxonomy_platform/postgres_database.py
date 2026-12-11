from __future__ import annotations

from contextlib import contextmanager
import json
import os
from pathlib import Path
from typing import Any, Iterator

import psycopg
from pgvector.psycopg import register_vector
from psycopg.rows import dict_row

from .usage_pricing import estimate_usage_cost


def database_url() -> str:
    value = os.environ.get("DATABASE_URL")
    if not value:
        raise RuntimeError("DATABASE_URL is required")
    return value


@contextmanager
def connect() -> Iterator[psycopg.Connection]:
    with psycopg.connect(database_url(), row_factory=dict_row) as conn:
        try:
            register_vector(conn)
        except psycopg.errors.UndefinedObject:
            conn.rollback()
        yield conn


def apply_schema(path: str | Path) -> None:
    sql = Path(path).read_text(encoding="utf-8")
    with psycopg.connect(database_url(), autocommit=True) as conn:
        conn.execute(sql)


def claim_job(conn, worker_id: str, types: list[str], lease_seconds: int) -> dict[str, Any] | None:
    row = conn.execute("""
      WITH candidate AS (
        SELECT j.id FROM jobs j
        LEFT JOIN taxonomy_versions v ON v.id=j.version_id
        WHERE j.type = ANY(%s) AND j.available_at <= now()
          AND (j.version_id IS NULL OR v.status IN ('building','recovering','aligning','repairing'))
          AND (j.status='queued' OR (j.status='running' AND j.lease_until < now()))
          AND j.attempt < j.max_attempts
        ORDER BY j.id FOR UPDATE OF j SKIP LOCKED LIMIT 1
      )
      UPDATE jobs j SET status='running', leased_by=%s,
        lease_until=now()+(%s||' seconds')::interval, attempt=attempt+1, updated_at=now()
      FROM candidate WHERE j.id=candidate.id RETURNING j.*
    """, (types, worker_id, lease_seconds)).fetchone()
    conn.commit()
    return row


def claim_ready_control_job(conn, worker_id: str, lease_seconds: int) -> dict[str, Any] | None:
    """Claim any ready control-plane job, preferring shallower nodes.

    A child becomes eligible as soon as its own parent has been materialized;
    unfinished nodes elsewhere at the same or a shallower depth do not block it.
    """
    row = conn.execute("""
      WITH candidate AS (
        SELECT j.id
        FROM jobs j
        JOIN taxonomy_versions v ON v.id=j.version_id
        LEFT JOIN taxonomy_nodes n ON n.id=j.node_id
        WHERE j.type=ANY(%s)
          AND v.status IN ('building','recovering','aligning')
          AND j.available_at<=now()
          AND (j.status='queued' OR (j.status='running' AND j.lease_until<now()))
          AND j.attempt<j.max_attempts
        ORDER BY n.depth NULLS LAST,j.id
        FOR UPDATE OF j SKIP LOCKED
        LIMIT 1
      )
      UPDATE jobs j SET status='running',leased_by=%s,
        lease_until=now()+(%s||' seconds')::interval,attempt=attempt+1,updated_at=now()
      FROM candidate WHERE j.id=candidate.id RETURNING j.*
    """, (
        ["control", "materialize", "align", "prototype"],
        worker_id,
        lease_seconds,
    )).fetchone()
    conn.commit()
    return row


def ready_control_capacity(conn) -> dict[str, int | None]:
    """Return all immediately claimable control jobs across independent branches."""
    row = conn.execute("""
      WITH claimable AS (
        SELECT j.id,j.node_id,n.depth
        FROM jobs j
        JOIN taxonomy_versions v ON v.id=j.version_id
        LEFT JOIN taxonomy_nodes n ON n.id=j.node_id
        WHERE j.type=ANY(%s)
          AND v.status IN ('building','recovering','aligning')
          AND j.available_at<=now()
          AND (j.status='queued' OR (j.status='running' AND j.lease_until<now()))
          AND j.attempt<j.max_attempts
      )
      SELECT
        (SELECT count(*) FROM claimable) AS claimable,
        (SELECT min(depth) FROM claimable) AS depth,
        (SELECT count(DISTINCT node_id) FROM claimable) AS nodes
    """, (
        ["control", "materialize", "align", "prototype"],
    )).fetchone()
    return {
        "claimable": int(row["claimable"]),
        "depth": int(row["depth"]) if row["depth"] is not None else None,
        "nodes": int(row["nodes"]),
    }


def finish_job(conn, job_id: int) -> None:
    conn.execute("UPDATE jobs SET status='completed',lease_until=NULL,updated_at=now() WHERE id=%s", (job_id,))
    conn.commit()


def fail_job(conn, job_id: int, error: str) -> str:
    row = conn.execute("""
      UPDATE jobs SET status=CASE WHEN attempt>=max_attempts THEN 'failed' ELSE 'queued' END,
        lease_until=NULL,last_error=%s,updated_at=now() WHERE id=%s RETURNING status
    """, (error[:4000], job_id)).fetchone()
    conn.commit()
    return row["status"]


def defer_job(conn, job_id: int, seconds: int, reason: str) -> None:
    conn.execute("""
      UPDATE jobs SET status='queued',attempt=greatest(0,attempt-1),lease_until=NULL,
        available_at=now()+(%s||' seconds')::interval,last_error=%s,updated_at=now() WHERE id=%s
    """, (seconds, reason[:4000], job_id))
    conn.commit()


def audit(conn, version_id, node_id, agent: str, event: str, payload: Any) -> None:
    conn.execute(
        "INSERT INTO audit_events(version_id,node_id,agent,event,payload) VALUES(%s,%s,%s,%s,%s::jsonb)",
        (version_id, node_id, agent, event, json.dumps(payload, ensure_ascii=False)),
    )


def record_usage(conn, rows, version_id=None, node_id=None, job_id=None, settings=None) -> None:
    for row in rows:
        cost = estimate_usage_cost(row, settings)
        conn.execute("""
          INSERT INTO api_usage(version_id,node_id,job_id,operation,model,prompt_tokens,
            cached_prompt_tokens,completion_tokens,estimated_cost_usd)
          VALUES(%s,%s,%s,%s,%s,%s,%s,%s,%s)
        """, (version_id, node_id, job_id, row.operation, row.model, row.prompt_tokens,
              row.cached_prompt_tokens, row.completion_tokens, cost))
