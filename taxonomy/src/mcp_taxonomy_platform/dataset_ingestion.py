from __future__ import annotations
import hashlib, json
from pathlib import Path
import time
from typing import Iterable
from .postgres_database import connect
from .tool_input_quality_filter import semantic_quality_reason


def _postgres_text(value) -> str:
    """Preserve malformed source text without sending PostgreSQL a NUL byte."""
    return str(value).replace("\x00", "\ufffd")


def _postgres_json(value):
    if isinstance(value, dict):
        return {_postgres_text(key): _postgres_json(item) for key, item in value.items()}
    if isinstance(value, list):
        return [_postgres_json(item) for item in value]
    if isinstance(value, str):
        return _postgres_text(value)
    return value

def input_files(values: Iterable[str]) -> list[Path]:
    result=[]
    for value in values:
        path=Path(value)
        if path.is_dir(): result.extend(sorted(path.rglob("*.jsonl")))
        elif path.suffix.lower()==".jsonl": result.append(path)
        else: raise ValueError(f"Expected JSONL file or directory: {path}")
    return sorted(set(p.resolve() for p in result))


def validate_input_stability(inputs: list[str], stable_seconds: float = 5.0) -> dict:
    if stable_seconds < 0:
        raise ValueError("stable_seconds must be non-negative")
    files = input_files(inputs)
    if not files:
        raise ValueError("No JSONL files found")
    before = {str(path): (path.stat().st_size, path.stat().st_mtime_ns) for path in files}
    if stable_seconds:
        time.sleep(stable_seconds)
    after = {str(path): (path.stat().st_size, path.stat().st_mtime_ns) for path in files}
    changed = [path for path in before if before[path] != after[path]]
    if changed:
        raise ValueError(f"Input files are still changing: {changed}")
    return {
        "files": len(files),
        "total_bytes": sum(size for size, _ in after.values()),
        "stable_seconds": stable_seconds,
        "manifest": [
            {"path": path, "bytes": after[path][0], "mtime_ns": after[path][1]}
            for path in sorted(after)
        ],
    }

def records(path: Path):
    with path.open(encoding="utf-8") as handle:
        for line_no,line in enumerate(handle,1):
            if not line.strip(): continue
            value=json.loads(line)
            if not isinstance(value,dict): raise ValueError(f"{path}:{line_no}: expected object")
            yield line_no,value

def normalize(value: dict, source: Path, line_no: int):
    name=_postgres_text(value.get("name") or value.get("tool_name") or "").strip()
    raw_tool_id=_postgres_text(value.get("id") or value.get("tool_id") or "").strip()
    description=_postgres_text(value.get("description") or "").strip()
    signature=value.get("function_signature") or value.get("signature")
    if not signature:
        signature=""
    elif not isinstance(signature,str): signature=json.dumps(_postgres_json(signature),ensure_ascii=False,separators=(",",":"))
    signature = _postgres_text(signature)
    server = value.get("server") or value.get("server_name") or value.get("server_id")
    server = _postgres_text(server).strip() if server else None
    marketplace = (value.get("marketplace") or value.get("marketplace_name")
                   or value.get("source_marketplace"))
    marketplace = _postgres_text(marketplace).strip() if marketplace else None
    if raw_tool_id:
        tool_id = f"{server}::{raw_tool_id}" if server else raw_tool_id
    else:
        digest=hashlib.sha256(f"{server or ''}:{name}:{signature}".encode()).hexdigest()[:24]
        tool_id=f"generated::{digest}"
    return tool_id, name, str(signature), description, server, marketplace

def ingest(inputs: list[str], chunk_size: int=500) -> dict:
    if chunk_size < 1:
        raise ValueError("chunk_size must be positive")
    files=input_files(inputs); included=excluded=0
    excluded_by_reason: dict[str, int] = {}
    with connect() as conn:
        for path in files:
            batch=[]; rejected=[]
            for line_no,value in records(path):
                tool_id,name,signature,description,server,marketplace=normalize(value,path,line_no)
                reason = semantic_quality_reason(signature, description)
                if reason:
                    rejected.append((tool_id,json.dumps(_postgres_json(value),ensure_ascii=False),reason,str(path))); excluded+=1
                    excluded_by_reason[reason] = excluded_by_reason.get(reason, 0) + 1
                else:
                    digest=hashlib.sha256((signature+"\n"+description).encode()).hexdigest()
                    batch.append((tool_id,name,signature,description,digest,str(path),server,marketplace)); included+=1
                if len(batch)+len(rejected)>=chunk_size:
                    _flush(conn,batch,rejected); batch=[]; rejected=[]
            _flush(conn,batch,rejected)
        totals = conn.execute("""SELECT count(*) AS tools,
          count(DISTINCT server_name) FILTER (WHERE server_name IS NOT NULL) AS servers FROM tools""").fetchone()
    return {"files":len(files),"processed_eligible":included,
            "processed_with_description":included,
            "excluded_total":excluded,"excluded_by_reason":excluded_by_reason,
            "excluded_missing_description":excluded_by_reason.get("missing_description", 0),
            "excluded_missing_signature":excluded_by_reason.get("missing_signature", 0),
            "excluded_missing_both":excluded_by_reason.get("missing_signature_and_description", 0),
            "excluded_insufficient_semantic_information":excluded_by_reason.get("insufficient_semantic_information", 0),
            "database_tools":totals["tools"],"database_servers":totals["servers"]}

def _flush(conn, batch, rejected):
    # psycopg 3 exposes executemany() on cursors, not connections.
    with conn.cursor() as cursor:
        if batch:
            cursor.executemany("""INSERT INTO tools(id,name,function_signature,description,content_hash,source_file,server_name,marketplace)
              VALUES(%s,%s,%s,%s,%s,%s,%s,%s) ON CONFLICT(id) DO UPDATE SET name=excluded.name,
              function_signature=excluded.function_signature,
              description=excluded.description,content_hash=excluded.content_hash,source_file=excluded.source_file,
              server_name=excluded.server_name,
              marketplace=excluded.marketplace,
              embedding=CASE WHEN tools.content_hash=excluded.content_hash THEN tools.embedding ELSE NULL END,
              updated_at=now()
              WHERE tools.content_hash IS DISTINCT FROM excluded.content_hash
                 OR tools.name IS DISTINCT FROM excluded.name
                 OR tools.server_name IS DISTINCT FROM excluded.server_name
                 OR tools.marketplace IS DISTINCT FROM excluded.marketplace""", batch)
        if rejected:
            cursor.executemany("""INSERT INTO excluded_tools(id,raw_record,reason,source_file) VALUES(%s,%s::jsonb,%s,%s)
              ON CONFLICT(id) DO UPDATE SET raw_record=excluded.raw_record,reason=excluded.reason,source_file=excluded.source_file""", rejected)
    conn.commit()
