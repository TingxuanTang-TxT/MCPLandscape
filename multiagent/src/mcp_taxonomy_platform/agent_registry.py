from __future__ import annotations

from dataclasses import dataclass

from .classifier_agent import ClassifierAgent
from .designer_agent import DesignerAgent
from .level_alignment_agent import LevelAlignmentAgent
from .leaf_interchangeability_validator_agent import LeafInterchangeabilityValidatorAgent
from .mece_validator_agent import MECEValidatorAgent
from .model_api_client import LLM
from .refiner_agent import RefinerAgent


@dataclass(frozen=True)
class TaxonomyAgents:
    """Named agent dependencies used by the BFS orchestration engine."""

    llm: LLM
    designer: DesignerAgent
    classifier: ClassifierAgent
    refiner: RefinerAgent
    mece_validator: MECEValidatorAgent
    level_alignment: LevelAlignmentAgent
    leaf_interchangeability_validator: LeafInterchangeabilityValidatorAgent

    @classmethod
    def from_llm(cls, llm: LLM) -> "TaxonomyAgents":
        return cls(
            llm=llm,
            designer=DesignerAgent(llm),
            classifier=ClassifierAgent(llm),
            refiner=RefinerAgent(llm),
            mece_validator=MECEValidatorAgent(llm),
            level_alignment=LevelAlignmentAgent(llm),
            leaf_interchangeability_validator=LeafInterchangeabilityValidatorAgent(llm),
        )
