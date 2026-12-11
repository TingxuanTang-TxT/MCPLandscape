#!/usr/bin/env python3
"""Blind inter-model audit of a fixed taxonomy-quality cohort.

This is intentionally described as *simulated-reviewer* agreement.  It must not
be reported as agreement between human authors.  Two models independently label
the same seeded subset, after which the script reports raw agreement and
Cohen's kappa for assignment correctness and leaf comparability.  It also
compares each simulated reviewer with the primary taxonomy judge when those
labels are available.
"""

from __future__ import annotations

import argparse
import importlib.util
import json
from pathlib import Path
import random


LABELS = ("yes", "no", "uncertain")


def load_quality_module(path: Path):
    spec = importlib.util.spec_from_file_location("taxonomy_quality_eval", path)
    if spec is None or spec.loader is None:
        raise RuntimeError(f"Cannot load {path}")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def agreement(a: list[str], b: list[str]) -> dict:
    if len(a) != len(b) or not a:
        raise ValueError("Label vectors must have the same non-zero length")
    n = len(a)
    matrix = {left: {right: 0 for right in LABELS} for left in LABELS}
    for left, right in zip(a, b):
        if left not in LABELS or right not in LABELS:
            raise ValueError(f"Unexpected labels: {left!r}, {right!r}")
        matrix[left][right] += 1
    observed = sum(matrix[label][label] for label in LABELS) / n
    left_counts = {label: sum(matrix[label].values()) for label in LABELS}
    right_counts = {
        label: sum(matrix[row][label] for row in LABELS) for label in LABELS
    }
    expected = sum(left_counts[label] * right_counts[label] for label in LABELS) / (n * n)
    kappa = (observed - expected) / (1 - expected) if expected < 1 else 1.0
    return {
        "n": n,
        "raw_agreement_percentage": 100 * observed,
        "cohens_kappa": kappa,
        "confusion_matrix": matrix,
        "reviewer_1_counts": left_counts,
        "reviewer_2_counts": right_counts,
    }


def labels_by_id(rows: list[dict]) -> dict[int, dict]:
    return {int(row["sample_id"]): row for row in rows}


def compare(left: dict[int, dict], right: dict[int, dict], ids: list[int]) -> dict:
    shared = [sample_id for sample_id in ids if sample_id in left and sample_id in right]
    return {
        field: agreement(
            [str(left[sample_id][field]) for sample_id in shared],
            [str(right[sample_id][field]) for sample_id in shared],
        )
        for field in ("assignment", "comparability")
    }


def consensus_vs_primary(first: dict[int, dict], second: dict[int, dict],
                         primary: dict[int, dict], ids: list[int]) -> dict:
    """Compare primary judge only where the two blind reviewers agree."""
    output = {}
    for field in ("assignment", "comparability"):
        agreed = [
            sample_id for sample_id in ids
            if sample_id in first and sample_id in second and sample_id in primary
            and first[sample_id][field] == second[sample_id][field]
        ]
        output[field] = agreement(
            [str(first[sample_id][field]) for sample_id in agreed],
            [str(primary[sample_id][field]) for sample_id in agreed],
        )
        output[field]["consensus_cases"] = len(agreed)
        output[field]["excluded_reviewer_disagreements"] = len(ids) - len(agreed)
    return output


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument(
        "--evidence",
        default="exports/taxonomy-quality-evaluation-fixed300-structural/evaluation_evidence.jsonl",
    )
    parser.add_argument(
        "--output", default="exports/taxonomy-quality-simulated-reviewers"
    )
    parser.add_argument("--seed", type=int, default=20261002)
    parser.add_argument("--subset-size", type=int, default=100)
    parser.add_argument("--reviewer-1", default="gpt-5.5")
    parser.add_argument("--reviewer-2", default="gpt-5.4")
    parser.add_argument("--batch-size", type=int, default=5)
    parser.add_argument("--workers", type=int, default=8)
    args = parser.parse_args()

    project = Path(__file__).resolve().parents[1]
    quality = load_quality_module(project / "scripts/evaluate_taxonomy_quality.py")
    quality.load_env(project / ".env")
    evidence_path = project / args.evidence
    evidence = [json.loads(line) for line in evidence_path.read_text(encoding="utf-8").splitlines()]
    cases = [{key: value for key, value in row.items() if key != "judgement"} for row in evidence]

    # Exactly mirrors write_blinded_author_sheet: seed + 2, then first 100.
    random.Random(args.seed + 2).shuffle(cases)
    cases = cases[: min(args.subset_size, len(cases))]
    selected_ids = [int(case["sample_id"]) for case in cases]

    output = project / args.output
    output.mkdir(parents=True, exist_ok=True)
    (output / "blinded_cases.json").write_text(
        json.dumps({"seed": args.seed, "cases": cases}, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )

    reviewer_rows: dict[str, list[dict]] = {}
    usages: dict[str, dict] = {}
    for slot, model in (("reviewer_1", args.reviewer_1), ("reviewer_2", args.reviewer_2)):
        rows, usage = quality.judge_all(
            model,
            cases,
            args.batch_size,
            args.workers,
            output / f"{slot}_{model}_labels.json",
        )
        reviewer_rows[slot] = rows
        usages[slot] = usage

    first = labels_by_id(reviewer_rows["reviewer_1"])
    second = labels_by_id(reviewer_rows["reviewer_2"])
    primary = labels_by_id([row["judgement"] for row in evidence])
    summary = {
        "method": "independent blinded simulated reviewers; not human annotation",
        "seed": args.seed,
        "subset_size": len(selected_ids),
        "reviewer_1_model": args.reviewer_1,
        "reviewer_2_model": args.reviewer_2,
        "inter_model_agreement": compare(first, second, selected_ids),
        "reviewer_1_vs_primary_judge": compare(first, primary, selected_ids),
        "reviewer_2_vs_primary_judge": compare(second, primary, selected_ids),
        "reviewer_consensus_vs_primary_judge": consensus_vs_primary(
            first, second, primary, selected_ids
        ),
        "usage": usages,
    }
    (output / "summary.json").write_text(
        json.dumps(summary, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    print(json.dumps(summary, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
