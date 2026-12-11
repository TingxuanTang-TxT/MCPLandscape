from __future__ import annotations

from .agent_shared import semantic_tool
from .model_api_client import LLM


LEAF_INTERCHANGEABILITY_PROMPT = """You are the Leaf Alternative-Set Validator for an MCP-tool taxonomy. Use only the supplied function signatures and descriptions.

A multi-tool node may become a leaf when its tools form a coherent practical alternative set: for the main user intent represented by the node, a user could reasonably consider the tools as substitute options after ordinary adaptation of argument names, authentication, provider-specific identifiers, and minor differences in input/output format. The tools should share the same core user goal at a broad level and a compatible action family; comparable outcomes are sufficient. Do not require exact equality of target granularity, parameters, implementation details, data source, or minor workflow variation.

Reject a leaf only when it mixes materially different user goals, opposite or incompatible side effects (for example read versus delete), fundamentally different action families, or clearly complementary workflow roles rather than alternatives. Sharing only a topic, provider, implementation, or workflow context is still insufficient.

Judge the complete supplied evidence conservatively. Return exactly one JSON object:
{"interchangeable":bool,"rationale":str,"incompatible_pairs":[{"tool_id_a":str,"tool_id_b":str,"difference":str}],"suggested_dimension":str|null}.

When interchangeable is false, identify representative incompatible pairs using only the opaque IDs and propose one concise, single semantic dimension that would separate them. Never combine multiple axes with "and", "or", "&", or "/". If the tools differ along several axes, recommend only the highest-priority current split and leave the other distinctions for later child nodes. For example, prefer "Action type" over "operation and target entity". When true, incompatible_pairs must be empty and suggested_dimension must be null. Never invent tool IDs."""


class LeafInterchangeabilityValidatorAgent:
    def __init__(self, llm: LLM):
        self.llm = llm

    def validate(self, node: dict, tools: list[dict], revision_feedback=None) -> dict:
        opaque = {f"tool_{index:04d}": tool for index, tool in enumerate(tools)}
        evidence = [semantic_tool(tool, tool_id) for tool_id, tool in opaque.items()]
        result = self.llm.json(LEAF_INTERCHANGEABILITY_PROMPT, {
            "node": {
                "name": node.get("name", ""),
                "definition": node.get("definition", ""),
                "depth": node.get("depth"),
            },
            "candidate_leaf_tools": evidence,
            "decision_rule": "all supplied tools must form one coherent practical alternative set",
            "revision_feedback": revision_feedback or [],
        }, "leaf_interchangeability_validator")
        if not isinstance(result.get("interchangeable"), bool):
            raise ValueError("leaf validator must return boolean interchangeable")
        if not str(result.get("rationale") or "").strip():
            raise ValueError("leaf validator must provide a rationale")
        pairs = result.get("incompatible_pairs") or []
        if not isinstance(pairs, list):
            raise ValueError("leaf validator incompatible_pairs must be a list")
        allowed = set(opaque)
        for pair in pairs:
            if not isinstance(pair, dict):
                raise ValueError("leaf validator incompatible_pairs entries must be objects")
            if pair.get("tool_id_a") not in allowed or pair.get("tool_id_b") not in allowed:
                raise ValueError("leaf validator referenced an unknown tool ID")
            if not str(pair.get("difference") or "").strip():
                raise ValueError("leaf validator pair must explain the functional difference")
        if result["interchangeable"]:
            if pairs or result.get("suggested_dimension") not in (None, ""):
                raise ValueError("an interchangeable leaf cannot report incompatibilities")
        elif not str(result.get("suggested_dimension") or "").strip():
            raise ValueError("a non-interchangeable leaf needs a suggested dimension")
        return result
