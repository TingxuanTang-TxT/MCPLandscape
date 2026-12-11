from __future__ import annotations

import argparse

import uvicorn
from fastapi import FastAPI, HTTPException, Query
from fastapi.middleware.cors import CORSMiddleware

from .postgres_database import connect
from .taxonomy_exporter import resolve_version, summary_document, taxonomy_document


app = FastAPI(title="MCP Taxonomy Platform API")
app.add_middleware(CORSMiddleware, allow_origins=["http://127.0.0.1:8000", "http://localhost:8000"],
                   allow_methods=["GET"], allow_headers=["*"])


@app.get("/health")
def health():
    with connect() as conn:
        conn.execute("SELECT 1")
    return {"status": "ok"}


@app.get("/api/runs")
def runs():
    with connect() as conn:
        rows = conn.execute("""
          SELECT id,name,status,created_at,completed_at FROM taxonomy_versions ORDER BY created_at DESC LIMIT 100
        """).fetchall()
    return [dict(row) for row in rows]


@app.get("/api/taxonomy/{version}")
def taxonomy(version: str):
    try:
        with connect() as conn:
            selected = resolve_version(conn, version)
            return taxonomy_document(conn, selected["id"])
    except ValueError as exc:
        raise HTTPException(404, str(exc)) from exc


@app.get("/api/summary/{version}")
def summary(version: str):
    try:
        with connect() as conn:
            selected = resolve_version(conn, version)
            return summary_document(conn, selected["id"])
    except ValueError as exc:
        raise HTTPException(404, str(exc)) from exc


@app.get("/api/tools/search")
def search_tools(q: str = Query(min_length=2, max_length=200), limit: int = Query(50, ge=1, le=200)):
    term = f"%{q}%"
    with connect() as conn:
        rows = conn.execute("""
          SELECT id,name,function_signature,description,server_name,marketplace FROM tools
          WHERE name ILIKE %s OR function_signature ILIKE %s OR description ILIKE %s
          ORDER BY CASE WHEN name ILIKE %s THEN 0 ELSE 1 END,name LIMIT %s
        """, (term, term, term, term, limit)).fetchall()
    return [dict(row) for row in rows]


@app.get("/api/tools/explore")
def explore_tools(
    q: str = Query(default="", max_length=200),
    limit: int = Query(30, ge=1, le=50),
    offset: int = Query(0, ge=0, le=10_000),
):
    """Return a bounded page of real tools for the public Explore view.

    This endpoint intentionally returns only a small page and has no bulk-export
    mode.  It keeps the public UI responsive while querying the canonical tools
    table rather than a handcrafted website fixture.
    """
    query = q.strip()
    if query and len(query) < 2:
        raise HTTPException(422, "Search queries must contain at least two characters.")

    fetch_limit = limit + 1
    with connect() as conn:
        if query:
            term = f"%{query}%"
            rows = conn.execute(
                """
                SELECT id, name,
                       LEFT(function_signature, 1600) AS function_signature,
                       LEFT(description, 2400) AS description,
                       server_name, marketplace
                FROM tools
                WHERE name ILIKE %s
                   OR function_signature ILIKE %s
                   OR description ILIKE %s
                   OR server_name ILIKE %s
                ORDER BY CASE WHEN name ILIKE %s THEN 0 ELSE 1 END,
                         name NULLS LAST, id
                LIMIT %s OFFSET %s
                """,
                (term, term, term, term, term, fetch_limit, offset),
            ).fetchall()
        else:
            rows = conn.execute(
                """
                SELECT id, name,
                       LEFT(function_signature, 1600) AS function_signature,
                       LEFT(description, 2400) AS description,
                       server_name, marketplace
                FROM tools
                ORDER BY name NULLS LAST, id
                LIMIT %s OFFSET %s
                """,
                (fetch_limit, offset),
            ).fetchall()

    has_more = len(rows) > limit
    items = [dict(row) for row in rows[:limit]]
    return {
        "items": items,
        "next_offset": offset + len(items) if has_more else None,
        "query": query,
    }


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=8081)
    args = parser.parse_args()
    uvicorn.run("mcp_taxonomy_platform.taxonomy_web_api:app", host=args.host, port=args.port)
