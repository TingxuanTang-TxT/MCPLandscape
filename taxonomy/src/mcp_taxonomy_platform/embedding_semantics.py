from __future__ import annotations


def tool_embedding_text(tool: dict) -> str:
    """Return the exact semantic text embedded for a production MCP tool."""
    return f"{tool.get('description', '')}\nFunction: {tool.get('function_signature', '')}"[:24000]


def category_embedding_text(category: dict) -> str:
    """Return the exact semantic text embedded for a taxonomy category."""
    return "\n".join(str(category.get(field, "")) for field in (
        "name", "definition", "inclusion_criteria", "exclusion_criteria"
    ))


def routing_category_embedding_text(node: dict, category: dict) -> str:
    """Embed a category with the local taxonomy question that defines it.

    The same label (for example, ``Search``) can mean different things in
    different branches.  The parent-node context makes category vectors useful
    for routing without changing their semantic boundary.
    """
    design = dict(node.get("design") or {})
    return "\n".join(filter(None, (
        f"Taxonomy branch: {node.get('name', '')}",
        f"Branch definition: {node.get('definition', '')}",
        f"Splitting dimension: {design.get('dimension_name', '')}",
        f"Dimension definition: {design.get('dimension_definition', '')}",
        "Candidate category:",
        category_embedding_text(category),
    )))[:24000]
