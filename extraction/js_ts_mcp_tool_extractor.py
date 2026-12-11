# -*- coding: utf-8 -*-
"""
JavaScript / TypeScript MCP Tool [redacted non-English text]

[redacted non-English text]:
  [redacted non-English text] JavaScript / TypeScript MCP Server [redacted non-English text]，[redacted non-English text] MCP Tool [redacted non-English text]，[redacted non-English text] Tool Handler / Entry Function，[redacted non-English text]:
  server_name、tool_name、description、signature、return。

[redacted non-English text]:
  1. [redacted non-English text] Python [redacted non-English text]，[redacted non-English text]:
     - [redacted non-English text]
     - [redacted non-English text]
     - [redacted non-English text]
     - [redacted non-English text] JSONL [redacted non-English text]
     - [redacted non-English text] summary [redacted non-English text] summary
     - [redacted non-English text]
  2. js_ts_mcp_tool_parser.mjs [redacted non-English text] Node AST [redacted non-English text]，[redacted non-English text]:
     - [redacted non-English text] TypeScript Compiler API [redacted non-English text] .ts/.tsx/.js/.jsx/.mjs/.cjs
     - [redacted non-English text] registerTool / legacy tool / low-level setRequestHandler
     - [redacted non-English text] inline handler [redacted non-English text] named handler

[redacted non-English text]:
  1. [redacted non-English text] Node.js，[redacted non-English text] node [redacted non-English text]。
  2. Node.js [redacted non-English text] typescript [redacted non-English text]。[redacted non-English text]:
     - [redacted non-English text] G:\\ [redacted non-English text]: npm install typescript
     - [redacted non-English text]: npm install -g typescript
     - [redacted non-English text] TYPESCRIPT_MODULE_PATH [redacted non-English text] typescript [redacted non-English text]
  3. [redacted non-English text] js_ts_mcp_tool_parser.mjs [redacted non-English text]，[redacted non-English text] --parser [redacted non-English text]。
  4. [redacted non-English text]:
     - [redacted non-English text] --project-dir，[redacted non-English text] MCP Server [redacted non-English text]。
     - [redacted non-English text] --root-dir，[redacted non-English text] MCP Server [redacted non-English text]。

[redacted non-English text]:
  [redacted non-English text] TypeScript [redacted non-English text] JavaScript:
  python js_ts_mcp_tool_extractor.py --help

  [redacted non-English text] TypeScript [redacted non-English text] JavaScript:
  python js_ts_mcp_tool_extractor.py --help
  python js_ts_mcp_tool_extractor.py --help

([redacted non-English text]) [redacted non-English text]:
  python js_ts_mcp_tool_extractor.py --help
  python js_ts_mcp_tool_extractor.py --help
    
  [redacted non-English text]，[redacted non-English text]:
  python js_ts_mcp_tool_extractor.py --help

[redacted non-English text]:
  --project-dir PATH
      [redacted non-English text] MCP Server [redacted non-English text]。[redacted non-English text] --root-dir [redacted non-English text]。

  --root-dir PATH
      [redacted non-English text]。[redacted non-English text] MCP Server [redacted non-English text]。
      [redacted non-English text] --project-dir [redacted non-English text]。

  --language typescript|javascript|both
      [redacted non-English text] TypeScript、JavaScript [redacted non-English text]。[redacted non-English text] both。

  --parser PATH
      Node AST parser [redacted non-English text]。[redacted non-English text] js_ts_mcp_tool_parser.mjs。

  --node PATH
      Node.js [redacted non-English text]。[redacted non-English text] node。

  --workers N
      [redacted non-English text]。[redacted non-English text] min(32, max(4, CPU[redacted non-English text] * 2))。

  --resume
      [redacted non-English text]。[redacted non-English text] Tool JSONL，
      [redacted non-English text] summary [redacted non-English text]，[redacted non-English text]。

  --include-location
      [redacted non-English text] JSONL [redacted non-English text] server_name、tool_name、description、signature、return。
      [redacted non-English text] language、file_path、line、end_line、pattern、confidence。

  --global-summary PATH
      [redacted non-English text] JSON [redacted non-English text]。[redacted non-English text] js_ts_mcp_tool_global_summary.json。

  --project-summary-name NAME
      [redacted non-English text] MCP Server [redacted non-English text] JSON [redacted non-English text]。
      [redacted non-English text] mcp_tool_extraction_summary.json。summary [redacted non-English text] languages.typescript
      [redacted non-English text] languages.javascript [redacted non-English text]。

  --failures PATH
      [redacted non-English text]。[redacted non-English text]、parser [redacted non-English text]、[redacted non-English text] JSONL。

  --progress-every N
      [redacted non-English text] N [redacted non-English text] stderr [redacted non-English text]。[redacted non-English text] 100；[redacted non-English text] 0 [redacted non-English text]。

  --max-file-size-mb N
      [redacted non-English text] N MB [redacted non-English text] .ts/.tsx/.js/.jsx/.mjs/.cjs [redacted non-English text]。[redacted non-English text] 2。
"""

from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
import time
from collections import Counter
from concurrent.futures import ThreadPoolExecutor, as_completed
from contextlib import nullcontext
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, Iterable, List, Optional, Sequence, Set, Tuple


PROJECT_TOOLS_NAMES = {
    "typescript": "V2-typescript_mcp_tools.jsonl",
    "javascript": "V2-javascript_mcp_tools.jsonl",
}
PROJECT_SUMMARY_DEFAULT = "mcp_tool_extraction_summary.json"
GLOBAL_SUMMARY_DEFAULT = "js_ts_mcp_tool_global_summary.json"
# The parser also covers direct identifiers, static tool collections, object
# definitions, and cross-file tool objects.
PARSER_BACKEND = "ts_compiler_api_mcp_v2"
CORE_OUTPUT_FIELDS = ("server_name", "tool_name", "description", "signature", "return")
LOCATION_OUTPUT_FIELDS = (
    "language",
    "file_path",
    "line",
    "end_line",
    "pattern",
    "confidence",
)
PATTERN_NAMES = (
    "register_tool_inline",
    "register_tool_named_handler",
    "register_tool_identifier",
    "register_tool_wrapper_object",
    "legacy_tool_inline",
    "legacy_tool_named_handler",
    "tool_definition_array",
    "tool_definition_object",
    "tool_definition_object_map",
    "low_level_tools_list_static",
    "low_level_call_dispatch_named",
    "low_level_call_dispatch_inline",
)
SKIP_ROOT_DIRS = {
    "$recycle.bin",
    ".git",
    ".hg",
    ".svn",
    "system volume information",
}


@dataclass
class ProjectResult:
    server_name: str
    project_path: str
    tools_by_language: Dict[str, List[Dict[str, Any]]]
    failures: List[Dict[str, Any]]
    summary: Dict[str, Any]


def default_workers() -> int:
    return min(32, max(4, (os.cpu_count() or 4) * 2))


def current_timestamp() -> str:
    return datetime.now().astimezone().isoformat(timespec="seconds")


def path_to_text(path: Path) -> str:
    return str(path.resolve()).replace("\\", "/")


def requested_languages(language: str) -> List[str]:
    if language == "both":
        return ["typescript", "javascript"]
    return [language]


def should_skip_root_dir(dirname: str) -> bool:
    return dirname.lower() in SKIP_ROOT_DIRS


def is_simple_filename(name: str) -> bool:
    path = Path(name)
    return (
        bool(name)
        and not path.is_absolute()
        and path.name == name
        and "/" not in name
        and "\\" not in name
    )


def project_summary_path(project_dir: Path, summary_name: str) -> Path:
    return project_dir / summary_name


def project_tools_path(project_dir: Path, language: str) -> Path:
    return project_dir / PROJECT_TOOLS_NAMES[language]


def public_tool_record(tool: Dict[str, Any], include_location: bool) -> Dict[str, Any]:
    fields = (
        (*CORE_OUTPUT_FIELDS, *LOCATION_OUTPUT_FIELDS)
        if include_location
        else CORE_OUTPUT_FIELDS
    )
    return {field: tool.get(field) for field in fields}


def public_tool_records(
    tools: Sequence[Dict[str, Any]],
    include_location: bool,
) -> List[Dict[str, Any]]:
    return [public_tool_record(tool, include_location) for tool in tools]


def write_jsonl(handle: Any, rows: Sequence[Dict[str, Any]]) -> None:
    for row in rows:
        handle.write(json.dumps(row, ensure_ascii=False, separators=(",", ":")) + "\n")


def write_json_file(path: Path, data: Dict[str, Any]) -> None:
    if path.parent:
        path.parent.mkdir(parents=True, exist_ok=True)
    tmp_path = path.with_name(f".{path.name}.{os.getpid()}.{time.time_ns()}.tmp")
    try:
        with tmp_path.open("w", encoding="utf-8", newline="\n") as handle:
            json.dump(data, handle, ensure_ascii=False, indent=2)
            handle.write("\n")
        os.replace(tmp_path, path)
    except Exception:
        try:
            if tmp_path.exists():
                tmp_path.unlink()
        except OSError:
            pass
        raise


def write_jsonl_file(path: Path, rows: Sequence[Dict[str, Any]]) -> None:
    if path.parent:
        path.parent.mkdir(parents=True, exist_ok=True)
    tmp_path = path.with_name(f".{path.name}.{os.getpid()}.{time.time_ns()}.tmp")
    try:
        with tmp_path.open("w", encoding="utf-8", newline="\n") as handle:
            write_jsonl(handle, rows)
        os.replace(tmp_path, path)
    except Exception:
        try:
            if tmp_path.exists():
                tmp_path.unlink()
        except OSError:
            pass
        raise


def load_json_dict(path: Path) -> Optional[Dict[str, Any]]:
    try:
        with path.open("r", encoding="utf-8") as handle:
            data = json.load(handle)
    except (OSError, json.JSONDecodeError):
        return None
    return data if isinstance(data, dict) else None


def make_failure(
    server_name: str,
    file_path: Optional[str],
    stage: str,
    error: BaseException | str,
    language: Optional[str] = None,
) -> Dict[str, Any]:
    return {
        "server_name": server_name,
        "language": language,
        "file_path": file_path,
        "stage": stage,
        "error_type": type(error).__name__ if isinstance(error, BaseException) else "Error",
        "error": str(error),
    }


def discover_projects(args: argparse.Namespace) -> List[Tuple[str, Path]]:
    if args.project_dir:
        project_dir = Path(args.project_dir).resolve()
        return [(project_dir.name, project_dir)]

    root_dir = Path(args.root_dir).resolve()
    projects: List[Tuple[str, Path]] = []
    for child in sorted(root_dir.iterdir(), key=lambda item: item.name.lower()):
        if child.is_dir() and not should_skip_root_dir(child.name):
            projects.append((child.name, child))
    return projects


def language_summary_from_tools(
    language: str,
    project_dir: Path,
    parser_backend: str,
    parser_stats: Dict[str, Any],
    raw_tool_count: int,
    pattern_counts_raw: Dict[str, int],
    tools: Sequence[Dict[str, Any]],
    failures: Sequence[Dict[str, Any]],
    elapsed_ms: int,
) -> Dict[str, Any]:
    unique_tool_count = len(tools)
    with_description_count = sum(1 for tool in tools if tool.get("description"))
    with_return_count = sum(1 for tool in tools if tool.get("return"))
    pattern_counts = {pattern: int(pattern_counts_raw.get(pattern, 0)) for pattern in PATTERN_NAMES}
    for pattern, count in pattern_counts_raw.items():
        if pattern not in pattern_counts:
            pattern_counts[pattern] = int(count)

    return {
        "tool_jsonl": PROJECT_TOOLS_NAMES[language],
        "tool_jsonl_path": path_to_text(project_tools_path(project_dir, language)),
        "parser_backend": parser_backend,
        "parsed_files": int(parser_stats.get("parsed_files") or 0),
        "skipped_large_files": int(parser_stats.get("skipped_large_files") or 0),
        "parse_failure_count": int(parser_stats.get("parse_failure_count") or 0),
        "failure_count": len(failures),
        "raw_tool_count": raw_tool_count,
        "unique_tool_count": unique_tool_count,
        "duplicate_tool_count": max(0, raw_tool_count - unique_tool_count),
        "pattern_counts_raw": pattern_counts,
        "description": {
            "with_description_count": with_description_count,
            "without_description_count": unique_tool_count - with_description_count,
        },
        "return": {
            "with_return_count": with_return_count,
            "without_return_count": unique_tool_count - with_return_count,
        },
        "elapsed_ms": elapsed_ms,
        "tools": [
            {
                "tool_name": tool.get("tool_name"),
                "signature": tool.get("signature"),
                "return": tool.get("return"),
                "description_present": bool(tool.get("description")),
                "pattern": tool.get("pattern"),
                "confidence": tool.get("confidence"),
                "file_path": tool.get("file_path"),
                "line": tool.get("line"),
            }
            for tool in tools
        ],
    }


def build_project_summary(
    server_name: str,
    project_dir: Path,
    language_request: str,
    language_summaries: Dict[str, Dict[str, Any]],
    elapsed_ms: int,
) -> Dict[str, Any]:
    total_unique = sum(int(item.get("unique_tool_count") or 0) for item in language_summaries.values())
    total_raw = sum(int(item.get("raw_tool_count") or 0) for item in language_summaries.values())
    total_failures = sum(int(item.get("failure_count") or 0) for item in language_summaries.values())
    total_parsed_files = sum(int(item.get("parsed_files") or 0) for item in language_summaries.values())

    return {
        "schema_version": 2,
        "extractor": "js_ts_mcp_tool_extractor",
        "parser_backend": next(
            (
                item.get("parser_backend")
                for item in language_summaries.values()
                if item.get("parser_backend")
            ),
            PARSER_BACKEND,
        ),
        "generated_at": current_timestamp(),
        "server_name": server_name,
        "project_path": path_to_text(project_dir),
        "language_request": language_request,
        "totals": {
            "raw_tool_count": total_raw,
            "unique_tool_count": total_unique,
            "duplicate_tool_count": max(0, total_raw - total_unique),
            "failure_count": total_failures,
            "parsed_files": total_parsed_files,
            "elapsed_ms": elapsed_ms,
        },
        "languages": language_summaries,
    }


def compact_server_summary(summary: Dict[str, Any], languages: Sequence[str]) -> Dict[str, Any]:
    compact_languages: Dict[str, Dict[str, Any]] = {}
    for language in languages:
        item = (summary.get("languages") or {}).get(language) or {}
        compact_languages[language] = {
            "parser_backend": item.get("parser_backend"),
            "raw_tool_count": int(item.get("raw_tool_count") or 0),
            "unique_tool_count": int(item.get("unique_tool_count") or 0),
            "duplicate_tool_count": int(item.get("duplicate_tool_count") or 0),
            "failure_count": int(item.get("failure_count") or 0),
            "parsed_files": int(item.get("parsed_files") or 0),
        }
    return {
        "server_name": summary.get("server_name"),
        "project_path": summary.get("project_path"),
        "languages": compact_languages,
    }


def sum_language_field(
    summaries: Sequence[Dict[str, Any]],
    language: str,
    field: str,
) -> int:
    total = 0
    for summary in summaries:
        item = (summary.get("languages") or {}).get(language) or {}
        try:
            total += int(item.get(field) or 0)
        except (TypeError, ValueError):
            continue
    return total


def sum_language_nested(
    summaries: Sequence[Dict[str, Any]],
    language: str,
    section: str,
    field: str,
) -> int:
    total = 0
    for summary in summaries:
        item = (summary.get("languages") or {}).get(language) or {}
        nested = item.get(section) or {}
        try:
            total += int(nested.get(field) or 0)
        except (TypeError, ValueError):
            continue
    return total


def merge_language_patterns(
    summaries: Sequence[Dict[str, Any]],
    language: str,
) -> Dict[str, int]:
    counter: Counter[str] = Counter()
    for summary in summaries:
        item = (summary.get("languages") or {}).get(language) or {}
        for pattern, count in (item.get("pattern_counts_raw") or {}).items():
            try:
                counter[str(pattern)] += int(count)
            except (TypeError, ValueError):
                continue
    result = {pattern: int(counter.get(pattern, 0)) for pattern in PATTERN_NAMES}
    for pattern in sorted(counter):
        if pattern not in result:
            result[pattern] = int(counter[pattern])
    return result


def build_global_summary(
    all_projects: Sequence[Tuple[str, Path]],
    scanned_summaries: Sequence[Dict[str, Any]],
    resumed_summaries: Sequence[Dict[str, Any]],
    missing_resume_summary_count: int,
    args: argparse.Namespace,
    elapsed_ms: int,
) -> Dict[str, Any]:
    languages = requested_languages(args.language)
    all_summaries = [*resumed_summaries, *scanned_summaries]
    language_totals: Dict[str, Dict[str, Any]] = {}

    for language in languages:
        processed_server_count = sum(
            1 for summary in all_summaries if language in (summary.get("languages") or {})
        )
        server_project_with_tool_count = sum(
            1
            for summary in all_summaries
            if int(((summary.get("languages") or {}).get(language) or {}).get("unique_tool_count") or 0) > 0
        )
        language_totals[language] = {
            "processed_server_count": processed_server_count,
            "server_project_with_tool_count": server_project_with_tool_count,
            "parsed_files": sum_language_field(all_summaries, language, "parsed_files"),
            "skipped_large_files": sum_language_field(all_summaries, language, "skipped_large_files"),
            "parse_failure_count": sum_language_field(all_summaries, language, "parse_failure_count"),
            "failure_count": sum_language_field(all_summaries, language, "failure_count"),
            "raw_tool_count": sum_language_field(all_summaries, language, "raw_tool_count"),
            "unique_tool_count": sum_language_field(all_summaries, language, "unique_tool_count"),
            "duplicate_tool_count": sum_language_field(all_summaries, language, "duplicate_tool_count"),
            "pattern_counts_raw": merge_language_patterns(all_summaries, language),
            "description": {
                "with_description_count": sum_language_nested(
                    all_summaries,
                    language,
                    "description",
                    "with_description_count",
                ),
                "without_description_count": sum_language_nested(
                    all_summaries,
                    language,
                    "description",
                    "without_description_count",
                ),
            },
            "return": {
                "with_return_count": sum_language_nested(
                    all_summaries,
                    language,
                    "return",
                    "with_return_count",
                ),
                "without_return_count": sum_language_nested(
                    all_summaries,
                    language,
                    "return",
                    "without_return_count",
                ),
            },
        }

    input_mode = "project_dir" if args.project_dir else "root_dir"
    return {
        "schema_version": 2,
        "extractor": "js_ts_mcp_tool_extractor",
        "parser_backend": PARSER_BACKEND,
        "generated_at": current_timestamp(),
        "language": args.language,
        "input": {
            "mode": input_mode,
            "path": path_to_text(Path(args.project_dir or args.root_dir)),
        },
        "config": {
            "parser": path_to_text(Path(args.parser)),
            "parser_backend": PARSER_BACKEND,
            "node": args.node,
            "workers": args.workers,
            "resume": bool(args.resume),
            "include_location": bool(args.include_location),
            "max_file_size_mb": args.max_file_size_mb,
            "typescript_module_path": getattr(args, "typescript_module_path", None),
        },
        "output": {
            "typescript_tools_jsonl": PROJECT_TOOLS_NAMES["typescript"],
            "javascript_tools_jsonl": PROJECT_TOOLS_NAMES["javascript"],
            "project_summary_name": args.project_summary_name,
            "global_summary": args.global_summary,
            "failures_jsonl": args.failures,
        },
        "totals": {
            "server_count": len(all_projects),
            "processed_server_count": len(all_summaries),
            "scanned_server_count": len(scanned_summaries),
            "resumed_server_count": len(resumed_summaries),
            "missing_resume_summary_count": missing_resume_summary_count,
            "elapsed_ms": elapsed_ms,
        },
        "languages": language_totals,
        "servers": sorted(
            (compact_server_summary(summary, languages) for summary in all_summaries),
            key=lambda item: str(item.get("server_name") or "").lower(),
        ),
    }


def project_has_complete_outputs(
    project_dir: Path,
    summary_name: str,
    languages: Sequence[str],
) -> Tuple[bool, Optional[Dict[str, Any]]]:
    summary = load_json_dict(project_summary_path(project_dir, summary_name))
    if summary is None:
        return False, None
    summary_languages = summary.get("languages") or {}
    for language in languages:
        if language not in summary_languages:
            return False, summary
        if (summary_languages.get(language) or {}).get("parser_backend") != PARSER_BACKEND:
            return False, summary
        if not project_tools_path(project_dir, language).exists():
            return False, summary
    return True, summary


def parser_environment(typescript_module_path: Optional[str]) -> Dict[str, str]:
    env = os.environ.copy()
    if typescript_module_path and not env.get("TYPESCRIPT_MODULE_PATH"):
        env["TYPESCRIPT_MODULE_PATH"] = typescript_module_path
    return env


def run_parser(
    node: str,
    parser: Path,
    project_dir: Path,
    language: str,
    max_file_size_mb: float,
    typescript_module_path: Optional[str] = None,
) -> Dict[str, Any]:
    command = [
        node,
        str(parser),
        "--project-dir",
        str(project_dir),
        "--language",
        language,
        "--max-file-size-mb",
        str(max_file_size_mb),
    ]
    completed = subprocess.run(
        command,
        cwd=str(parser.parent),
        text=True,
        encoding="utf-8",
        errors="strict",
        capture_output=True,
        env=parser_environment(typescript_module_path),
    )
    if completed.returncode != 0:
        raise RuntimeError(completed.stderr.strip() or completed.stdout.strip())
    try:
        return json.loads(completed.stdout)
    except json.JSONDecodeError as exc:
        raise RuntimeError(f"Parser returned invalid JSON: {exc}") from exc


def analyze_project(
    server_name: str,
    project_dir: Path,
    args: argparse.Namespace,
) -> ProjectResult:
    started_at = time.perf_counter()
    languages = requested_languages(args.language)
    parser_result = run_parser(
        node=args.node,
        parser=Path(args.parser).resolve(),
        project_dir=project_dir,
        language=args.language,
        max_file_size_mb=args.max_file_size_mb,
        typescript_module_path=getattr(args, "typescript_module_path", None),
    )
    elapsed_ms = int((time.perf_counter() - started_at) * 1000)

    all_failures = list(parser_result.get("failures") or [])
    parser_backend = parser_result.get("parser_backend") or PARSER_BACKEND
    tools_by_language: Dict[str, List[Dict[str, Any]]] = {}
    summaries_by_language: Dict[str, Dict[str, Any]] = {}
    parser_tools = parser_result.get("tools") or {}
    parser_stats = parser_result.get("stats") or {}
    raw_tool_counts = parser_result.get("raw_tool_counts") or {}
    pattern_counts_raw = parser_result.get("pattern_counts_raw") or {}

    for language in languages:
        tools = list(parser_tools.get(language) or [])
        tools_by_language[language] = tools
        language_failures = [
            failure
            for failure in all_failures
            if failure.get("language") in (language, None)
        ]
        summaries_by_language[language] = language_summary_from_tools(
            language=language,
            project_dir=project_dir,
            parser_backend=parser_backend,
            parser_stats=parser_stats.get(language) or {},
            raw_tool_count=int(raw_tool_counts.get(language) or len(tools)),
            pattern_counts_raw=pattern_counts_raw.get(language) or {},
            tools=tools,
            failures=language_failures,
            elapsed_ms=elapsed_ms,
        )

    summary = build_project_summary(
        server_name=server_name,
        project_dir=project_dir,
        language_request=args.language,
        language_summaries=summaries_by_language,
        elapsed_ms=elapsed_ms,
    )
    return ProjectResult(
        server_name=server_name,
        project_path=path_to_text(project_dir),
        tools_by_language=tools_by_language,
        failures=all_failures,
        summary=summary,
    )


def write_project_outputs(
    result: ProjectResult,
    project_dir: Path,
    args: argparse.Namespace,
) -> List[Dict[str, Any]]:
    failures: List[Dict[str, Any]] = []
    for language in requested_languages(args.language):
        try:
            write_jsonl_file(
                project_tools_path(project_dir, language),
                public_tool_records(result.tools_by_language.get(language, []), args.include_location),
            )
        except OSError as exc:
            failures.append(
                make_failure(
                    result.server_name,
                    PROJECT_TOOLS_NAMES[language],
                    "write_project_tools",
                    exc,
                    language,
                )
            )

    if failures:
        for failure in failures:
            language = failure.get("language")
            if language in result.summary.get("languages", {}):
                item = result.summary["languages"][language]
                item["failure_count"] = int(item.get("failure_count") or 0) + 1

    try:
        write_json_file(project_summary_path(project_dir, args.project_summary_name), result.summary)
    except OSError as exc:
        failures.append(
            make_failure(
                result.server_name,
                args.project_summary_name,
                "write_project_summary",
                exc,
                None,
            )
        )
    return failures


def open_failure_handle(path_text: Optional[str], append: bool):
    if not path_text:
        return nullcontext(None)
    output_path = Path(path_text)
    if output_path.parent and str(output_path.parent) != ".":
        output_path.parent.mkdir(parents=True, exist_ok=True)
    mode = "a" if append else "w"
    return output_path.open(mode, encoding="utf-8", newline="\n")


def check_parser_dependencies(args: argparse.Namespace) -> None:
    command = [args.node, str(Path(args.parser).resolve()), "--check-deps"]
    if args.project_dir:
        command.extend(["--project-dir", str(Path(args.project_dir).resolve())])
    completed = subprocess.run(
        command,
        cwd=str(Path(args.parser).resolve().parent),
        text=True,
        encoding="utf-8",
        errors="strict",
        capture_output=True,
    )
    if completed.returncode != 0:
        raise SystemExit(
            "Node parser [redacted non-English text]。[redacted non-English text] Node.js [redacted non-English text]，[redacted non-English text] typescript [redacted non-English text]。\n"
            f"[redacted non-English text]: {' '.join(command)}\n"
            f"[redacted non-English text]: {completed.stderr.strip() or completed.stdout.strip()}"
        )
    try:
        data = json.loads(completed.stdout)
    except json.JSONDecodeError:
        data = {}
    module_path = data.get("typescript_module_path")
    if isinstance(module_path, str) and module_path:
        args.typescript_module_path = module_path
    else:
        args.typescript_module_path = None


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="[redacted non-English text] JavaScript / TypeScript MCP Tool [redacted non-English text]。"
    )
    source_group = parser.add_mutually_exclusive_group(required=True)
    source_group.add_argument("--project-dir", help="[redacted non-English text] MCP Server [redacted non-English text]。")
    source_group.add_argument("--root-dir", help="[redacted non-English text] MCP Server [redacted non-English text]。")

    parser.add_argument(
        "--language",
        choices=("typescript", "javascript", "both"),
        default="both",
        help="[redacted non-English text] TypeScript、JavaScript [redacted non-English text]。[redacted non-English text] both。",
    )
    parser.add_argument(
        "--parser",
        default=str(Path(__file__).resolve().with_name("js_ts_mcp_tool_parser.mjs")),
        help="Node AST parser [redacted non-English text]。[redacted non-English text] js_ts_mcp_tool_parser.mjs。",
    )
    parser.add_argument(
        "--node",
        default="node",
        help="Node.js [redacted non-English text]。[redacted non-English text] node。",
    )
    parser.add_argument(
        "--workers",
        type=int,
        default=default_workers(),
        help=f"[redacted non-English text]。[redacted non-English text] {default_workers()}。",
    )
    parser.add_argument(
        "--resume",
        action="store_true",
        help="[redacted non-English text]，[redacted non-English text] summary [redacted non-English text]。",
    )
    parser.add_argument(
        "--include-location",
        action="store_true",
        help="[redacted non-English text] language、file_path、line、end_line、pattern、confidence。",
    )
    parser.add_argument(
        "--global-summary",
        default=GLOBAL_SUMMARY_DEFAULT,
        help=f"[redacted non-English text] JSON [redacted non-English text]。[redacted non-English text] {GLOBAL_SUMMARY_DEFAULT}。",
    )
    parser.add_argument(
        "--project-summary-name",
        default=PROJECT_SUMMARY_DEFAULT,
        help=f"[redacted non-English text] summary [redacted non-English text]。[redacted non-English text] {PROJECT_SUMMARY_DEFAULT}。",
    )
    parser.add_argument(
        "--failures",
        help="[redacted non-English text]。[redacted non-English text] JSONL [redacted non-English text]。",
    )
    parser.add_argument(
        "--progress-every",
        type=int,
        default=100,
        help="[redacted non-English text] N [redacted non-English text]。[redacted non-English text] 100；[redacted non-English text] 0 [redacted non-English text]。",
    )
    parser.add_argument(
        "--max-file-size-mb",
        type=float,
        default=2.0,
        help="[redacted non-English text] N MB [redacted non-English text] JS/TS [redacted non-English text]。[redacted non-English text] 2。",
    )
    return parser.parse_args()


def validate_args(args: argparse.Namespace) -> None:
    if args.workers < 1:
        raise SystemExit("--workers [redacted non-English text] 1")
    if args.progress_every < 0:
        raise SystemExit("--progress-every [redacted non-English text] 0")
    if args.max_file_size_mb <= 0:
        raise SystemExit("--max-file-size-mb [redacted non-English text] 0")
    if not is_simple_filename(args.project_summary_name):
        raise SystemExit("--project-summary-name [redacted non-English text]，[redacted non-English text]")

    input_path = Path(args.project_dir or args.root_dir)
    if not input_path.exists():
        raise SystemExit(f"[redacted non-English text]: {input_path}")
    if not input_path.is_dir():
        raise SystemExit(f"[redacted non-English text]: {input_path}")

    parser_path = Path(args.parser)
    if not parser_path.exists():
        raise SystemExit(f"Node parser [redacted non-English text]: {parser_path}")
    if not parser_path.is_file():
        raise SystemExit(f"Node parser [redacted non-English text]: {parser_path}")

    global_summary_path = Path(args.global_summary).resolve()
    if args.failures:
        failures_path = Path(args.failures).resolve()
        if failures_path == global_summary_path:
            raise SystemExit("--failures [redacted non-English text] --global-summary [redacted non-English text]")


def print_progress(
    processed: int,
    total: int,
    summaries: Sequence[Dict[str, Any]],
    languages: Sequence[str],
) -> None:
    counts = []
    for language in languages:
        total_tools = sum_language_field(summaries, language, "unique_tool_count")
        counts.append(f"{language}_tools={total_tools}")
    print(
        f"[progress] projects={processed}/{total}, " + ", ".join(counts),
        file=sys.stderr,
        flush=True,
    )


def main() -> int:
    started_at = time.perf_counter()
    args = parse_args()
    validate_args(args)
    check_parser_dependencies(args)

    all_projects = discover_projects(args)
    languages = requested_languages(args.language)
    if not all_projects:
        print("[redacted non-English text]。", file=sys.stderr)
        global_summary = build_global_summary(
            all_projects=[],
            scanned_summaries=[],
            resumed_summaries=[],
            missing_resume_summary_count=0,
            args=args,
            elapsed_ms=int((time.perf_counter() - started_at) * 1000),
        )
        write_json_file(Path(args.global_summary), global_summary)
        return 0

    resumed_summaries: List[Dict[str, Any]] = []
    missing_resume_summary_count = 0
    projects = list(all_projects)
    if args.resume:
        pending_projects: List[Tuple[str, Path]] = []
        for server_name, project_dir in all_projects:
            complete, summary = project_has_complete_outputs(
                project_dir,
                args.project_summary_name,
                languages,
            )
            if complete and summary is not None:
                resumed_summaries.append(summary)
            else:
                if summary is None:
                    missing_resume_summary_count += 1
                pending_projects.append((server_name, project_dir))
        projects = pending_projects

    if not projects:
        print("[redacted non-English text]，[redacted non-English text]。", file=sys.stderr)
        global_summary = build_global_summary(
            all_projects=all_projects,
            scanned_summaries=[],
            resumed_summaries=resumed_summaries,
            missing_resume_summary_count=missing_resume_summary_count,
            args=args,
            elapsed_ms=int((time.perf_counter() - started_at) * 1000),
        )
        write_json_file(Path(args.global_summary), global_summary)
        return 0

    worker_count = min(args.workers, len(projects))
    print(
        (
            f"[redacted non-English text]: pending_projects={len(projects)}, workers={worker_count}, "
            f"resumed_projects={len(resumed_summaries)}, language={args.language}"
        ),
        file=sys.stderr,
        flush=True,
    )

    scanned_summaries: List[Dict[str, Any]] = []
    processed = 0
    failure_append = bool(args.resume and args.failures and Path(args.failures).exists())

    with open_failure_handle(args.failures, append=failure_append) as failure_handle:
        with ThreadPoolExecutor(max_workers=worker_count) as executor:
            future_to_project = {
                executor.submit(analyze_project, server_name, project_dir, args): (
                    server_name,
                    project_dir,
                )
                for server_name, project_dir in projects
            }

            for future in as_completed(future_to_project):
                server_name, project_dir = future_to_project[future]
                processed += 1

                try:
                    result = future.result()
                except Exception as exc:
                    failures = [
                        make_failure(
                            server_name,
                            path_to_text(project_dir),
                            "project",
                            exc,
                            None,
                        )
                    ]
                    language_summaries = {
                        language: language_summary_from_tools(
                            language=language,
                            project_dir=project_dir,
                            parser_backend=PARSER_BACKEND,
                            parser_stats={},
                            raw_tool_count=0,
                            pattern_counts_raw={},
                            tools=[],
                            failures=failures,
                            elapsed_ms=0,
                        )
                        for language in languages
                    }
                    result = ProjectResult(
                        server_name=server_name,
                        project_path=path_to_text(project_dir),
                        tools_by_language={language: [] for language in languages},
                        failures=failures,
                        summary=build_project_summary(
                            server_name=server_name,
                            project_dir=project_dir,
                            language_request=args.language,
                            language_summaries=language_summaries,
                            elapsed_ms=0,
                        ),
                    )

                write_failures = write_project_outputs(result, project_dir, args)
                result.failures.extend(write_failures)

                if failure_handle is not None and result.failures:
                    write_jsonl(failure_handle, result.failures)
                    failure_handle.flush()

                scanned_summaries.append(result.summary)

                if args.progress_every and (
                    processed % args.progress_every == 0 or processed == len(projects)
                ):
                    print_progress(
                        processed,
                        len(projects),
                        [*resumed_summaries, *scanned_summaries],
                        languages,
                    )

    global_summary = build_global_summary(
        all_projects=all_projects,
        scanned_summaries=scanned_summaries,
        resumed_summaries=resumed_summaries,
        missing_resume_summary_count=missing_resume_summary_count,
        args=args,
        elapsed_ms=int((time.perf_counter() - started_at) * 1000),
    )
    write_json_file(Path(args.global_summary), global_summary)

    language_counts = ", ".join(
        f"{language}_tools={global_summary['languages'][language]['unique_tool_count']}"
        for language in languages
    )
    print(
        (
            f"[redacted non-English text]: scanned_projects={processed}, resumed_projects={len(resumed_summaries)}, "
            f"{language_counts}, global_summary={args.global_summary}"
        ),
        file=sys.stderr,
        flush=True,
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
