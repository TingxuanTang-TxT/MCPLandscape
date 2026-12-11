from __future__ import annotations

from .model_api_client import LLM


SAMPLING_JUDGE_PROMPT = """You are an independent evaluator of MCP-tool taxonomy experiments.
Compare two anonymized candidates for the same semantic rank. Judge only from the supplied
held-out metrics, category designs, and held-out examples. Prefer a taxonomy that generalizes
to unseen tools, is mutually exclusive and collectively exhaustive, has clear and useful
boundaries, and avoids unnecessary complexity. Do not prefer a candidate merely because it
has more categories or larger construction samples. Return JSON with winner equal to A, B,
or tie; confidence between 0 and 1; and a concise rationale."""


class SamplingExperimentJudgeAgent:
    def __init__(self, llm: LLM):
        self.llm = llm

    def compare(self, rank: str, candidate_a: dict, candidate_b: dict) -> dict:
        return self.llm.json(
            SAMPLING_JUDGE_PROMPT,
            {
                "rank": rank,
                "candidate_A": candidate_a,
                "candidate_B": candidate_b,
                "evaluation_rule": (
                    "Use held-out generalization first, then MECE/coherence, boundary clarity, "
                    "balance, and finally parsimony."
                ),
            },
            "sampling_experiment_judge",
        )
