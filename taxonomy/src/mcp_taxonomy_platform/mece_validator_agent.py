from __future__ import annotations

from .agent_shared import CATEGORY_NAMING_RULE
from .model_api_client import LLM


MECE_VALIDATOR_PROMPT = """You are the MECE validator. Audit one layer for mutual exclusivity, collective exhaustiveness, a single consistent dimension, clear boundaries, and useful granularity. Use the category definitions and sampled semantic examples. If repair is needed, return the complete repaired design. Return {"valid":bool,"issues":[str],"design":object}. Obey maximum_categories when it is an integer. Treat a coordinated category name as a naming defect and repair it without weakening the category boundary.

Also audit category cohesion for the downstream leaf objective: tools that remain together should be capable of becoming practical alternatives after further splits. Flag or repair boundaries that group tools solely by topic/provider while mixing user goals, incompatible action families or side effects, or complementary workflow roles. Do not force splits over minor differences in target granularity, parameters, data source, or result formatting.

""" + CATEGORY_NAMING_RULE


class MECEValidatorAgent:
    def __init__(self, llm: LLM):
        self.llm = llm

    def validate(self, design, examples, maximum):
        return self.llm.json(MECE_VALIDATOR_PROMPT, {
            "design": design,
            "sampled_tools_by_category": examples,
            "maximum_categories": maximum,
        }, "mece_validator")
