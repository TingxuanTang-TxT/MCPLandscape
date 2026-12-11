from __future__ import annotations

from .agent_shared import CATEGORY_NAMING_RULE, semantic_tool, stabilize_designer_category_keys
from .model_api_client import LLM


DESIGNER_PROMPT = """You are designing nodes for an MCP-tool taxonomy whose leaves are used to retrieve alternative tools. Use only the supplied function signatures and descriptions. Propose one stable, single splitting dimension and at least two mutually exclusive, collectively exhaustive categories. If maximum_categories is an integer, never exceed it; if it is null, there is no numeric category cap. Return JSON with dimension_name, dimension_definition, rationale, terminal=false, and categories. Every category must have key, name, definition, inclusion_criteria, and exclusion_criteria. Never assign tools.

Optimize every split for eventual within-leaf practical substitutability. Tools in a final leaf should serve the same broad user goal and compatible action family so a user could reasonably consider them alternative options. Ordinary differences in argument names, authentication, provider-specific identifiers, target granularity, minor input/output formats, implementation, or data source may be adapted. Sharing only a topic, provider, implementation, or workflow is not enough; clearly complementary operations and incompatible side effects are not alternatives.

Set terminal=true with an empty categories array only when the supplied tools already meet that practical-alternative standard. Do not terminate merely because the node is small, narrow, difficult to split, or because no familiar taxonomy label comes to mind. If sampled pairs differ materially in user goal, action family, side effects, or workflow role, return terminal=false and split on one such unresolved semantic axis.

The path_context lists dimensions already used above this node. The new dimension must introduce exactly one different semantic question; never repeat, rename, or combine an ancestor axis. A materially different finer-grained question within the same broad semantic family is allowed only when it is necessary to make the eventual leaves interchangeable. In that case, dimension_definition must name the related ancestor dimension verbatim and explicitly contrast their decision boundaries. For example, after "Payload preparation" separates direct input from serialized objects, "Content format" may separately distinguish plain text from HTML. Use a short, concrete noun phrase that a reader can understand without seeing the categories. Do not join axes with "and", "or", "&", or "/". Avoid vague labels such as Type, Subtype, Aspect, Semantics, Domain and Capability, or Operational Function. The dimension_definition must state the single question that determines membership and explain how it differs from every ancestor dimension.

Functional interchangeability may require several future distinctions, but the current layer must never encode all of them at once. Choose the highest-priority unused axis for this split and explicitly defer the remaining distinctions to later child nodes. For example, when tools differ both by read/write action and by target entity, split the current layer only by Action type; a later child may split by Target entity. A leaf-validator suggestion such as "operation and target entity" is diagnostic evidence, not a dimension name to copy.

Useful distinct axes, only when supported by the tools and not already present, include Action semantics, Target entity, Result form, Interaction mode, Platform binding, Execution context, Operational scope, and Parameter specialization. Do not mechanically follow this list; terminate only when the tools satisfy the functional-interchangeability standard above.

""" + CATEGORY_NAMING_RULE

UNMAPPED_DOMAIN_DESIGNER_PROMPT = """You are the Designer Agent for the R0 Other category of an MCP-tool taxonomy. This prompt is used only to construct R1.

Using only the supplied function signatures and descriptions, split the tools in Other according to their primary use domain. Choose a concise dimension_name that clearly expresses this domain-based classification, and propose at least two clear, mutually exclusive, collectively exhaustive domain categories represented by the tools. Do not use "Unmapped use domain" as a fixed or required dimension name.

Return one JSON object with dimension_name, dimension_definition, rationale, terminal=false, and categories. Every category must contain key, name, definition, inclusion_criteria, and exclusion_criteria. If the tools cannot be meaningfully divided into at least two domains, return terminal=true with an empty categories array. Never assign tools. Use revision_feedback to correct a previous invalid response.

""" + CATEGORY_NAMING_RULE


class DesignerAgent:
    def __init__(self, llm: LLM):
        self.llm = llm

    def design(self, node, sample, maximum, ancestor_dimensions=None, revision_feedback=None):
        return stabilize_designer_category_keys(self.llm.json(DESIGNER_PROMPT, {
            "node": {"name": node["name"], "definition": node["definition"], "depth": node["depth"]},
            "path_context": ancestor_dimensions or [],
            "revision_feedback": revision_feedback or [],
            "maximum_categories": maximum,
            "sample_tools": [semantic_tool(tool) for tool in sample],
        }, "designer"))

    def design_unmapped_domains(self, node, sample, fixed_domains, revision_feedback=None):
        return stabilize_designer_category_keys(self.llm.json(UNMAPPED_DOMAIN_DESIGNER_PROMPT, {
            "node": {"name": node["name"], "definition": node["definition"], "depth": node["depth"]},
            "fixed_r0_domains": fixed_domains,
            "revision_feedback": revision_feedback or [],
            "maximum_categories": None,
            "sample_tools": [semantic_tool(tool) for tool in sample],
        }, "designer_unmapped_domains"))
