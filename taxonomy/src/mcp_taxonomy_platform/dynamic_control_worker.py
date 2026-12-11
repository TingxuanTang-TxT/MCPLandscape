from __future__ import annotations

import sys
import threading
import time
import uuid

from .bfs_orchestration_engine import run_claimed_job
from .platform_settings import Settings
from .postgres_database import claim_ready_control_job, connect


def _execute_safely(job: dict, settings: Settings) -> None:
    try:
        run_claimed_job(job, settings, raise_errors=True)
    except Exception as exc:  # The leased job has already recorded/requeued the failure.
        print(f"Control worker failed: {exc}", file=sys.stderr, flush=True)


def _claim_ready(settings: Settings, limit: int) -> list[dict]:
    """Claim at most ``limit`` jobs so the control plane cannot exhaust PostgreSQL."""
    jobs = []
    if limit <= 0:
        return jobs
    with connect() as conn:
        for _ in range(limit):
            worker_id = f"dynamic-control-{uuid.uuid4().hex[:10]}"
            job = claim_ready_control_job(conn, worker_id, settings.job_lease_seconds)
            if job is None:
                break
            jobs.append(dict(job))
    return jobs


def run_dynamic_control_pool(settings: Settings, poll_interval: float = 2.0,
                             max_workers: int = 64) -> None:
    """Continuously start one logical worker for every newly ready node.

    Materializing one parent immediately makes its children eligible. Jobs are
    claimed shallowest-first, but independent branches and different depths may
    overlap; there is intentionally no whole-layer barrier.
    """
    if max_workers < 1:
        raise ValueError("control max_workers must be positive")
    active: set[threading.Thread] = set()
    was_idle = False
    while True:
        active = {thread for thread in active if thread.is_alive()}
        capacity = max_workers - len(active)
        jobs = _claim_ready(settings, capacity)
        if jobs:
            print(
                f"Control pool starting {len(jobs):,} newly ready worker(s); "
                f"{len(active) + len(jobs):,}/{max_workers:,} logical control "
                "worker(s) active.",
                flush=True,
            )
            was_idle = False
            for job in jobs:
                thread = threading.Thread(
                    target=_execute_safely,
                    args=(job, settings),
                    name=f"taxonomy-control-{job['id']}",
                    daemon=True,
                )
                active.add(thread)
                thread.start()
        elif not active and not was_idle:
            print("Control pool waiting for newly ready nodes.", flush=True)
            was_idle = True
        time.sleep(max(0.25, poll_interval))
