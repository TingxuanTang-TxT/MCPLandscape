from __future__ import annotations

from copy import deepcopy
from functools import lru_cache
from pathlib import Path
import re


def _slug(value: str) -> str:
    key = re.sub(r"[^a-z0-9]+", "_", value.casefold()).strip("_")
    if not key:
        raise ValueError(f"Cannot create category key from {value!r}")
    return key


def _section(markdown: str, heading: str) -> str:
    match = re.search(
        rf"^## {re.escape(heading)}\s*$\n(.*?)(?=^##\s|\Z)",
        markdown,
        flags=re.MULTILINE | re.DOTALL,
    )
    if not match:
        raise ValueError(f"Missing {heading} section in fixed taxonomy")
    return match.group(1)


def _dimension(section: str) -> tuple[str, str]:
    match = re.search(r"\*\*Dimension:\*\*\s*(.+)", section)
    if not match:
        raise ValueError("Fixed taxonomy layer is missing its Dimension declaration")
    value = match.group(1).strip()
    parts = re.split(r"\s+[—–-]\s+", value, maxsplit=1)
    return parts[0].strip(), (parts[1].strip() if len(parts) == 2 else parts[0].strip())


def _table(section: str, columns: int) -> list[list[str]]:
    rows = []
    for raw in section.splitlines():
        line = raw.strip()
        if not line.startswith("|"):
            continue
        cells = [cell.strip() for cell in line.strip("|").split("|")]
        if len(cells) != columns or all(re.fullmatch(r":?-+:?", cell) for cell in cells):
            continue
        rows.append(cells)
    if rows:
        rows = rows[1:]  # header
    if not rows:
        raise ValueError("Fixed taxonomy layer contains no category rows")
    return rows


def _category(name: str, definition: str, layer_name: str) -> dict:
    return {
        "key": _slug(name),
        "name": name,
        "definition": definition,
        "inclusion_criteria": definition,
        "exclusion_criteria": f"Exclude tools whose primary purpose is better covered by another {layer_name} category.",
    }


def _design(rank: str, dimension_name: str, dimension_definition: str, categories: list[dict], source: str) -> dict:
    keys = [category["key"] for category in categories]
    if len(keys) < 2 or len(keys) != len(set(keys)):
        raise ValueError(f"{rank} fixed categories must contain at least two unique keys")
    return {
        "dimension_name": dimension_name,
        "dimension_definition": dimension_definition,
        "rationale": f"Fixed {rank} taxonomy loaded from {source}.",
        "terminal": False,
        "categories": categories,
        "fixed_rank": rank,
        "fixed_source": source,
    }


@lru_cache(maxsize=8)
def _load(path_string: str) -> dict:
    path = Path(path_string).expanduser().resolve()
    markdown = path.read_text(encoding="utf-8")
    layer_one_section = _section(markdown, "Layer 1")
    layer_two_section = _section(markdown, "Layer 2")
    layer_one_dimension = _dimension(layer_one_section)
    layer_two_dimension = _dimension(layer_two_section)

    layer_one_rows = _table(layer_one_section, 2)
    layer_one_categories = [
        _category(name, definition, "Layer 1") for name, definition in layer_one_rows
    ]
    layer_one_names = {category["name"]: category["key"] for category in layer_one_categories}

    layer_two_by_parent: dict[str, list[dict]] = {key: [] for key in layer_one_names.values()}
    for parent_name, name, definition in _table(layer_two_section, 3):
        parent_key = layer_one_names.get(parent_name)
        if parent_key is None:
            raise ValueError(f"Layer 2 references unknown Layer 1 category: {parent_name}")
        layer_two_by_parent[parent_key].append(_category(name, definition, "Layer 2"))
    dynamic_layer_two_parents = {
        key for name, key in layer_one_names.items() if name.casefold() == "other"
    }
    empty = [
        name for name, key in layer_one_names.items()
        if not layer_two_by_parent[key] and key not in dynamic_layer_two_parents
    ]
    if empty:
        raise ValueError(f"Layer 1 categories without Layer 2 children: {empty}")

    return {
        "source": str(path),
        "ranks": [
            {"rank": "R0", "name": layer_one_dimension[0], "definition": layer_one_dimension[1]},
            {"rank": "R1", "name": layer_two_dimension[0], "definition": layer_two_dimension[1]},
        ],
        "root_design": _design(
            "R0", *layer_one_dimension, layer_one_categories, path.name
        ),
        "layer_two_designs": {
            parent_key: _design(
                "R1", *layer_two_dimension, categories, path.name
            )
            for parent_key, categories in layer_two_by_parent.items() if categories
        },
        "dynamic_layer_two_parents": sorted(dynamic_layer_two_parents),
    }


def load_fixed_taxonomy(path: str | Path) -> dict:
    """Load a defensive copy of the fixed R0/R1 taxonomy defined in Markdown."""
    return deepcopy(_load(str(Path(path))))
