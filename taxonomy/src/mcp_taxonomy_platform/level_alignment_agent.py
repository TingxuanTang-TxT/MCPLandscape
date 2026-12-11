from __future__ import annotations

import re

from .agent_shared import dimension_concepts
from .model_api_client import LLM


LEVEL_ALIGNMENT_PROMPT = """You are the Global Level Aligner. The supplied fixed_ranks are authoritative, already occupy R0 through R1, and must never be regenerated, renamed, or included in ranks. Infer only the later semantic ranks from compact representatives of splitting dimensions observed across many root-to-leaf paths. Equivalent local dimensions must share a rank even when their wording differs. Return {"ranks":[{"rank":"R2","name":str,"definition":str}],"dimension_mapping":[{"dimension_name":str,"rank":"R2"}]}. Dynamic ranks must start at dynamic_rank_start, remain contiguous, and be ordered broad-to-specific. Do not change taxonomy membership or category boundaries.

Each global rank must represent exactly one clear decision axis, and every rank must be semantically distinct from all earlier ranks and from the supplied fixed ranks. Rank names must explicitly show the dimension/rank features. Never set names by simply combining axes with "and", "or", "&", or "/". Do not use vague or overlapping labels such as Domain and Capability, Operational Function, Operation Semantics, Access and Selection Mechanism, Input and Provider Context, Type, Subtype, Aspect, or Fine-Grained Parameter. Prefer precise labels when the observed dimensions support them. A definition must state the one classification question answered at that rank and distinguish it from adjacent ranks.

Observed dimensions may contain a finer local refinement of a fixed axis. Map it to an appropriate later rank, but do not copy the fixed rank's name or present the refinement as another occurrence of the fixed axis. Map every observed dimension_name exactly once. Use validation_feedback to correct a prior invalid response when supplied."""


def compact_alignment_dimensions(dimensions: list[dict], maximum: int,
                                 definition_characters: int = 360) -> list[dict]:
    """Aggregate repeated local dimensions and keep depth-stratified evidence.

    A large taxonomy can contain thousands of definition variants for a few
    hundred dimension names.  Sending every variant obscures the fixed-rank
    contract and wastes prompt tokens.  This preserves the most common
    definition for each normalized name, occurrence/depth statistics, and a
    bounded set of representatives spanning all observed depths.
    """
    if maximum < 1:
        raise ValueError("alignment prompt dimension limit must be positive")
    grouped: dict[str, dict] = {}
    for row in dimensions:
        name = re.sub(r"\s+", " ", str(row.get("splitting_dimension") or "").strip())
        if not name:
            continue
        normalized = name.casefold()
        definition = re.sub(
            r"\s+", " ", str(row.get("dimension_definition") or "").strip()
        )
        depth = int(row.get("depth") or 0)
        row_min_depth = int(row.get("min_depth") or depth)
        row_max_depth = int(row.get("max_depth") or depth)
        occurrences = max(1, int(row.get("occurrences") or 1))
        item = grouped.setdefault(normalized, {
            "splitting_dimension": name,
            "occurrences": 0,
            "min_depth": row_min_depth,
            "max_depth": row_max_depth,
            "definition_variants": [],
        })
        item["occurrences"] += occurrences
        item["min_depth"] = min(item["min_depth"], row_min_depth)
        item["max_depth"] = max(item["max_depth"], row_max_depth)
        item["definition_variants"].append((occurrences, len(definition), definition, depth))

    compact = []
    for item in grouped.values():
        variants = sorted(
            item.pop("definition_variants"),
            key=lambda value: (-value[0], -value[1], value[2].casefold()),
        )
        _occurrences, _length, definition, representative_depth = variants[0]
        compact.append({
            **item,
            "dimension_definition": definition[:definition_characters],
            "depth": representative_depth,
        })

    # Round-robin selection prevents frequent shallow dimensions from crowding
    # all deep-rank evidence out of a bounded prompt.
    buckets: dict[int, list[dict]] = {}
    for item in compact:
        buckets.setdefault(int(item["depth"]), []).append(item)
    for bucket in buckets.values():
        bucket.sort(key=lambda item: (
            -int(item["occurrences"]), str(item["splitting_dimension"]).casefold()
        ))
    selected = []
    while buckets and len(selected) < maximum:
        exhausted = []
        for depth in sorted(buckets):
            if len(selected) >= maximum:
                break
            selected.append(buckets[depth].pop(0))
            if not buckets[depth]:
                exhausted.append(depth)
        for depth in exhausted:
            buckets.pop(depth, None)
    return selected


def validate_alignment(result: dict, dimensions: list[dict], fixed_ranks: list[dict]) -> None:
    ranks = result.get("ranks") or []
    mappings = result.get("dimension_mapping") or []
    fixed_codes = [str(rank.get("rank")) for rank in fixed_ranks]
    expected_fixed_codes = [f"R{index}" for index in range(len(fixed_ranks))]
    if fixed_codes != expected_fixed_codes:
        raise ValueError("fixed ranks must be contiguous from R0")
    dynamic_start = len(fixed_ranks)
    expected_codes = [f"R{dynamic_start + index}" for index in range(len(ranks))]
    if not ranks or [str(rank.get("rank")) for rank in ranks] != expected_codes:
        raise ValueError(
            f"dynamic ranks must be non-empty and contiguous from R{dynamic_start}; "
            f"fixed R0-R{dynamic_start - 1} must not be regenerated"
        )
    names = []
    used_concepts = set()
    for fixed in fixed_ranks:
        used_concepts.update(dimension_concepts(str(fixed.get("name") or "")))
    for rank in ranks:
        name = str(rank.get("name") or "").strip()
        definition = str(rank.get("definition") or "").strip()
        normalized = re.sub(r"\s+", " ", name.casefold())
        if not name or len(name) > 60 or re.search(r"(?:\b(?:and|or)\b|[&/])", name, re.I):
            raise ValueError(f"rank name must be one concise axis: {name!r}")
        if normalized in {"type", "subtype", "aspect", "semantics", "fine-grained parameter"}:
            raise ValueError(f"rank name is ambiguous: {name!r}")
        if normalized in names:
            raise ValueError(f"duplicate rank name: {name!r}")
        concepts = dimension_concepts(name)
        if len(concepts) > 1:
            raise ValueError(f"rank {name!r} combines semantic axes {sorted(concepts)}")
        overlap = concepts & used_concepts
        if overlap:
            raise ValueError(f"rank {name!r} repeats semantic axis {sorted(overlap)}")
        if len(definition) < 20:
            raise ValueError(f"rank {name!r} needs a clearer definition")
        names.append(normalized)
        used_concepts.update(concepts)
    valid_codes = set(expected_codes)
    observed = {str(item.get("splitting_dimension") or "").strip().casefold() for item in dimensions}
    mapped = {str(item.get("dimension_name") or "").strip().casefold() for item in mappings}
    if observed != mapped or len(mappings) != len(observed):
        raise ValueError("dimension_mapping must cover every observed dimension exactly once")
    if any(str(item.get("rank")) not in valid_codes for item in mappings):
        raise ValueError("dimension_mapping references an unknown dynamic rank")


class LevelAlignmentAgent:
    def __init__(self, llm: LLM):
        self.llm = llm

    def align(self, dimensions, fixed_ranks=None):
        fixed_ranks = fixed_ranks or []
        feedback = []
        dynamic_start = f"R{len(fixed_ranks)}"
        for attempt in range(3):
            result = self.llm.json(
                LEVEL_ALIGNMENT_PROMPT,
                {
                    "fixed_ranks": fixed_ranks,
                    "dynamic_rank_start": dynamic_start,
                    "forbidden_fixed_rank_names": [
                        str(rank.get("name") or "") for rank in fixed_ranks
                    ],
                    "observed_dimensions": dimensions,
                    "validation_feedback": feedback,
                },
                "level_alignment" if attempt == 0 else f"level_alignment_retry_{attempt}",
            )
            try:
                validate_alignment(result, dimensions, fixed_ranks)
                return result
            except ValueError as exc:
                feedback.append(str(exc))
        raise ValueError("Level Alignment Agent could not produce distinct, clear ranks: " + "; ".join(feedback))
