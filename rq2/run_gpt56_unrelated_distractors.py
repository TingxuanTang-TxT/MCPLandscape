#!/usr/bin/env python3
"""Enriched experiment preserving ENABLED_TOOLS and adding unrelated tools."""

import runpy
import sys
from pathlib import Path


if not any(arg == "--candidate-mode" or arg.startswith("--candidate-mode=") for arg in sys.argv):
    sys.argv.extend(["--candidate-mode", "add-unrelated-distractors"])
if not any(arg == "--additional-distractors" or arg.startswith("--additional-distractors=") for arg in sys.argv):
    sys.argv.extend(["--additional-distractors", "15"])
if not any(arg == "--taxonomy-selection-mode" or arg.startswith("--taxonomy-selection-mode=") for arg in sys.argv):
    sys.argv.extend(["--taxonomy-selection-mode", "progressive"])
if not any(arg == "--tool-plan-mode" or arg.startswith("--tool-plan-mode=") for arg in sys.argv):
    sys.argv.extend(["--tool-plan-mode", "complete"])
if not any(arg == "--output" or arg.startswith("--output=") for arg in sys.argv):
    sys.argv.extend([
        "--output",
        str(Path(__file__).with_name("runs") / "gpt56_unrelated_distractors.jsonl"),
    ])
runpy.run_path(
    str(Path(__file__).with_name("run_gpt55_offline_replay.py")),
    run_name="__main__",
)
