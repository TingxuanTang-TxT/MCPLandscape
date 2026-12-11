from __future__ import annotations

from copy import deepcopy
import json
from pathlib import Path
import re


def _slug(value: str) -> str:
    result = re.sub(r"[^a-z0-9]+", "_", value.casefold()).strip("_")
    if not result:
        raise ValueError(f"Cannot create a category key from {value!r}")
    return result


def _text(value, field: str, path: str) -> str:
    result = str(value or "").strip()
    if not result:
        raise ValueError(f"Taxonomy node {path} is missing {field}")
    return result


def _normalize_node(raw: dict, path: str, sibling_keys: set[str]) -> dict:
    if not isinstance(raw, dict):
        raise ValueError(f"Taxonomy node {path} must be a JSON object")
    name = _text(raw.get("name"), "name", path)
    definition = _text(raw.get("definition"), "definition", path)
    key = str(raw.get("category_key") or raw.get("key") or _slug(name)).strip()
    if not key:
        raise ValueError(f"Taxonomy node {path} has an empty category key")
    if key in sibling_keys:
        raise ValueError(f"Duplicate sibling category key {key!r} below {path}")
    sibling_keys.add(key)

    raw_children = raw.get("children") or []
    if not isinstance(raw_children, list):
        raise ValueError(f"Taxonomy node {path}/{name} children must be a list")
    child_keys: set[str] = set()
    children = [
        _normalize_node(child, f"{path}/{name}[{index}]", child_keys)
        for index, child in enumerate(raw_children)
    ]
    if len(children) == 1:
        raise ValueError(
            f"Internal taxonomy node {path}/{name} has only one child; collapse unary branches first"
        )
    dimension_name = str(raw.get("splitting_dimension") or raw.get("dimension_name") or "").strip()
    dimension_definition = str(
        raw.get("dimension_definition") or raw.get("splitting_dimension_definition") or ""
    ).strip()
    if children and not dimension_name:
        raise ValueError(f"Internal taxonomy node {path}/{name} is missing splitting_dimension")
    if children and not dimension_definition:
        raise ValueError(f"Internal taxonomy node {path}/{name} is missing dimension_definition")
    return {
        "category_key": key,
        "name": name,
        "definition": definition,
        "splitting_dimension": dimension_name or None,
        "dimension_definition": dimension_definition or None,
        "semantic_rank": str(raw.get("semantic_rank") or "").strip() or None,
        "children": children,
    }


def load_supplied_taxonomy(path: str | Path) -> dict:
    """Load and validate an exported nested taxonomy without trusting its IDs/counts."""
    source = Path(path).expanduser().resolve()
    document = json.loads(source.read_text(encoding="utf-8"))
    if not isinstance(document, dict):
        raise ValueError("Supplied taxonomy must be a JSON object")
    raw_root = document.get("root", document)
    root = _normalize_node(raw_root, "root", set())
    if not root["children"]:
        raise ValueError("Supplied taxonomy root must contain at least one category")
    ranks = document.get("semantic_ranks") or []
    if not isinstance(ranks, list):
        raise ValueError("semantic_ranks must be a list")
    return {
        "source": str(source),
        "name": str(document.get("name") or source.stem),
        "semantic_ranks": deepcopy(ranks),
        "root": root,
    }


def node_design(node: dict, source: str) -> dict | None:
    """Synthesize the frozen Classifier design represented by direct children."""
    if not node["children"]:
        return None
    categories = []
    for child in node["children"]:
        definition = child["definition"]
        categories.append({
            "key": child["category_key"],
            "name": child["name"],
            "definition": definition,
            "inclusion_criteria": definition,
            "exclusion_criteria": "Exclude tools better matched by another sibling category.",
        })
    return {
        "dimension_name": node["splitting_dimension"],
        "dimension_definition": node["dimension_definition"],
        "rationale": f"Frozen classifier-only taxonomy loaded from {Path(source).name}.",
        "terminal": False,
        "categories": categories,
        "classifier_only": True,
        "fixed_source": source,
    }
