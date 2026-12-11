from __future__ import annotations

from .agent_shared import CATEGORY_NAMING_RULE, semantic_tool
from .model_api_client import LLM


REFINER_PROMPT = """You are refining a MCP-tool taxonomy. Repair a category design using semantic evidence from failed pilot tools. Preserve good boundaries. You may add, merge, rename, redefine, or replace categories. If maximum_categories is an integer, never exceed it; if null there is no numeric category cap. Return the complete design JSON with the same fields required from the Designer and at least two categories.

The taxonomy will retrieve practical alternatives from each final leaf. Refine boundaries so tools placed together share the same broad user goal and compatible action family. Minor differences in target granularity, outcomes, required parameters, provider, or input/output format are acceptable when a user could reasonably regard the tools as substitute options. A shared topic or provider alone is not sufficient, and complementary workflow steps or incompatible side effects must remain separate.

""" + CATEGORY_NAMING_RULE


FIXED_R1_REFINER_PROMPT = """You are refining a partially fixed taxonomy. Repair the supplied R1 category design using semantic evidence from failed pilot tools.

The splitting dimension is immutable. You may perform only these actions:
1. add_category: append a genuinely missing category;
2. modify_definition: improve an existing category's definition, inclusion_criteria, or exclusion_criteria.

You must not change dimension_name or dimension_definition. You must not delete, merge, replace, rename, or change the key or name of any existing category. Return the complete design JSON, including every existing category with its original key and name. New categories need unique keys and non-empty name, definition, inclusion_criteria, and exclusion_criteria. There is no numeric category cap.

The eventual leaves retrieve practical alternative tools. Add or tighten categories when a boundary mixes different user goals, incompatible action families or side effects, or complementary workflow roles. Do not split solely over minor target granularity, outcome, or parameter differences. Do not treat topical or provider similarity alone as evidence of substitutability.

The category naming rule below applies only to newly added categories; preserve all existing fixed names exactly.

""" + CATEGORY_NAMING_RULE


COVERAGE_REFINER_PROMPT = """You are the post-classification Coverage Refiner. A complete node has been classified and the supplied tools remained unresolved or low-confidence. Repair coverage without destabilizing successful assignments.

You may only add genuinely missing categories or improve the definition, inclusion_criteria, and exclusion_criteria of existing categories. Preserve the splitting dimension and every existing category key and name. Do not delete, merge, replace, or rename categories. Return the complete design JSON. New categories need unique keys and non-empty name, definition, inclusion_criteria, and exclusion_criteria. There is no numeric category cap.

The failed tools are embedding-cluster representatives, so cover coherent recurring capabilities rather than isolated oddities. Do not add a catch-all category merely to eliminate failures.

Each eventual leaf is a practical alternative-tool set. Never broaden a category in a way that groups different user goals, incompatible action families or side effects, or complementary workflow roles merely because the tools share a topic or provider. Minor variation in parameters, target granularity, data source, or result formatting is acceptable.

""" + CATEGORY_NAMING_RULE


class RefinerAgent:
    def __init__(self, llm: LLM):
        self.llm = llm

    def refine(self, design, failures, maximum):
        evidence = [{
            **semantic_tool(item),
            "attempted_category": item.get("category_key"),
            "confidence": item.get("confidence", 0),
        } for item in failures]
        return self.llm.json(REFINER_PROMPT, {
            "current_design": design,
            "diagnostic_failures": evidence,
            "maximum_categories": maximum,
        }, "refiner")

    def refine_fixed_r1(self, design, failures):
        evidence = [{
            **semantic_tool(item),
            "attempted_category": item.get("category_key"),
            "confidence": item.get("confidence", 0),
        } for item in failures]
        return self.llm.json(FIXED_R1_REFINER_PROMPT, {
            "current_design": design,
            "diagnostic_failures": evidence,
            "allowed_actions": ["add_category", "modify_definition"],
            "forbidden_actions": [
                "change_dimension", "delete_category", "merge_categories",
                "replace_category", "rename_category",
            ],
            "maximum_categories": None,
        }, "refiner_fixed_r1")

    def refine_coverage(self, design, failures):
        evidence = [{
            **semantic_tool(item),
            "attempted_category": item.get("category_key"),
            "failure_reason": item.get("reason"),
            "confidence": item.get("confidence", 0),
        } for item in failures]
        return self.llm.json(COVERAGE_REFINER_PROMPT, {
            "current_design": design,
            "representative_failures": evidence,
            "allowed_actions": ["add_category", "modify_definition"],
            "forbidden_actions": [
                "change_dimension", "delete_category", "merge_categories",
                "replace_category", "rename_category",
            ],
            "maximum_categories": None,
        }, "coverage_refiner")
