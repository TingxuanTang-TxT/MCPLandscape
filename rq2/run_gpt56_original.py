#!/usr/bin/env python3
"""Original per-task subtree experiment using database node definitions."""

import runpy
import sys
from pathlib import Path


if not any(arg == "--node-definitions" or arg.startswith("--node-definitions=") for arg in sys.argv):
    sys.argv.extend(["--node-definitions", "none"])
if not any(arg == "--mapping" or arg.startswith("--mapping=") for arg in sys.argv):
    sys.argv.extend(["--mapping", str(Path(__file__).resolve().parents[1] / "data" / "processed" / "mcp_atlas" / "taxonomy_mapping.csv")])
if not any(arg == "--taxonomy-selection-mode" or arg.startswith("--taxonomy-selection-mode=") for arg in sys.argv):
    sys.argv.extend(["--taxonomy-selection-mode", "personalized-potential"])
if not any(arg == "--personalized-subtrees" or arg.startswith("--personalized-subtrees=") for arg in sys.argv):
    sys.argv.extend([
        "--personalized-subtrees",
        str(Path(__file__).resolve().parents[1] / "data" / "processed" / "mcp_atlas" / "first100_original_taxonomy_subtrees_personalized.jsonl"),
    ])
if not any(arg == "--tool-plan-mode" or arg.startswith("--tool-plan-mode=") for arg in sys.argv):
    sys.argv.extend(["--tool-plan-mode", "complete"])
if not any(arg == "--output" or arg.startswith("--output=") for arg in sys.argv):
    sys.argv.extend([
        "--output",
        str(Path(__file__).with_name("runs") / "gpt56_original_personalized_potential.jsonl"),
    ])
runpy.run_path(
    str(Path(__file__).with_name("run_gpt55_offline_replay.py")),
    run_name="__main__",
)
