from __future__ import annotations

from .agent_shared import semantic_tool
from .model_api_client import LLM


CLASSIFIER_PROMPT = """You are mappingg MCP tools to a MCP-tool taxonomy. Use only each tool's function_signature and description. Assign every opaque tool_id to exactly one supplied category, or null only when no definition applies. Match the category's complete functional boundary—not topical similarity alone—including user goal, action and side effects, target granularity, result, and required input semantics. The taxonomy's final leaves are intended to contain functional alternatives. Return {"assignments":[{"tool_id":str,"category_key":str|null,"confidence":number}]}. Confidence must be between 0 and 1. Include every supplied opaque ID exactly once and invent no IDs or categories."""

PARENT_REROUTE_PROMPT = """You are a Parent Rerouting Classifier. Each supplied tool previously entered a child category where no valid subcategory applied. Reconsider it against the supplied parent design. Prefer a different category from rejected_category when another definition genuinely applies. Return null rather than forcing a wrong category. Return {"assignments":[{"tool_id":str,"category_key":str|null,"confidence":number}]}. Include every supplied opaque ID exactly once and invent no IDs or categories. Confidence must be between 0 and 1."""


class ClassifierAgent:
    def __init__(self, llm: LLM):
        self.llm = llm

    def classify(self, design, tools):
        return self._classify(CLASSIFIER_PROMPT, design, tools, "classifier")

    def reclassify_parent(self, design, tools, rejected_categories):
        return self._classify(
            PARENT_REROUTE_PROMPT,
            design,
            tools,
            "parent_reroute_classifier",
            rejected_categories,
        )

    def _classify(self, prompt, design, tools, operation, rejected_categories=None):
        opaque_to_real = {f"tool_{index:04d}": str(tool["id"]) for index, tool in enumerate(tools)}
        supplied = [semantic_tool(tool, opaque) for opaque, tool in zip(opaque_to_real, tools)]
        if rejected_categories is not None:
            for opaque, item in zip(opaque_to_real, supplied):
                item["rejected_category"] = rejected_categories.get(opaque_to_real[opaque])
        if hasattr(self.llm, "cached_json"):
            raw_response = self.llm.cached_json(
                prompt,
                {"design": design},
                {"tools": supplied},
                operation,
                use_batch=bool(
                    design.get("classifier_only")
                    and getattr(self.llm, "use_classifier_batch_api", False)
                ),
            )
        else:
            raw_response = self.llm.json(
                prompt, {"design": design, "tools": supplied}, operation
            )
        raw = raw_response.get("assignments", [])
        result = []
        seen = set()
        for item in raw:
            opaque = str(item.get("tool_id", ""))
            if opaque not in opaque_to_real or opaque in seen:
                continue
            seen.add(opaque)
            result.append({
                "tool_id": opaque_to_real[opaque],
                "category_key": item.get("category_key"),
                "confidence": min(1.0, max(0.0, float(item.get("confidence") or 0))),
                "reason": "no_applicable_category" if item.get("category_key") is None else None,
            })
        for opaque, real in opaque_to_real.items():
            if opaque not in seen:
                result.append({
                    "tool_id": real,
                    "category_key": None,
                    "confidence": 0.0,
                    "reason": "llm_output_missing",
                })
        return result
