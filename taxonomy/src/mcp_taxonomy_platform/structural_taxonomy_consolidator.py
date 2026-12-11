"""Safe, auditable structural consolidation for a completed taxonomy.

The construction pipeline deliberately keeps category memberships separate from
tree structure.  That makes a later corrective move possible without
reclassifying every tool: move the whole subtree, add its memberships to the
new ancestor path, remove obsolete memberships/assignments from the old path,
and preserve the descendant memberships unchanged.

Only rules whose source and target definitions are unambiguous are applied
automatically.  The companion audit reports every cross-root vector candidate
for subsequent human or LLM review; name equality alone is never a merge rule.
"""
from __future__ import annotations

import json
from dataclasses import dataclass
from typing import Any

from .postgres_database import audit, connect


@dataclass(frozen=True)
class ReparentRule:
    source_path: tuple[str, ...]
    child_name: str
    target_root: str
    rationale: str


MATH_CHILDREN = (
    "Addition", "Multiplication", "Division", "Subtraction", "Numeric function",
    "Expression evaluation", "Trigonometric calculation", "Unit conversion",
    "Power calculation", "Number formatting", "Expression simplification",
    "Radix conversion", "Matrix calculation", "Boolean operation",
    "Statistical aggregation", "Geometric calculation",
)

HIGH_CONFIDENCE_RULES = tuple(
    ReparentRule(
        ("Other", "General Utilities"), child, "Mathematics",
        "The child definition describes a standalone deterministic mathematical operation, "
        "which is explicitly included by the Mathematics definition and excluded from Other.",
    )
    for child in MATH_CHILDREN
) + (
    ReparentRule(
        ("Other", "Operations"), "Provisioning", "Tooling",
        "Provisioning explicitly registers, configures, or exposes runtime tool capabilities, "
        "which is the stated purpose of Tooling.",
    ),
    ReparentRule(
        ("Other",), "Transportation", "Lifestyle",
        "Transportation and routes are explicitly included in Lifestyle; Other excludes recognizable domains.",
    ),
    ReparentRule(
        ("Other",), "Entertainment", "Media",
        "Media explicitly includes games and creative experiences; Entertainment is a recognizable media domain and does not meet the Other definition.",
    ),
    ReparentRule(
        ("Other",), "Commerce", "Finance",
        "Finance explicitly includes commerce and retail transactions; Commerce is a recognizable sibling domain and does not meet the Other definition.",
    ),
    ReparentRule(
        ("Other", "General Utilities"), "Image generation", "Media",
        "Generating an image is explicitly included in Media and is not a genuinely generic utility operation.",
    ),
    ReparentRule(
        ("Research",), "Education", "Education",
        "This subtree creates or delivers lessons, tutoring, coursework, and educational activities, which are explicitly included by the Education definition rather than Research.",
    ),
    ReparentRule(
        ("Research",), "Educational Administration", "Education",
        "Educational-system administration, courses, and student records are explicitly included by the Education definition rather than Research.",
    ),
    ReparentRule(
        ("Research",), "Academic Assessment", "Education",
        "Examinations, grading, qualifications, and learner assessment are explicitly included by the Education definition rather than Research.",
    ),
    ReparentRule(
        ("Productivity",), "Learning Management", "Education",
        "Managing educational courses, modules, quizzes, and learning activities is explicitly included by the Education definition rather than Productivity.",
    ),
    ReparentRule(
        ("Software Development",), "Tool Discovery", "Tooling",
        "Discovering tools, extensions, registered capabilities, and invocation interfaces is a core Tooling function rather than a software-authoring task.",
    ),
    ReparentRule(
        ("Software Development",), "Tool Administration", "Tooling",
        "Creating, updating, attaching, detaching, or deleting registered tools and tool servers is a core Tooling function.",
    ),
    ReparentRule(
        ("Infrastructure",), "Resource Registration", "Tooling",
        "Registering, publishing, or attaching runtime resources and their metadata is a Tooling capability-management function.",
    ),
)


def _version(conn, run: str) -> dict[str, Any]:
    row = conn.execute("""
      SELECT * FROM taxonomy_versions
      WHERE id::text=%s OR name=%s
      ORDER BY created_at DESC LIMIT 1
    """, (run, run)).fetchone()
    if not row:
        raise ValueError(f"taxonomy version not found: {run}")
    return dict(row)


def _root(conn, version_id: str) -> dict[str, Any]:
    row = conn.execute("""
      SELECT * FROM taxonomy_nodes WHERE version_id=%s AND depth=0 LIMIT 1
    """, (version_id,)).fetchone()
    if not row:
        raise ValueError("taxonomy root not found")
    return dict(row)


def _child(conn, version_id: str, parent_id: str, name: str) -> dict[str, Any] | None:
    row = conn.execute("""
      SELECT * FROM taxonomy_nodes
      WHERE version_id=%s AND parent_id=%s AND lower(name)=lower(%s)
      ORDER BY id LIMIT 1
    """, (version_id, parent_id, name)).fetchone()
    return dict(row) if row else None


def _node_at_path(conn, version_id: str, root_id: str, path: tuple[str, ...]) -> dict[str, Any] | None:
    current: dict[str, Any] | None = {"id": root_id}
    for name in path:
        current = _child(conn, version_id, str(current["id"]), name) if current else None
        if not current:
            return None
    return current


def _subtree_summary(conn, version_id: str, node_id: str) -> dict[str, int]:
    row = conn.execute("""
      WITH RECURSIVE subtree AS (
        SELECT id FROM taxonomy_nodes WHERE id=%s
        UNION ALL
        SELECT n.id FROM taxonomy_nodes n JOIN subtree s ON n.parent_id=s.id
      )
      SELECT count(*) AS nodes,
             (SELECT count(DISTINCT m.tool_id) FROM node_memberships m
              JOIN subtree s ON s.id=m.node_id WHERE m.version_id=%s) AS tools
      FROM subtree
    """, (node_id, version_id)).fetchone()
    return {"nodes": int(row["nodes"]), "tools": int(row["tools"] or 0)}


def _rule_candidates(conn, version_id: str) -> list[dict[str, Any]]:
    root = _root(conn, version_id)
    candidates: list[dict[str, Any]] = []
    for rule in HIGH_CONFIDENCE_RULES:
        source_parent = _node_at_path(conn, version_id, str(root["id"]), rule.source_path)
        target = _child(conn, version_id, str(root["id"]), rule.target_root)
        source = _child(conn, version_id, str(source_parent["id"]), rule.child_name) if source_parent else None
        if not source or not target:
            continue
        if str(source["parent_id"]) == str(target["id"]):
            continue
        candidates.append({
            "source_path": list(rule.source_path),
            "source_node_id": str(source["id"]),
            "source_name": source["name"],
            "target_node_id": str(target["id"]),
            "target_name": target["name"],
            "rationale": rule.rationale,
            **_subtree_summary(conn, version_id, str(source["id"])),
        })
    return candidates


def structural_audit(run: str, limit: int = 500) -> dict[str, Any]:
    """Read-only full-tree audit plus exact high-confidence move candidates."""
    with connect() as conn:
        version = _version(conn, run)
        candidates = _rule_candidates(conn, str(version["id"]))
        cross_root = conn.execute("""
          WITH RECURSIVE root AS (
            SELECT id FROM taxonomy_nodes WHERE version_id=%s AND depth=0 LIMIT 1
          ), root_categories AS (
            SELECT n.id,n.name,n.category_key,cv.embedding
            FROM taxonomy_nodes n JOIN category_vectors cv
              ON cv.node_id=(SELECT id FROM root) AND cv.category_key=n.category_key
            WHERE n.version_id=%s AND n.depth=1
          ), candidates AS (
            SELECT n.id,n.name,n.definition,n.tool_count,n.depth,n.parent_id,cv.embedding
            FROM taxonomy_nodes n JOIN category_vectors cv
              ON cv.node_id=n.parent_id AND cv.category_key=n.category_key
            WHERE n.version_id=%s AND n.depth>=2 AND n.tool_count>0
          ), ancestors AS (
            SELECT id AS node_id,id,parent_id,depth FROM candidates
            UNION ALL
            SELECT a.node_id,n.id,n.parent_id,n.depth
            FROM ancestors a JOIN taxonomy_nodes n ON n.id=a.parent_id
          ), current_roots AS (
            SELECT a.node_id,n.name AS current_root
            FROM ancestors a JOIN taxonomy_nodes n ON n.id=a.id WHERE a.depth=1
          ), scored AS (
            SELECT c.id,c.name,c.definition,c.tool_count,c.depth,cr.current_root,
              rc.name AS suggested_root,1-(c.embedding <=> rc.embedding) AS similarity,
              row_number() over(partition by c.id order by c.embedding <=> rc.embedding) AS position
            FROM candidates c JOIN current_roots cr ON cr.node_id=c.id
            CROSS JOIN root_categories rc WHERE cr.current_root<>rc.name
          )
          SELECT name,definition,tool_count,depth,current_root,suggested_root,similarity
          FROM scored WHERE position=1 ORDER BY similarity DESC,tool_count DESC LIMIT %s
        """, (version["id"], version["id"], version["id"], limit)).fetchall()
        duplicate = conn.execute("""
          SELECT lower(btrim(name)) AS normalized_name,count(*) AS node_count,sum(tool_count) AS tools
          FROM taxonomy_nodes WHERE version_id=%s AND depth>=2
          GROUP BY lower(btrim(name)) HAVING count(*)>1
          ORDER BY sum(tool_count) DESC LIMIT %s
        """, (version["id"], limit)).fetchall()
        return {
            "version_id": str(version["id"]),
            "run": version["name"],
            "high_confidence_reparent_candidates": candidates,
            "cross_root_vector_candidates": [dict(row) for row in cross_root],
            "duplicate_name_candidates": [dict(row) for row in duplicate],
            "note": "Cross-root vector and duplicate-name lists are candidates only; they require semantic validation before a move.",
        }


def _category_descriptor(node: dict[str, Any]) -> dict[str, str]:
    definition = str(node.get("definition") or node.get("name") or "").strip()
    return {
        "key": str(node["category_key"]),
        "name": str(node["name"]),
        "definition": definition,
        "inclusion_criteria": f"Include tools matching: {definition}",
        "exclusion_criteria": "Exclude tools whose primary purpose falls under another sibling category.",
    }


def _remove_category(design: dict[str, Any], key: str) -> dict[str, Any]:
    result = dict(design or {})
    result["categories"] = [
        item for item in result.get("categories", []) if str(item.get("key")) != key
    ]
    return result


def _add_category(design: dict[str, Any], node: dict[str, Any], target: dict[str, Any]) -> dict[str, Any]:
    result = dict(design or {})
    categories = list(result.get("categories") or [])
    key = str(node["category_key"])
    if not any(str(item.get("key")) == key for item in categories):
        categories.append(_category_descriptor(node))
    result["categories"] = categories
    result["terminal"] = False
    result.setdefault("dimension_name", target.get("splitting_dimension") or "Primary specialization")
    result.setdefault(
        "dimension_definition",
        target.get("dimension_definition") or "Which specific specialization within this top-level domain does the tool serve?",
    )
    return result


def _move_subtree(conn, version_id: str, candidate: dict[str, Any]) -> dict[str, Any]:
    source = conn.execute("SELECT * FROM taxonomy_nodes WHERE id=%s FOR UPDATE", (candidate["source_node_id"],)).fetchone()
    target = conn.execute("SELECT * FROM taxonomy_nodes WHERE id=%s FOR UPDATE", (candidate["target_node_id"],)).fetchone()
    if not source or not target:
        raise ValueError("source or target disappeared during structural consolidation")
    source, target = dict(source), dict(target)
    old_parent = conn.execute("SELECT * FROM taxonomy_nodes WHERE id=%s FOR UPDATE", (source["parent_id"],)).fetchone()
    if not old_parent:
        raise ValueError("source parent disappeared during structural consolidation")
    old_parent = dict(old_parent)
    existing = conn.execute("""
      SELECT id FROM taxonomy_nodes WHERE parent_id=%s AND category_key=%s
    """, (target["id"], source["category_key"])).fetchone()
    if existing:
        raise ValueError(f"target already has category key {source['category_key']!r}; explicit merge required")

    old_depth = int(source["depth"])
    new_depth = int(target["depth"]) + 1
    delta = new_depth - old_depth
    source_tools = conn.execute("""
      WITH RECURSIVE subtree AS (
        SELECT id FROM taxonomy_nodes WHERE id=%s
        UNION ALL SELECT n.id FROM taxonomy_nodes n JOIN subtree s ON n.parent_id=s.id
      )
      SELECT DISTINCT m.tool_id FROM node_memberships m JOIN subtree s ON s.id=m.node_id
      WHERE m.version_id=%s
    """, (source["id"], version_id)).fetchall()
    tool_ids = [str(row["tool_id"]) for row in source_tools]

    target_design = _add_category(dict(target.get("design") or {}), source, target)
    old_design = _remove_category(dict(old_parent.get("design") or {}), str(source["category_key"]))
    conn.execute("UPDATE taxonomy_nodes SET design=%s::jsonb,status='completed' WHERE id=%s", (json.dumps(target_design), target["id"]))
    conn.execute("UPDATE taxonomy_nodes SET design=%s::jsonb WHERE id=%s", (json.dumps(old_design), old_parent["id"]))
    conn.execute("""
      INSERT INTO category_vectors(node_id,category_key,embedding)
      SELECT %s,category_key,embedding FROM category_vectors
      WHERE node_id=%s AND category_key=%s
      ON CONFLICT(node_id,category_key) DO UPDATE SET embedding=excluded.embedding,created_at=now()
    """, (target["id"], old_parent["id"], source["category_key"]))
    conn.execute("DELETE FROM category_vectors WHERE node_id=%s AND category_key=%s", (old_parent["id"], source["category_key"]))

    conn.execute("""
      WITH RECURSIVE subtree AS (
        SELECT id FROM taxonomy_nodes WHERE id=%s
        UNION ALL SELECT n.id FROM taxonomy_nodes n JOIN subtree s ON n.parent_id=s.id
      )
      INSERT INTO node_memberships(version_id,node_id,tool_id)
      SELECT DISTINCT %s::uuid,%s::uuid,m.tool_id FROM node_memberships m JOIN subtree s ON s.id=m.node_id
      WHERE m.version_id=%s ON CONFLICT(node_id,tool_id) DO NOTHING
    """, (source["id"], version_id, target["id"], version_id))
    conn.execute("""
      WITH RECURSIVE branch AS (
        SELECT id,parent_id,depth FROM taxonomy_nodes WHERE id=%s
        UNION ALL SELECT n.id,n.parent_id,n.depth FROM taxonomy_nodes n JOIN branch b ON b.parent_id=n.id
      ), subtree AS (
        SELECT id FROM taxonomy_nodes WHERE id=%s
        UNION ALL SELECT n.id FROM taxonomy_nodes n JOIN subtree s ON n.parent_id=s.id
      ), moved_tools AS (
        SELECT DISTINCT m.tool_id FROM node_memberships m JOIN subtree s ON s.id=m.node_id WHERE m.version_id=%s
      )
      DELETE FROM node_memberships m USING branch b,moved_tools t
      WHERE m.version_id=%s AND m.node_id=b.id AND b.depth>0 AND m.tool_id=t.tool_id
    """, (old_parent["id"], source["id"], version_id, version_id))
    conn.execute("""
      DELETE FROM assignments WHERE parent_node_id=%s AND category_key=%s
    """, (old_parent["id"], source["category_key"]))
    conn.execute("""
      INSERT INTO assignments(version_id,parent_node_id,tool_id,category_key,confidence,source,reason)
      SELECT %s::uuid,%s::uuid,tool_id,%s,1.0,'structural_reparent',NULL FROM unnest(%s::text[]) AS tool_id
      ON CONFLICT(parent_node_id,tool_id) DO UPDATE SET category_key=excluded.category_key,
        confidence=excluded.confidence,source=excluded.source,reason=NULL,created_at=now()
    """, (version_id, target["id"], source["category_key"], tool_ids))
    conn.execute("""
      WITH RECURSIVE subtree AS (
        SELECT id FROM taxonomy_nodes WHERE id=%s
        UNION ALL SELECT n.id FROM taxonomy_nodes n JOIN subtree s ON n.parent_id=s.id
      )
      UPDATE taxonomy_nodes SET depth=depth+%s WHERE id IN (SELECT id FROM subtree)
    """, (source["id"], delta))
    conn.execute("UPDATE taxonomy_nodes SET parent_id=%s WHERE id=%s", (target["id"], source["id"]))
    conn.execute("""
      UPDATE taxonomy_nodes n SET tool_count=(SELECT count(*) FROM node_memberships m
        WHERE m.version_id=%s AND m.node_id=n.id) WHERE n.version_id=%s
    """, (version_id, version_id))
    audit(conn, version_id, source["id"], "structural_consolidator", "subtree_reparented", {
        **candidate, "moved_tools": len(tool_ids), "old_parent_id": str(old_parent["id"]),
    })
    return {**candidate, "moved_tools": len(tool_ids)}


def _merge_tool_discovery_nodes(conn, version_id: str) -> dict[str, Any] | None:
    """Merge the two confirmed Tool Discovery branches into the Tooling branch.

    The Software Development branch becomes the canonical Tooling child first.
    The Infrastructure branch has a disjoint set of child category keys, so its
    child subtrees, assignments, category vectors, and memberships can be
    transferred without any lossy category-key reconciliation.
    """
    root = _root(conn, version_id)
    canonical = _node_at_path(conn, version_id, str(root["id"]), ("Tooling", "Tool Discovery"))
    source = _node_at_path(conn, version_id, str(root["id"]), ("Infrastructure", "Tool Discovery"))
    if not canonical or not source:
        return None
    canonical = dict(conn.execute("SELECT * FROM taxonomy_nodes WHERE id=%s FOR UPDATE", (canonical["id"],)).fetchone())
    source = dict(conn.execute("SELECT * FROM taxonomy_nodes WHERE id=%s FOR UPDATE", (source["id"],)).fetchone())
    old_parent = conn.execute("SELECT * FROM taxonomy_nodes WHERE id=%s FOR UPDATE", (source["parent_id"],)).fetchone()
    if not old_parent:
        raise ValueError("Tool Discovery source parent disappeared")
    old_parent = dict(old_parent)

    source_children = conn.execute(
        "SELECT id,category_key FROM taxonomy_nodes WHERE parent_id=%s FOR UPDATE", (source["id"],)
    ).fetchall()
    canonical_keys = {
        row["category_key"] for row in conn.execute(
            "SELECT category_key FROM taxonomy_nodes WHERE parent_id=%s", (canonical["id"],)
        ).fetchall()
    }
    conflicts = sorted({row["category_key"] for row in source_children} & canonical_keys)
    if conflicts:
        raise ValueError(
            "Tool Discovery merge requires explicit child reconciliation for keys: " + ", ".join(conflicts)
        )

    source_tools = conn.execute("""
      WITH RECURSIVE subtree AS (
        SELECT id FROM taxonomy_nodes WHERE id=%s
        UNION ALL SELECT n.id FROM taxonomy_nodes n JOIN subtree s ON n.parent_id=s.id
      )
      SELECT DISTINCT m.tool_id FROM node_memberships m JOIN subtree s ON s.id=m.node_id
      WHERE m.version_id=%s
    """, (source["id"], version_id)).fetchall()
    tool_ids = [str(row["tool_id"]) for row in source_tools]

    canonical_design = dict(canonical.get("design") or {})
    canonical_categories = list(canonical_design.get("categories") or [])
    known_keys = {str(item.get("key")) for item in canonical_categories}
    for item in list((source.get("design") or {}).get("categories") or []):
        if str(item.get("key")) not in known_keys:
            canonical_categories.append(item)
            known_keys.add(str(item.get("key")))
    canonical_design["categories"] = canonical_categories
    canonical_design["terminal"] = False
    canonical_design["dimension_name"] = "Tool capability target"
    canonical_design["dimension_definition"] = (
        "Which MCP or automation-runtime capability is discovered, searched, inspected, or described?"
    )
    old_design = _remove_category(dict(old_parent.get("design") or {}), str(source["category_key"]))
    conn.execute("""
      UPDATE taxonomy_nodes
      SET design=%s::jsonb,
          definition=%s,
          status='completed'
      WHERE id=%s
    """, (
        json.dumps(canonical_design),
        "Discover, enumerate, search, inspect, or describe MCP tools, tool servers, providers, capabilities, and runtime interfaces for later selection or invocation.",
        canonical["id"],
    ))
    conn.execute("UPDATE taxonomy_nodes SET design=%s::jsonb WHERE id=%s", (json.dumps(old_design), old_parent["id"]))

    conn.execute("""
      INSERT INTO category_vectors(node_id,category_key,embedding)
      SELECT %s,category_key,embedding FROM category_vectors WHERE node_id=%s
      ON CONFLICT(node_id,category_key) DO UPDATE SET embedding=excluded.embedding,created_at=now()
    """, (canonical["id"], source["id"]))
    conn.execute("DELETE FROM category_vectors WHERE node_id=%s", (source["id"],))

    # Add all former Infrastructure Tool Discovery tools to the canonical node
    # and its new ancestor path (Tooling → root).
    conn.execute("""
      WITH RECURSIVE target_branch AS (
        SELECT id,parent_id FROM taxonomy_nodes WHERE id=%s
        UNION ALL SELECT n.id,n.parent_id FROM taxonomy_nodes n JOIN target_branch b ON b.parent_id=n.id
      ), subtree AS (
        SELECT id FROM taxonomy_nodes WHERE id=%s
        UNION ALL SELECT n.id FROM taxonomy_nodes n JOIN subtree s ON n.parent_id=s.id
      )
      INSERT INTO node_memberships(version_id,node_id,tool_id)
      SELECT DISTINCT %s::uuid,b.id,m.tool_id
      FROM target_branch b CROSS JOIN subtree s
      JOIN node_memberships m ON m.node_id=s.id
      WHERE m.version_id=%s
      ON CONFLICT(node_id,tool_id) DO NOTHING
    """, (canonical["id"], source["id"], version_id, version_id))

    # Remove memberships and the old routing decision from the abandoned
    # Infrastructure path, while preserving all descendant memberships.
    conn.execute("""
      WITH RECURSIVE branch AS (
        SELECT id,parent_id,depth FROM taxonomy_nodes WHERE id=%s
        UNION ALL SELECT n.id,n.parent_id,n.depth FROM taxonomy_nodes n JOIN branch b ON b.parent_id=n.id
      ), subtree AS (
        SELECT id FROM taxonomy_nodes WHERE id=%s
        UNION ALL SELECT n.id FROM taxonomy_nodes n JOIN subtree s ON n.parent_id=s.id
      ), moved_tools AS (
        SELECT DISTINCT m.tool_id FROM node_memberships m JOIN subtree s ON s.id=m.node_id WHERE m.version_id=%s
      )
      DELETE FROM node_memberships m USING branch b,moved_tools t
      WHERE m.version_id=%s AND m.node_id=b.id AND b.depth>0 AND m.tool_id=t.tool_id
    """, (source["id"], source["id"], version_id, version_id))
    conn.execute("DELETE FROM assignments WHERE parent_node_id=%s AND category_key=%s", (old_parent["id"], source["category_key"]))
    conn.execute("""
      INSERT INTO assignments(version_id,parent_node_id,tool_id,category_key,confidence,source,reason)
      SELECT version_id,%s::uuid,tool_id,category_key,confidence,'structural_merge',reason
      FROM assignments WHERE parent_node_id=%s
      ON CONFLICT(parent_node_id,tool_id) DO UPDATE SET
        category_key=excluded.category_key,confidence=excluded.confidence,
        source=excluded.source,reason=excluded.reason,created_at=now()
    """, (canonical["id"], source["id"]))
    conn.execute("DELETE FROM assignments WHERE parent_node_id=%s", (source["id"],))

    depth_delta = int(canonical["depth"]) - int(source["depth"])
    conn.execute("""
      WITH RECURSIVE child_subtrees AS (
        SELECT id FROM taxonomy_nodes WHERE parent_id=%s
        UNION ALL SELECT n.id FROM taxonomy_nodes n JOIN child_subtrees s ON n.parent_id=s.id
      )
      UPDATE taxonomy_nodes SET depth=depth+%s WHERE id IN (SELECT id FROM child_subtrees)
    """, (source["id"], depth_delta))
    conn.execute("UPDATE taxonomy_nodes SET parent_id=%s WHERE parent_id=%s", (canonical["id"], source["id"]))
    conn.execute("DELETE FROM taxonomy_nodes WHERE id=%s", (source["id"],))
    conn.execute("""
      UPDATE taxonomy_nodes n SET tool_count=(SELECT count(*) FROM node_memberships m
        WHERE m.version_id=%s AND m.node_id=n.id) WHERE n.version_id=%s
    """, (version_id, version_id))
    audit(conn, version_id, canonical["id"], "structural_consolidator", "duplicate_branch_merged", {
        "canonical_node_id": str(canonical["id"]),
        "canonical_name": canonical["name"],
        "merged_source_node_id": str(source["id"]),
        "merged_source_parent_id": str(old_parent["id"]),
        "moved_tools": len(tool_ids),
        "moved_children": len(source_children),
    })
    return {
        "canonical_name": canonical["name"],
        "merged_source_name": source["name"],
        "moved_tools": len(tool_ids),
        "moved_children": len(source_children),
    }


def apply_high_confidence_consolidation(run: str) -> dict[str, Any]:
    with connect() as conn:
        version = _version(conn, run)
        candidates = _rule_candidates(conn, str(version["id"]))
        moved = [_move_subtree(conn, str(version["id"]), candidate) for candidate in candidates]
        merged_tool_discovery = _merge_tool_discovery_nodes(conn, str(version["id"]))
        conn.commit()
        return {
            "version_id": str(version["id"]), "run": version["name"],
            "moved_subtrees": moved,
            "moved_subtree_count": len(moved),
            "moved_tools": sum(item["moved_tools"] for item in moved),
            "merged_tool_discovery": merged_tool_discovery,
        }
