from __future__ import annotations

import re


CATEGORY_NAMING_RULE = """
Category names must each denote one coherent semantic concept using a concise,
atomic noun phrase. Do not create a name by joining concepts with "and" or "&"
(for example, avoid "Search and Retrieval" and "Files & Storage"). If two
concepts are genuinely separate, make them separate categories; if they belong
together, use one established umbrella term. Definitions may still use normal
conjunctions. An established proper name or conventional initialism such as
"Dungeons & Dragons", "D&D 5e", "R&D", or "M&A" keeps its normal spelling and
does not count as a composite label. This rule applies to category names, not
category definitions.
""".strip()


_COMPOSITE_CATEGORY_NAME = re.compile(r"(?:\s+\band\b\s+|&)", re.IGNORECASE)
_COMPOSITE_DIMENSION_NAME = re.compile(r"(?:\s+\b(?:and|or)\b\s+|[&/])", re.IGNORECASE)
_CONVENTIONAL_AMPERSAND_INITIALISM = re.compile(
    r"^(?:[A-Za-z]\s*&\s*)+[A-Za-z](?:\s+[A-Za-z0-9][A-Za-z0-9. -]*)?$"
)
_LEXICALIZED_CONJUNCTION_NAMES = {
    "dungeons & dragons",
    "dungeons and dragons",
    # Product name present verbatim in the MCP-tool evidence.  The ampersand
    # is part of the brand, not a conjunction joining two taxonomy concepts.
    "s&box",
}

_DIMENSION_CONCEPTS = {
    "domain": {"domain", "area", "industry", "sector", "discipline"},
    # A broad capability/intent and the concrete action performed inside that
    # capability are sequentially valid taxonomy questions. Keeping them as one
    # concept made "Action type" incorrectly collide with ancestor dimensions
    # such as "Primary capability".
    "capability": {"capability", "function", "task", "intent", "purpose", "goal"},
    "action": {"operation", "action", "lifecycle", "activity", "mutation"},
    "entity": {"entity", "object", "resource", "subject", "target", "artifact"},
    # A deliverable is the returned result form, not the entity acted on.
    # Keeping it under entity incorrectly rejected valid sequences such as
    # "Help deliverable" followed by the finer "Resource type" split.
    "output": {"output", "result", "response", "format", "form", "payload", "deliverable"},
    "interaction": {"interaction", "access", "selection", "interface", "mode", "mechanism"},
    "platform": {"platform", "provider", "service", "ecosystem", "technology", "framework"},
    "execution": {"execution", "runtime", "environment", "deployment", "implementation"},
    "scope": {"scope", "scale", "granularity", "cardinality", "coverage"},
    "parameter": {"parameter", "argument", "option", "constraint", "variant", "configuration"},
}

_SINGLE_AXIS_LABELS = {
    "action": "Action type",
    "entity": "Target entity",
    "output": "Result form",
    "interaction": "Interaction mode",
    "platform": "Platform binding",
    "execution": "Execution context",
    "scope": "Operational scope",
    "parameter": "Parameter specialization",
    "domain": "Use domain",
    "capability": "Functional purpose",
}

_AXIS_PRIORITY = tuple(_SINGLE_AXIS_LABELS)


def stabilize_designer_category_keys(design: dict) -> dict:
    """Derive stable internal keys from names instead of trusting LLM key spelling."""
    seen: dict[str, int] = {}
    for index, category in enumerate(design.get("categories") or [], start=1):
        name = str(category.get("name") or "").strip().casefold()
        base = re.sub(r"[^a-z0-9]+", "_", name).strip("_") or f"category_{index}"
        seen[base] = seen.get(base, 0) + 1
        category["key"] = base if seen[base] == 1 else f"{base}_{seen[base]}"
    return design


def semantic_tool(tool: dict, opaque_id: str | None = None) -> dict:
    """Expose only the semantic MCP fields that agents are allowed to inspect."""
    result = {
        "function_signature": tool.get("function_signature", ""),
        "description": tool.get("description", ""),
    }
    if opaque_id is not None:
        result["tool_id"] = opaque_id
    return result


def validate_design(design: dict, maximum: int | None, allow_terminal: bool = True) -> None:
    """Validate the common schema returned by Designer, Refiner, and MECE agents."""
    categories = design.get("categories") or []
    if allow_terminal and design.get("terminal") is True:
        if categories:
            raise ValueError("terminal design must not contain categories")
        return
    if len(categories) < 2:
        raise ValueError("design needs at least two categories")
    if maximum is not None and len(categories) > maximum:
        raise ValueError(f"design exceeds maximum_categories={maximum}")
    keys = [str(category.get("key", "")).strip() for category in categories]
    if not all(keys) or len(keys) != len(set(keys)):
        raise ValueError("category keys must be non-empty and unique")
    names = [re.sub(r"\s+", " ", str(category.get("name", "")).strip().casefold()) for category in categories]
    if not all(names) or len(names) != len(set(names)):
        raise ValueError("category names must be non-empty and unique")
    required = {"name", "definition", "inclusion_criteria", "exclusion_criteria"}
    for category in categories:
        if any(not str(category.get(field, "")).strip() for field in required):
            raise ValueError("every category needs a name, definition, inclusion and exclusion criteria")


def validate_atomic_category_names(design: dict, exempt_keys: set[str] | None = None) -> None:
    """Reject newly generated category labels that coordinate multiple concepts."""
    exempt = exempt_keys or set()
    invalid = [
        str(category.get("name", "")).strip()
        for category in design.get("categories") or []
        if str(category.get("key", "")) not in exempt
        and _is_composite_category_name(str(category.get("name", "")))
    ]
    if invalid:
        raise ValueError(
            "category names must be atomic noun phrases; 'and' or '&' is allowed "
            "only inside an established proper name or conventional initialism: "
            + ", ".join(repr(name) for name in invalid)
        )


def _is_composite_category_name(name: str) -> bool:
    """Distinguish coordinated labels from lexicalized names such as D&D 5e."""
    normalized = re.sub(r"\s+", " ", str(name).strip()).casefold()
    if not _COMPOSITE_CATEGORY_NAME.search(normalized):
        return False
    if _CONVENTIONAL_AMPERSAND_INITIALISM.fullmatch(str(name).strip()):
        return False
    for proper_name in _LEXICALIZED_CONJUNCTION_NAMES:
        if normalized == proper_name or normalized.startswith(proper_name + " "):
            return False
    return True


def validate_unmapped_domain_design(design: dict) -> None:
    """Require a domain-based R1 split under Other without fixing its label."""
    dimension = str(design.get("dimension_name") or "").strip()
    definition = str(design.get("dimension_definition") or "").strip()
    if "domain" not in dimension_concepts(dimension + " " + definition):
        raise ValueError(
            "The R1 split under Other must express one primary use-domain axis"
        )
    prohibited = {
        "other", "unmapped domain", "insufficient information", "unknown",
        "miscellaneous", "general", "uncategorized", "catch all", "catch-all",
    }
    for category in design.get("categories") or []:
        name = str(category.get("name") or "").strip().casefold()
        if name in prohibited:
            raise ValueError(f"Other cannot contain residual category {category.get('name')!r}")


def dimension_concepts(name: str) -> set[str]:
    tokens = set(re.findall(r"[a-z0-9]+", str(name).casefold()))
    return {
        concept for concept, vocabulary in _DIMENSION_CONCEPTS.items()
        if tokens & vocabulary
    }


def single_axis_split_guidance(dimension_name: str,
                               ancestor_dimensions: list[dict] | None = None) -> str:
    """Turn a composite suggestion into explicit sequential split guidance."""
    concepts = dimension_concepts(dimension_name)
    overlapping_ancestors = []
    for ancestor in ancestor_dimensions or []:
        ancestor_name = str(ancestor.get("dimension_name") or "").strip()
        overlap = concepts & dimension_concepts(ancestor_name)
        if ancestor_name and overlap:
            overlapping_ancestors.append((ancestor_name, sorted(overlap)))
    is_composite = bool(_COMPOSITE_DIMENSION_NAME.search(str(dimension_name))) or len(concepts) > 1
    if not is_composite:
        if overlapping_ancestors:
            related_names = [name for name, _overlap in overlapping_ancestors]
            related = ", ".join(repr(name) for name in related_names)
            return (
                f"Use {dimension_name!r} only if it asks a materially finer-grained "
                f"question than the related ancestor dimension(s) {related}. Preserve "
                "the intended category boundary, but do not merely rename an ancestor. "
                "The dimension_definition must name each related ancestor verbatim and "
                "contrast what that ancestor separates with what the current split "
                "separates. If that contrast cannot be stated clearly, choose a different "
                "single axis whose label identifies the new context, scope, representation, "
                "or other evidence-supported distinction."
            )
        return (
            f"Use {dimension_name!r} as one candidate single axis. If it belongs "
            "to the same broad semantic family as an ancestor dimension, keep it "
            "only when it asks a materially different finer-grained question; "
            "the dimension_definition must name that ancestor and contrast the "
            "two decision boundaries explicitly."
        )
    ancestor_concepts = set()
    for ancestor in ancestor_dimensions or []:
        ancestor_concepts.update(
            dimension_concepts(str(ancestor.get("dimension_name") or ""))
        )
    unused = [axis for axis in _AXIS_PRIORITY if axis in concepts - ancestor_concepts]
    choices = unused or [axis for axis in _AXIS_PRIORITY if axis in concepts]
    if not choices:
        return (
            f"Treat {dimension_name!r} only as evidence of a missing distinction. "
            "Choose one short, previously unused semantic axis for this layer and "
            "defer every other distinction to child nodes."
        )
    labels = [_SINGLE_AXIS_LABELS[axis] for axis in choices]
    preferred = labels[0]
    deferred = labels[1:]
    message = (
        f"Do not copy the composite suggestion {dimension_name!r}. For this layer, "
        f"use exactly one axis—prefer {preferred!r}"
    )
    if len(labels) > 1:
        message += "; other valid one-axis choices are " + ", ".join(
            repr(label) for label in labels[1:]
        )
    message += "."
    if deferred:
        message += " Defer " + ", ".join(repr(label) for label in deferred) + " to later child splits."
    return message


def validate_dimension_progression(design: dict, ancestor_dimensions: list[dict]) -> None:
    """Require a clear atomic axis that advances rather than repeats its path."""
    name = str(design.get("dimension_name") or "").strip()
    definition = str(design.get("dimension_definition") or "").strip()
    normalized = re.sub(r"\s+", " ", name.casefold())
    if len(name) < 3 or len(name) > 60:
        raise ValueError("dimension_name must be a concise 3-60 character label")
    if _COMPOSITE_DIMENSION_NAME.search(name):
        raise ValueError("dimension_name must express one axis without 'and', 'or', '&', or '/'")
    if normalized in {"dimension", "category", "type", "subtype", "aspect", "property", "semantics"}:
        raise ValueError("dimension_name is too vague to explain the split")
    if len(definition) < 20:
        raise ValueError("dimension_definition must clearly explain the decision boundary")
    concepts = dimension_concepts(name)
    if len(concepts) > 1:
        raise ValueError(
            f"dimension_name combines multiple semantic axes {sorted(concepts)}. "
            + single_axis_split_guidance(name, ancestor_dimensions)
        )
    for ancestor in ancestor_dimensions:
        ancestor_name = str(ancestor.get("dimension_name") or "").strip()
        ancestor_normalized = re.sub(r"\s+", " ", ancestor_name.casefold())
        if normalized == ancestor_normalized:
            raise ValueError(f"dimension repeats ancestor dimension {ancestor_name!r}")
        overlap = concepts & dimension_concepts(ancestor_name)
        if overlap and not _explicit_same_family_refinement(definition, ancestor_name):
            raise ValueError(
                f"dimension overlaps ancestor {ancestor_name!r} on semantic axis {sorted(overlap)}. "
                "A same-family refinement is allowed only when dimension_definition "
                "explicitly names that ancestor and contrasts the materially different "
                "decision boundary."
            )


def complete_leaf_grounded_refinement_definition(
    design: dict,
    ancestor_dimensions: list[dict],
    leaf_assessment: dict | None,
) -> dict:
    """Complete a missing ancestor contrast only from independent leaf evidence.

    The helper does not repair exact repetitions, composite dimension names, or
    invent a new split. It only makes the relationship between an already
    proposed finer split and its broader path dimensions explicit, using the
    category names already proposed by the Designer.
    """
    if not leaf_assessment or leaf_assessment.get("interchangeable") is not False:
        return design
    if design.get("terminal") is True:
        return design
    name = str(design.get("dimension_name") or "").strip()
    definition = str(design.get("dimension_definition") or "").strip()
    normalized = re.sub(r"\s+", " ", name.casefold())
    concepts = dimension_concepts(name)
    if not name or not concepts:
        return design

    related = []
    for ancestor in ancestor_dimensions:
        ancestor_name = str(ancestor.get("dimension_name") or "").strip()
        ancestor_normalized = re.sub(r"\s+", " ", ancestor_name.casefold())
        if not ancestor_name or normalized == ancestor_normalized:
            # Exact repetition remains a hard validation failure.
            continue
        if concepts & dimension_concepts(ancestor_name):
            related.append(ancestor_name)
    if not related or all(
        _explicit_same_family_refinement(definition, ancestor_name)
        for ancestor_name in related
    ):
        return design

    category_names = [
        str(category.get("name") or "").strip()
        for category in design.get("categories") or []
        if str(category.get("name") or "").strip()
    ]
    if len(category_names) < 2:
        return design
    displayed_categories = category_names[:6]
    category_text = ", ".join(repr(item) for item in displayed_categories)
    if len(category_names) > len(displayed_categories):
        category_text += ", and the remaining proposed categories"
    ancestor_text = ", ".join(repr(item) for item in related)
    completion = (
        f"This is a finer-grained refinement of the ancestor dimension(s) "
        f"{ancestor_text}: those ancestors establish broader path membership, "
        f"whereas {name!r} distinguishes {category_text} within this already "
        "selected node."
    )
    separator = " " if definition.endswith((".", "!", "?")) else ". "
    design["dimension_definition"] = definition + separator + completion
    return design


def _explicit_same_family_refinement(definition: str, ancestor_name: str) -> bool:
    """Allow a necessary finer question without accepting an unexplained rename."""
    normalized_definition = re.sub(r"\s+", " ", str(definition).casefold())
    normalized_ancestor = re.sub(r"\s+", " ", str(ancestor_name).casefold()).strip()
    if not normalized_ancestor or normalized_ancestor not in normalized_definition:
        return False
    distinction = re.compile(
        r"\b(?:differs?\s+from|distinct\s+from|rather\s+than|whereas|"
        r"in\s+contrast\s+to|refines?|finer[- ]grained|more\s+specific)\b",
        re.IGNORECASE,
    )
    return bool(distinction.search(normalized_definition))
