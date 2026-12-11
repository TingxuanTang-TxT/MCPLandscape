from __future__ import annotations

from copy import deepcopy

from .agent_shared import validate_atomic_category_names, validate_design


def validate_fixed_r1_refinement(current: dict, candidate: dict) -> dict:
    """Accept only added categories and definition edits for a fixed R1 design."""
    if not isinstance(candidate, dict):
        raise ValueError("fixed R1 refiner must return a design object")
    if candidate.get("terminal") is True:
        raise ValueError("fixed R1 refiner cannot make the design terminal")
    for field in ("dimension_name", "dimension_definition"):
        if candidate.get(field) != current.get(field):
            raise ValueError(f"fixed R1 refiner cannot change {field}")

    current_categories = current.get("categories") or []
    candidate_categories = candidate.get("categories") or []
    current_by_key = {str(category["key"]): category for category in current_categories}
    candidate_by_key = {str(category.get("key", "")): category for category in candidate_categories}
    if len(candidate_by_key) != len(candidate_categories):
        raise ValueError("fixed R1 refinement contains duplicate category keys")

    for key, category in current_by_key.items():
        revised = candidate_by_key.get(key)
        if revised is None:
            raise ValueError(f"fixed R1 refiner cannot remove category {key!r}")
        if revised.get("name") != category.get("name"):
            raise ValueError(f"fixed R1 refiner cannot rename category {key!r}")

    result = deepcopy(current)
    result["rationale"] = candidate.get("rationale") or current.get("rationale")
    result["categories"] = []
    for category in current_categories:
        revised = candidate_by_key[str(category["key"])]
        accepted = deepcopy(category)
        for field in ("definition", "inclusion_criteria", "exclusion_criteria"):
            value = str(revised.get(field, "")).strip()
            if not value:
                raise ValueError(f"fixed R1 category {category['key']!r} has an empty {field}")
            accepted[field] = value
        result["categories"].append(accepted)

    existing_names = {str(category["name"]).casefold() for category in current_categories}
    for category in candidate_categories:
        key = str(category.get("key", ""))
        if key in current_by_key:
            continue
        if str(category.get("name", "")).casefold() in existing_names:
            raise ValueError("fixed R1 refiner cannot rename an existing category by adding a new key")
        result["categories"].append(deepcopy(category))

    validate_design(result, None, allow_terminal=False)
    validate_atomic_category_names(result, exempt_keys=set(current_by_key))
    return result
