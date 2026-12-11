from __future__ import annotations

import hashlib
import json
from pathlib import Path


SEED_RECORD_TYPE = "taxonomy_assignment_reuse"
SEED_SCHEMA_VERSION = 1


def _canonical_node(node: dict) -> dict:
    """Return only the taxonomy semantics that make an assignment path valid."""
    children = sorted(
        (_canonical_node(child) for child in node.get("children", [])),
        key=lambda child: child["category_key"],
    )
    return {
        "category_key": str(node.get("category_key") or node.get("key") or ""),
        "name": str(node.get("name") or ""),
        "definition": str(node.get("definition") or ""),
        "splitting_dimension": str(
            node.get("splitting_dimension") or node.get("dimension_name") or ""
        ),
        "dimension_definition": str(node.get("dimension_definition") or ""),
        "semantic_rank": str(node.get("semantic_rank") or ""),
        "children": children,
    }


def taxonomy_fingerprint(root: dict) -> str:
    """Fingerprint a tree independently of run IDs, counts, status, and child order."""
    payload = json.dumps(
        _canonical_node(root),
        ensure_ascii=False,
        sort_keys=True,
        separators=(",", ":"),
    ).encode("utf-8")
    return hashlib.sha256(payload).hexdigest()


def read_seed_metadata(path: str | Path) -> dict:
    source = Path(path).expanduser().resolve()
    with source.open(encoding="utf-8") as handle:
        first = handle.readline()
    if not first.strip():
        raise ValueError(f"Reusable-assignment file is empty: {source}")
    try:
        metadata = json.loads(first)
    except json.JSONDecodeError as exc:
        raise ValueError(f"Invalid reusable-assignment metadata: {exc}") from exc
    if metadata.get("record_type") != SEED_RECORD_TYPE:
        raise ValueError("Reusable-assignment file has an invalid metadata record")
    if int(metadata.get("schema_version") or 0) != SEED_SCHEMA_VERSION:
        raise ValueError(
            f"Unsupported reusable-assignment schema: {metadata.get('schema_version')!r}"
        )
    if not str(metadata.get("taxonomy_fingerprint") or ""):
        raise ValueError("Reusable-assignment metadata is missing taxonomy_fingerprint")
    return {**metadata, "source": str(source)}


def iter_seed_assignments(path: str | Path):
    source = Path(path).expanduser().resolve()
    with source.open(encoding="utf-8") as handle:
        next(handle, None)  # metadata was validated separately
        for line_number, line in enumerate(handle, 2):
            if not line.strip():
                continue
            try:
                record = json.loads(line)
            except json.JSONDecodeError as exc:
                raise ValueError(
                    f"Invalid reusable assignment on line {line_number}: {exc}"
                ) from exc
            if record.get("record_type") != "assignment":
                raise ValueError(
                    f"Unexpected reusable-assignment record on line {line_number}"
                )
            yield line_number, record
