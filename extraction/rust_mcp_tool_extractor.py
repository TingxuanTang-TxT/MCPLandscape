# -*- coding: utf-8 -*-
"""
Rust MCP Tool [redacted non-English text]

[redacted non-English text]:
  [redacted non-English text] Rust MCP Server [redacted non-English text]，[redacted non-English text] rust_mcp_tool_parser.py [redacted non-English text] Tree-sitter Rust AST [redacted non-English text] MCP Tool，[redacted non-English text] Tool Entry Function，[redacted non-English text]:server_name、tool_name、description、signature、return。

[redacted non-English text]:
  1. [redacted non-English text]，[redacted non-English text]:
     - [redacted non-English text]
     - [redacted non-English text]
     - [redacted non-English text]
     - [redacted non-English text] rust_mcp_tools.jsonl [redacted non-English text]
     - [redacted non-English text] mcp_tool_extraction_summary.json [redacted non-English text]
     - [redacted non-English text] rust_mcp_tool_global_summary.json [redacted non-English text]
     - [redacted non-English text] Tool JSONL [redacted non-English text]
     - [redacted non-English text] JSONL [redacted non-English text]
     - [redacted non-English text] summary [redacted non-English text] python/typescript/javascript/go [redacted non-English text]
  2. rust_mcp_tool_parser.py [redacted non-English text] AST [redacted non-English text]，[redacted non-English text]:
     - [redacted non-English text] rust_mcp_tool_parser_native [redacted non-English text] syn AST [redacted non-English text] .rs [redacted non-English text]
     - [redacted non-English text] #[tool] / impl Tool / ToolDefinition / json! / registry.register [redacted non-English text]
     - [redacted non-English text]

[redacted non-English text]:
  1. Python 3.10+。
  2. [redacted non-English text] Rust stable toolchain，[redacted non-English text] cargo、rustc [redacted non-English text]。
  3. [redacted non-English text] rust_mcp_tool_parser.py、rust_mcp_tool_parser_native [redacted non-English text]，
     [redacted non-English text] --parser [redacted non-English text] parser [redacted non-English text]。
  4. [redacted non-English text]:
     - [redacted non-English text] --project-dir，[redacted non-English text] MCP Server [redacted non-English text]。
     - [redacted non-English text] --root-dir，[redacted non-English text] MCP Server [redacted non-English text]。

[redacted non-English text]:
  [redacted non-English text] Rust MCP Server [redacted non-English text]:
    python G:\\rust_mcp_tool_extractor.py --project-dir G:\\servers\\demo

  [redacted non-English text] MCP Server [redacted non-English text]:
    python G:\\rust_mcp_tool_extractor.py --root-dir G:\\servers --workers 32 --resume

  [redacted non-English text]:
    python G:\\rust_mcp_tool_extractor.py --root-dir I:\\mcp_repos-3 --failures I:\\mcp_results\\rust\\rust_failures.jsonl --global-summary I:\\mcp_results\\rust\\rust_summary.json --workers 32 --resume
    python G:\\rust_mcp_tool_extractor.py --root-dir I:\\mcp_repos-3 --failures I:\\rust_failures.jsonl --global-summary I:\\rust_summary.json --workers 32

     
  [redacted non-English text]，[redacted non-English text]:
    python G:\\rust_mcp_tool_extractor.py --root-dir G:\\servers --include-location

  [redacted non-English text] Tool JSONL:
    python G:\\rust_mcp_tool_extractor.py --root-dir G:\\servers --output G:\\all_rust_mcp_tools.jsonl

[redacted non-English text]:
  --project-dir PATH
      [redacted non-English text] MCP Server [redacted non-English text]。[redacted non-English text] --root-dir [redacted non-English text]。
  --root-dir PATH
      [redacted non-English text]。[redacted non-English text] MCP Server [redacted non-English text]。
      [redacted non-English text] --project-dir [redacted non-English text]。
  --parser PATH
      Rust AST parser [redacted non-English text]。[redacted non-English text] rust_mcp_tool_parser.py。
  --output PATH
      [redacted non-English text]。[redacted non-English text] Tool JSONL。[redacted non-English text]。[redacted non-English text] - [redacted non-English text] stdout。
  --project-tools-name NAME
      [redacted non-English text] MCP Server [redacted non-English text] Tool JSONL [redacted non-English text]。[redacted non-English text] rust_mcp_tools.jsonl。
  --write-project-tools / --no-project-tools
      [redacted non-English text] MCP Server [redacted non-English text] Tool JSONL。[redacted non-English text]。
  --include-location
      [redacted non-English text] JSONL [redacted non-English text] server_name、tool_name、description、signature、return。
      [redacted non-English text] language、file_path、line、end_line、pattern、confidence。
  --include-temp-projects
      [redacted non-English text] .tmp- [redacted non-English text]；[redacted non-English text]。
  --scan-non-rust-projects
      [redacted non-English text] Rust [redacted non-English text]，[redacted non-English text] Cargo.toml、Cargo.lock [redacted non-English text] .rs [redacted non-English text]。
      [redacted non-English text]。
  --rust-prefilter-depth N
      Rust [redacted non-English text]。[redacted non-English text] 3；[redacted non-English text] -1 [redacted non-English text] Rust [redacted non-English text]。
  --workers N
      [redacted non-English text]。[redacted non-English text] min(32, max(4, CPU[redacted non-English text] * 2))。
  --resume
      [redacted non-English text]。[redacted non-English text] Rust Tool JSONL，[redacted non-English text] summary [redacted non-English text]
      languages.rust，[redacted non-English text]。
  --global-summary PATH
      [redacted non-English text] JSON [redacted non-English text]。[redacted non-English text] rust_mcp_tool_global_summary.json。
  --project-summary-name NAME
      [redacted non-English text] MCP Server [redacted non-English text] summary JSON [redacted non-English text]。
      [redacted non-English text] mcp_tool_extraction_summary.json。
  --write-project-summary / --no-project-summary
      [redacted non-English text] MCP Server [redacted non-English text] summary JSON。[redacted non-English text]。
  --failures PATH
      [redacted non-English text]。[redacted non-English text]、[redacted non-English text] JSONL。
  --progress-every N
      [redacted non-English text] N [redacted non-English text] stderr [redacted non-English text]。[redacted non-English text] 100；[redacted non-English text] 0 [redacted non-English text]。
  --max-file-size-mb N
      [redacted non-English text] N MB [redacted non-English text] .rs [redacted non-English text]。[redacted non-English text] 2。
  --max-rust-files-per-project N
      [redacted non-English text] N [redacted non-English text] .rs [redacted non-English text]。[redacted non-English text] 300；[redacted non-English text] 0 [redacted non-English text]。
      [redacted non-English text] summary [redacted non-English text] file_limit_reached/skipped_file_limit_files。
  --project-timeout-sec N
      [redacted non-English text]。[redacted non-English text] 60 [redacted non-English text]。[redacted non-English text] failures [redacted non-English text]。
      [redacted non-English text] 0 [redacted non-English text]，[redacted non-English text]。
  --include-tests
      [redacted non-English text] *_test.rs、tests.rs [redacted non-English text] tests [redacted non-English text]；[redacted non-English text]。
"""

from __future__ import annotations

import argparse
import importlib.util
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
from types import ModuleType
from typing import Any, Dict, List, Optional, Sequence, Tuple


LANGUAGE = "rust"
PARSER_BACKEND = "syn_native"
PROJECT_TOOLS_DEFAULT = "rust_mcp_tools.jsonl"
PROJECT_SUMMARY_DEFAULT = "mcp_tool_extraction_summary.json"
GLOBAL_SUMMARY_DEFAULT = "rust_mcp_tool_global_summary.json"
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
    "rust_tool_attribute",
    "rust_tool_attribute_doc",
    "rust_rmcp_tool_router",
    "rust_rmcp_tool_handler",
    "rust_tool_trait_impl",
    "rust_tool_definition_struct",
    "rust_server_handler_list_tools",
    "rust_tool_constructor_call",
    "rust_tool_registry_registration",
    "rust_tool_definition_factory_call",
    "rust_json_tools_list",
)
SKIP_ROOT_DIRS = {
    "$recycle.bin",
    ".git",
    ".hg",
    ".svn",
    "system volume information",
}
PREFILTER_SKIP_DIRS = {
    "$recycle.bin",
    ".git",
    ".hg",
    ".svn",
    ".tox",
    ".venv",
    "bin",
    "build",
    "coverage",
    "dist",
    "env",
    "node_modules",
    "out",
    "site-packages",
    ".cargo",
    "3rd-github",
    "3rd_party",
    "deps",
    "external",
    "submodules",
    "system volume information",
    "target",
    "tmp",
    "vendor",
    "vendors",
    "venv",
}


@dataclass
class ProjectResult:
    server_name: str
    project_path: str
    tools: List[Dict[str, Any]]
    failures: List[Dict[str, Any]]
    summary: Dict[str, Any]


def default_workers() -> int:
    return min(32, max(4, (os.cpu_count() or 4) * 2))


def current_timestamp() -> str:
    return datetime.now().astimezone().isoformat(timespec="seconds")


def path_to_text(path: Path) -> str:
    return str(path.resolve()).replace("\\", "/")


def is_simple_filename(name: str) -> bool:
    path = Path(name)
    return (
        bool(name)
        and not path.is_absolute()
        and path.name == name
        and "/" not in name
        and "\\" not in name
    )


def is_temp_project_dir(dirname: str) -> bool:
    name = dirname.lower()
    return name.startswith(".tmp-") or name.startswith("tmp-") or ".tmp-" in name


def should_skip_root_dir(dirname: str, include_temp_projects: bool) -> bool:
    name = dirname.lower()
    if name in SKIP_ROOT_DIRS:
        return True
    return not include_temp_projects and is_temp_project_dir(dirname)


def should_skip_prefilter_dir(dirname: str) -> bool:
    return dirname.lower() in PREFILTER_SKIP_DIRS


def looks_like_rust_project(project_dir: Path, max_depth: int) -> bool:
    if max_depth < 0:
        return True
    root = project_dir.resolve()
    stack: List[Tuple[Path, int]] = [(root, 0)]
    while stack:
        current, depth = stack.pop()
        try:
            entries = list(current.iterdir())
        except OSError:
            continue
        for entry in entries:
            try:
                if entry.is_file():
                    name = entry.name.lower()
                    if name == "cargo.toml" or name == "cargo.lock" or name.endswith(".rs"):
                        return True
                elif entry.is_dir() and depth < max_depth and not should_skip_prefilter_dir(entry.name):
                    stack.append((entry, depth + 1))
            except OSError:
                continue
    return False


def project_summary_path(project_dir: Path, summary_name: str) -> Path:
    return project_dir / summary_name


def project_tools_path(project_dir: Path, tools_name: str) -> Path:
    return project_dir / tools_name


def public_tool_record(tool: Dict[str, Any], include_location: bool) -> Dict[str, Any]:
    fields = (*CORE_OUTPUT_FIELDS, *LOCATION_OUTPUT_FIELDS) if include_location else CORE_OUTPUT_FIELDS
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
) -> Dict[str, Any]:
    return {
        "server_name": server_name,
        "language": LANGUAGE,
        "file_path": file_path,
        "stage": stage,
        "error_type": type(error).__name__ if isinstance(error, BaseException) else "Error",
        "error": str(error),
    }


def discover_projects(args: argparse.Namespace) -> List[Tuple[str, Path]]:
    stats = {
        "root_child_count": 0,
        "candidate_server_count": 0,
        "skipped_root_dir_count": 0,
        "skipped_temp_project_count": 0,
        "skipped_non_rust_project_count": 0,
        "rust_prefilter_enabled": not bool(args.scan_non_rust_projects),
        "rust_prefilter_max_depth": args.rust_prefilter_depth,
        "include_temp_projects": bool(args.include_temp_projects),
    }
    setattr(args, "_discovery_stats", stats)

    if args.project_dir:
        project_dir = Path(args.project_dir).resolve()
        stats["root_child_count"] = 1
        stats["candidate_server_count"] = 1
        return [(project_dir.name, project_dir)]

    root_dir = Path(args.root_dir).resolve()
    projects: List[Tuple[str, Path]] = []
    for child in sorted(root_dir.iterdir(), key=lambda item: item.name.lower()):
        if not child.is_dir():
            continue
        stats["root_child_count"] += 1
        if should_skip_root_dir(child.name, args.include_temp_projects):
            stats["skipped_root_dir_count"] += 1
            if is_temp_project_dir(child.name):
                stats["skipped_temp_project_count"] += 1
            continue
        if not args.scan_non_rust_projects and not looks_like_rust_project(child, args.rust_prefilter_depth):
            stats["skipped_non_rust_project_count"] += 1
            continue
        projects.append((child.name, child))
    stats["candidate_server_count"] = len(projects)
    return projects


def load_parser_module(parser_path: Path) -> ModuleType:
    spec = importlib.util.spec_from_file_location("rust_mcp_tool_parser_runtime", parser_path)
    if spec is None or spec.loader is None:
        raise RuntimeError(f"[redacted non-English text] Rust parser: {parser_path}")
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


def check_parser_module(module: ModuleType) -> None:
    if not hasattr(module, "analyze_project"):
        raise SystemExit("Rust parser [redacted non-English text] analyze_project(project_dir, max_file_size_mb, include_tests) [redacted non-English text]")
    if hasattr(module, "check_dependencies"):
        result = module.check_dependencies()
        if not isinstance(result, dict) or not result.get("ok"):
            raise SystemExit(f"Rust parser [redacted non-English text]: {result}")


def run_parser_subprocess(args: argparse.Namespace, project_dir: Path) -> Dict[str, Any]:
    command = [
        sys.executable,
        str(Path(args.parser).resolve()),
        "--project-dir",
        str(project_dir),
        "--max-file-size-mb",
        str(args.max_file_size_mb),
        "--max-rust-files-per-project",
        str(args.max_rust_files_per_project),
    ]
    if args.include_tests:
        command.append("--include-tests")

    timeout = args.project_timeout_sec if args.project_timeout_sec > 0 else None
    try:
        completed = subprocess.run(
            command,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="strict",
            timeout=timeout,
            check=False,
        )
    except subprocess.TimeoutExpired as exc:
        raise TimeoutError(f"project parser timed out after {args.project_timeout_sec} seconds") from exc

    if completed.returncode != 0:
        stderr = (completed.stderr or "").strip()
        stdout = (completed.stdout or "").strip()
        detail = stderr or stdout or f"parser exited with code {completed.returncode}"
        raise RuntimeError(detail[:4000])

    try:
        result = json.loads(completed.stdout)
    except json.JSONDecodeError as exc:
        sample = (completed.stdout or "")[:1000]
        raise RuntimeError(f"parser returned invalid JSON: {exc}; stdout prefix={sample!r}") from exc
    if not isinstance(result, dict):
        raise RuntimeError("Rust parser returned non-dict result")
    return result


def run_parser(module: ModuleType, args: argparse.Namespace, project_dir: Path) -> Dict[str, Any]:
    if args.project_timeout_sec > 0:
        return run_parser_subprocess(args, project_dir)

    result = module.analyze_project(
        str(project_dir),
        max_file_size_mb=args.max_file_size_mb,
        include_tests=args.include_tests,
        max_rust_files_per_project=args.max_rust_files_per_project,
    )
    if not isinstance(result, dict):
        raise RuntimeError("Rust parser returned non-dict result")
    return result


def language_summary_from_tools(
    project_dir: Path,
    project_tools_name: str,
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
        "tool_jsonl": project_tools_name,
        "tool_jsonl_path": path_to_text(project_tools_path(project_dir, project_tools_name)),
        "parser_backend": str(parser_stats.get("parser_backend") or ""),
        "parsed_files": int(parser_stats.get("parsed_files") or 0),
        "rust_files_seen": int(parser_stats.get("rust_files_seen") or 0),
        "skipped_large_files": int(parser_stats.get("skipped_large_files") or 0),
        "skipped_file_limit_files": int(parser_stats.get("skipped_file_limit_files") or 0),
        "decode_fallback_files": int(parser_stats.get("decode_fallback_files") or 0),
        "decode_failure_count": int(parser_stats.get("decode_failure_count") or 0),
        "syntax_error_file_count": int(parser_stats.get("syntax_error_file_count") or 0),
        "parse_failure_count": int(parser_stats.get("parse_failure_count") or 0),
        "file_limit_reached": bool(parser_stats.get("file_limit_reached") or False),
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
    language_summary: Dict[str, Any],
    elapsed_ms: int,
) -> Dict[str, Any]:
    return {
        "schema_version": 1,
        "extractor": "rust_mcp_tool_extractor",
        "generated_at": current_timestamp(),
        "server_name": server_name,
        "project_path": path_to_text(project_dir),
        "language_request": LANGUAGE,
        "totals": {
            "raw_tool_count": int(language_summary.get("raw_tool_count") or 0),
            "unique_tool_count": int(language_summary.get("unique_tool_count") or 0),
            "duplicate_tool_count": int(language_summary.get("duplicate_tool_count") or 0),
            "failure_count": int(language_summary.get("failure_count") or 0),
            "parsed_files": int(language_summary.get("parsed_files") or 0),
            "elapsed_ms": elapsed_ms,
        },
        "languages": {LANGUAGE: language_summary},
    }


def analyze_project(
    server_name: str,
    project_dir: Path,
    parser_module: ModuleType,
    args: argparse.Namespace,
) -> ProjectResult:
    started_at = time.perf_counter()
    parser_result = run_parser(parser_module, args, project_dir)
    elapsed_ms = int((time.perf_counter() - started_at) * 1000)
    tools_by_language = parser_result.get("tools") or {}
    tools = list(tools_by_language.get(LANGUAGE) or [])
    failures = list(parser_result.get("failures") or [])
    parser_stats = (parser_result.get("stats") or {}).get(LANGUAGE) or {}
    raw_tool_counts = parser_result.get("raw_tool_counts") or {}
    pattern_counts_raw = (parser_result.get("pattern_counts_raw") or {}).get(LANGUAGE) or {}

    language_summary = language_summary_from_tools(
        project_dir=project_dir,
        project_tools_name=args.project_tools_name,
        parser_stats=parser_stats,
        raw_tool_count=int(raw_tool_counts.get(LANGUAGE) or len(tools)),
        pattern_counts_raw=pattern_counts_raw,
        tools=tools,
        failures=failures,
        elapsed_ms=elapsed_ms,
    )
    summary = build_project_summary(
        server_name=server_name,
        project_dir=project_dir,
        language_summary=language_summary,
        elapsed_ms=elapsed_ms,
    )
    return ProjectResult(
        server_name=server_name,
        project_path=path_to_text(project_dir),
        tools=tools,
        failures=failures,
        summary=summary,
    )


def summary_language_item(summary: Dict[str, Any], language: str = LANGUAGE) -> Dict[str, Any]:
    return ((summary.get("languages") or {}).get(language) or {})


def recompute_totals_from_languages(summary: Dict[str, Any]) -> None:
    languages = summary.get("languages") or {}
    raw = unique = duplicate = failures = parsed = elapsed = 0
    for item in languages.values():
        raw += int(item.get("raw_tool_count") or 0)
        unique += int(item.get("unique_tool_count") or 0)
        duplicate += int(item.get("duplicate_tool_count") or 0)
        failures += int(item.get("failure_count") or 0)
        parsed += int(item.get("parsed_files") or 0)
        elapsed += int(item.get("elapsed_ms") or 0)
    summary["totals"] = {
        "raw_tool_count": raw,
        "unique_tool_count": unique,
        "duplicate_tool_count": duplicate,
        "failure_count": failures,
        "parsed_files": parsed,
        "elapsed_ms": elapsed,
    }


def merge_project_summary(existing: Optional[Dict[str, Any]], rust_summary: Dict[str, Any]) -> Dict[str, Any]:
    if not existing:
        return rust_summary
    merged = dict(existing)
    merged["schema_version"] = max(int(merged.get("schema_version") or 1), 1)
    merged["generated_at"] = current_timestamp()
    merged["server_name"] = rust_summary.get("server_name")
    merged["project_path"] = rust_summary.get("project_path")
    merged["last_extractor"] = "rust_mcp_tool_extractor"
    languages = dict(merged.get("languages") or {})
    languages[LANGUAGE] = summary_language_item(rust_summary)
    merged["languages"] = languages
    language_request = merged.get("language_request")
    if language_request and language_request != LANGUAGE:
        merged["language_request"] = "multi"
    else:
        merged["language_request"] = LANGUAGE
    recompute_totals_from_languages(merged)
    return merged


def write_project_outputs(
    result: ProjectResult,
    project_dir: Path,
    args: argparse.Namespace,
) -> List[Dict[str, Any]]:
    failures: List[Dict[str, Any]] = []
    if args.write_project_tools:
        try:
            write_jsonl_file(
                project_tools_path(project_dir, args.project_tools_name),
                public_tool_records(result.tools, args.include_location),
            )
        except OSError as exc:
            failures.append(make_failure(result.server_name, args.project_tools_name, "write_project_tools", exc))

    if failures:
        item = summary_language_item(result.summary)
        item["failure_count"] = int(item.get("failure_count") or 0) + len(failures)
        result.summary["languages"][LANGUAGE] = item
        result.summary["totals"]["failure_count"] = int(result.summary["totals"].get("failure_count") or 0) + len(failures)

    if args.write_project_summary:
        try:
            existing = load_json_dict(project_summary_path(project_dir, args.project_summary_name))
            merged_summary = merge_project_summary(existing, result.summary)
            write_json_file(project_summary_path(project_dir, args.project_summary_name), merged_summary)
            result.summary = merged_summary
        except OSError as exc:
            failures.append(make_failure(result.server_name, args.project_summary_name, "write_project_summary", exc))
    return failures


def project_has_complete_outputs(
    project_dir: Path,
    args: argparse.Namespace,
) -> Tuple[bool, Optional[Dict[str, Any]]]:
    summary = load_json_dict(project_summary_path(project_dir, args.project_summary_name))
    if args.write_project_summary and summary is None:
        return False, None
    if args.write_project_tools and not project_tools_path(project_dir, args.project_tools_name).exists():
        return False, summary
    if summary is not None and LANGUAGE not in (summary.get("languages") or {}):
        return False, summary
    if summary is not None:
        language_summary = summary_language_item(summary)
        if language_summary.get("parser_backend") != PARSER_BACKEND:
            return False, summary
    return True, summary


def compact_server_summary(summary: Dict[str, Any]) -> Dict[str, Any]:
    item = summary_language_item(summary)
    return {
        "server_name": summary.get("server_name"),
        "project_path": summary.get("project_path"),
        "languages": {
            LANGUAGE: {
                "raw_tool_count": int(item.get("raw_tool_count") or 0),
                "unique_tool_count": int(item.get("unique_tool_count") or 0),
                "duplicate_tool_count": int(item.get("duplicate_tool_count") or 0),
                "failure_count": int(item.get("failure_count") or 0),
                "parser_backend": item.get("parser_backend"),
                "parsed_files": int(item.get("parsed_files") or 0),
                "rust_files_seen": int(item.get("rust_files_seen") or 0),
                "decode_failure_count": int(item.get("decode_failure_count") or 0),
                "syntax_error_file_count": int(item.get("syntax_error_file_count") or 0),
                "skipped_file_limit_files": int(item.get("skipped_file_limit_files") or 0),
                "file_limit_reached": bool(item.get("file_limit_reached") or False),
            }
        },
    }


def sum_language_field(summaries: Sequence[Dict[str, Any]], field: str) -> int:
    total = 0
    for summary in summaries:
        item = summary_language_item(summary)
        try:
            total += int(item.get(field) or 0)
        except (TypeError, ValueError):
            continue
    return total


def sum_language_nested(summaries: Sequence[Dict[str, Any]], section: str, field: str) -> int:
    total = 0
    for summary in summaries:
        item = summary_language_item(summary)
        nested = item.get(section) or {}
        try:
            total += int(nested.get(field) or 0)
        except (TypeError, ValueError):
            continue
    return total


def merge_pattern_counts(summaries: Sequence[Dict[str, Any]]) -> Dict[str, int]:
    counter: Counter[str] = Counter()
    for summary in summaries:
        item = summary_language_item(summary)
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
    all_summaries = [*resumed_summaries, *scanned_summaries]
    language_totals = {
        "processed_server_count": sum(1 for summary in all_summaries if LANGUAGE in (summary.get("languages") or {})),
        "server_project_with_tool_count": sum(
            1 for summary in all_summaries if int(summary_language_item(summary).get("unique_tool_count") or 0) > 0
        ),
        "parsed_files": sum_language_field(all_summaries, "parsed_files"),
        "rust_files_seen": sum_language_field(all_summaries, "rust_files_seen"),
        "skipped_large_files": sum_language_field(all_summaries, "skipped_large_files"),
        "skipped_file_limit_files": sum_language_field(all_summaries, "skipped_file_limit_files"),
        "decode_fallback_files": sum_language_field(all_summaries, "decode_fallback_files"),
        "decode_failure_count": sum_language_field(all_summaries, "decode_failure_count"),
        "syntax_error_file_count": sum_language_field(all_summaries, "syntax_error_file_count"),
        "file_limit_reached_server_count": sum(
            1 for summary in all_summaries if summary_language_item(summary).get("file_limit_reached")
        ),
        "parse_failure_count": sum_language_field(all_summaries, "parse_failure_count"),
        "failure_count": sum_language_field(all_summaries, "failure_count"),
        "raw_tool_count": sum_language_field(all_summaries, "raw_tool_count"),
        "unique_tool_count": sum_language_field(all_summaries, "unique_tool_count"),
        "duplicate_tool_count": sum_language_field(all_summaries, "duplicate_tool_count"),
        "pattern_counts_raw": merge_pattern_counts(all_summaries),
        "description": {
            "with_description_count": sum_language_nested(all_summaries, "description", "with_description_count"),
            "without_description_count": sum_language_nested(all_summaries, "description", "without_description_count"),
        },
        "return": {
            "with_return_count": sum_language_nested(all_summaries, "return", "with_return_count"),
            "without_return_count": sum_language_nested(all_summaries, "return", "without_return_count"),
        },
    }

    input_mode = "project_dir" if args.project_dir else "root_dir"
    discovery_stats = dict(getattr(args, "_discovery_stats", {}) or {})
    return {
        "schema_version": 1,
        "extractor": "rust_mcp_tool_extractor",
        "generated_at": current_timestamp(),
        "language": LANGUAGE,
        "input": {
            "mode": input_mode,
            "path": path_to_text(Path(args.project_dir or args.root_dir)),
        },
        "config": {
            "parser": path_to_text(Path(args.parser)),
            "parser_backend": PARSER_BACKEND,
            "workers": args.workers,
            "resume": bool(args.resume),
            "include_location": bool(args.include_location),
            "max_file_size_mb": args.max_file_size_mb,
            "include_tests": bool(args.include_tests),
            "include_temp_projects": bool(args.include_temp_projects),
            "scan_non_rust_projects": bool(args.scan_non_rust_projects),
            "rust_prefilter_depth": args.rust_prefilter_depth,
            "max_rust_files_per_project": args.max_rust_files_per_project,
            "project_timeout_sec": args.project_timeout_sec,
        },
        "discovery": discovery_stats,
        "output": {
            "tools_jsonl": args.project_tools_name,
            "project_summary_name": args.project_summary_name,
            "global_summary": args.global_summary,
            "global_tools_jsonl": args.output,
            "failures_jsonl": args.failures,
        },
        "totals": {
            "server_count": len(all_projects),
            "root_child_count": int(discovery_stats.get("root_child_count") or len(all_projects)),
            "candidate_server_count": int(discovery_stats.get("candidate_server_count") or len(all_projects)),
            "skipped_temp_project_count": int(discovery_stats.get("skipped_temp_project_count") or 0),
            "skipped_non_rust_project_count": int(discovery_stats.get("skipped_non_rust_project_count") or 0),
            "processed_server_count": len(all_summaries),
            "scanned_server_count": len(scanned_summaries),
            "resumed_server_count": len(resumed_summaries),
            "missing_resume_summary_count": missing_resume_summary_count,
            "elapsed_ms": elapsed_ms,
        },
        "languages": {LANGUAGE: language_totals},
        "servers": sorted(
            (compact_server_summary(summary) for summary in all_summaries),
            key=lambda item: str(item.get("server_name") or "").lower(),
        ),
    }


def open_output(path_text: Optional[str]):
    if not path_text:
        return nullcontext(None)
    if path_text == "-":
        return nullcontext(sys.stdout)
    output_path = Path(path_text)
    if output_path.parent and str(output_path.parent) != ".":
        output_path.parent.mkdir(parents=True, exist_ok=True)
    return output_path.open("w", encoding="utf-8", newline="\n")


def open_failure_handle(path_text: Optional[str], append: bool):
    if not path_text:
        return nullcontext(None)
    output_path = Path(path_text)
    if output_path.parent and str(output_path.parent) != ".":
        output_path.parent.mkdir(parents=True, exist_ok=True)
    mode = "a" if append else "w"
    return output_path.open(mode, encoding="utf-8", newline="\n")


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="[redacted non-English text] Rust MCP Tool [redacted non-English text]。")
    source_group = parser.add_mutually_exclusive_group(required=True)
    source_group.add_argument("--project-dir", help="[redacted non-English text] MCP Server [redacted non-English text]。")
    source_group.add_argument("--root-dir", help="[redacted non-English text] MCP Server [redacted non-English text]。")

    parser.add_argument(
        "--parser",
        default=str(Path(__file__).resolve().with_name("rust_mcp_tool_parser.py")),
        help="Rust AST parser [redacted non-English text]。[redacted non-English text] rust_mcp_tool_parser.py。",
    )
    parser.add_argument("--output", help="[redacted non-English text]。[redacted non-English text] Tool JSONL；[redacted non-English text] - [redacted non-English text] stdout。")
    parser.add_argument(
        "--project-tools-name",
        default=PROJECT_TOOLS_DEFAULT,
        help=f"[redacted non-English text] Tool JSONL [redacted non-English text]。[redacted non-English text] {PROJECT_TOOLS_DEFAULT}。",
    )
    tools_group = parser.add_mutually_exclusive_group()
    tools_group.add_argument(
        "--write-project-tools",
        dest="write_project_tools",
        action="store_true",
        default=True,
        help="[redacted non-English text] Tool JSONL。[redacted non-English text]。",
    )
    tools_group.add_argument(
        "--no-project-tools",
        dest="write_project_tools",
        action="store_false",
        help="[redacted non-English text] Tool JSONL。",
    )
    parser.add_argument("--include-location", action="store_true", help="[redacted non-English text] language、file_path、line、end_line、pattern、confidence。")
    parser.add_argument(
        "--include-temp-projects",
        action="store_true",
        help="[redacted non-English text] .tmp- [redacted non-English text]；[redacted non-English text]。",
    )
    parser.add_argument(
        "--scan-non-rust-projects",
        action="store_true",
        help="[redacted non-English text] Rust [redacted non-English text]；[redacted non-English text]，[redacted non-English text]。",
    )
    parser.add_argument(
        "--rust-prefilter-depth",
        type=int,
        default=3,
        help="Rust [redacted non-English text]。[redacted non-English text] 3；[redacted non-English text] -1 [redacted non-English text]。",
    )
    parser.add_argument("--workers", type=int, default=default_workers(), help=f"[redacted non-English text]。[redacted non-English text] {default_workers()}。")
    parser.add_argument("--resume", action="store_true", help="[redacted non-English text]，[redacted non-English text] Rust [redacted non-English text] summary [redacted non-English text]。")
    parser.add_argument("--global-summary", default=GLOBAL_SUMMARY_DEFAULT, help=f"[redacted non-English text] JSON [redacted non-English text]。[redacted non-English text] {GLOBAL_SUMMARY_DEFAULT}。")
    parser.add_argument("--project-summary-name", default=PROJECT_SUMMARY_DEFAULT, help=f"[redacted non-English text] summary [redacted non-English text]。[redacted non-English text] {PROJECT_SUMMARY_DEFAULT}。")
    summary_group = parser.add_mutually_exclusive_group()
    summary_group.add_argument(
        "--write-project-summary",
        dest="write_project_summary",
        action="store_true",
        default=True,
        help="[redacted non-English text] summary JSON。[redacted non-English text]。",
    )
    summary_group.add_argument(
        "--no-project-summary",
        dest="write_project_summary",
        action="store_false",
        help="[redacted non-English text] summary JSON。",
    )
    parser.add_argument("--failures", help="[redacted non-English text]。[redacted non-English text] JSONL [redacted non-English text]。")
    parser.add_argument("--progress-every", type=int, default=100, help="[redacted non-English text] N [redacted non-English text]。[redacted non-English text] 100；[redacted non-English text] 0 [redacted non-English text]。")
    parser.add_argument("--max-file-size-mb", type=float, default=2.0, help="[redacted non-English text] N MB [redacted non-English text] .rs [redacted non-English text]。[redacted non-English text] 2。")
    parser.add_argument("--max-rust-files-per-project", type=int, default=300, help="[redacted non-English text] N [redacted non-English text] .rs [redacted non-English text]。[redacted non-English text] 300；[redacted non-English text] 0 [redacted non-English text]。")
    parser.add_argument("--project-timeout-sec", type=float, default=60.0, help="[redacted non-English text]。[redacted non-English text] 60 [redacted non-English text]；[redacted non-English text] 0 [redacted non-English text]。")
    parser.add_argument("--include-tests", action="store_true", help="[redacted non-English text] *_test.rs、tests.rs [redacted non-English text] tests [redacted non-English text]；[redacted non-English text]。")
    return parser.parse_args()


def validate_args(args: argparse.Namespace) -> None:
    if args.workers < 1:
        raise SystemExit("--workers [redacted non-English text] 1")
    if args.progress_every < 0:
        raise SystemExit("--progress-every [redacted non-English text] 0")
    if args.max_file_size_mb <= 0:
        raise SystemExit("--max-file-size-mb [redacted non-English text] 0")
    if args.max_rust_files_per_project < 0:
        raise SystemExit("--max-rust-files-per-project [redacted non-English text] 0")
    if args.project_timeout_sec < 0:
        raise SystemExit("--project-timeout-sec [redacted non-English text] 0")
    if args.rust_prefilter_depth < -1:
        raise SystemExit("--rust-prefilter-depth [redacted non-English text] -1")
    if not is_simple_filename(args.project_tools_name):
        raise SystemExit("--project-tools-name [redacted non-English text]，[redacted non-English text]")
    if not is_simple_filename(args.project_summary_name):
        raise SystemExit("--project-summary-name [redacted non-English text]，[redacted non-English text]")

    input_path = Path(args.project_dir or args.root_dir)
    if not input_path.exists():
        raise SystemExit(f"[redacted non-English text]: {input_path}")
    if not input_path.is_dir():
        raise SystemExit(f"[redacted non-English text]: {input_path}")

    parser_path = Path(args.parser)
    if not parser_path.exists():
        raise SystemExit(f"Rust parser [redacted non-English text]: {parser_path}")
    if not parser_path.is_file():
        raise SystemExit(f"Rust parser [redacted non-English text]: {parser_path}")

    global_summary_path = Path(args.global_summary).resolve()
    if args.failures and Path(args.failures).resolve() == global_summary_path:
        raise SystemExit("--failures [redacted non-English text] --global-summary [redacted non-English text]")
    if args.resume and args.output == "-":
        raise SystemExit("--resume [redacted non-English text] --output -")


def print_progress(
    processed: int,
    total: int,
    summaries: Sequence[Dict[str, Any]],
) -> None:
    total_tools = sum_language_field(summaries, "unique_tool_count")
    print(f"[progress] projects={processed}/{total}, rust_tools={total_tools}", file=sys.stderr, flush=True)


def configure_text_streams() -> None:
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8", errors="strict")


def main() -> int:
    configure_text_streams()
    started_at = time.perf_counter()
    args = parse_args()
    validate_args(args)
    parser_module = load_parser_module(Path(args.parser).resolve())
    check_parser_module(parser_module)

    all_projects = discover_projects(args)
    discovery_stats = getattr(args, "_discovery_stats", {}) or {}
    if not args.project_dir:
        print(
            "[redacted non-English text]: "
            f"root_children={discovery_stats.get('root_child_count', len(all_projects))}, "
            f"candidates={len(all_projects)}, "
            f"skipped_temp={discovery_stats.get('skipped_temp_project_count', 0)}, "
            f"skipped_non_rust={discovery_stats.get('skipped_non_rust_project_count', 0)}",
            file=sys.stderr,
            flush=True,
        )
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
            complete, summary = project_has_complete_outputs(project_dir, args)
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
        f"[redacted non-English text]: pending_projects={len(projects)}, workers={worker_count}, resumed_projects={len(resumed_summaries)}",
        file=sys.stderr,
        flush=True,
    )

    scanned_summaries: List[Dict[str, Any]] = []
    processed = 0
    failure_append = bool(args.resume and args.failures and Path(args.failures).exists())
    output_rows: List[Dict[str, Any]] = []

    with open_output(args.output) as output_handle, open_failure_handle(args.failures, append=failure_append) as failure_handle:
        with ThreadPoolExecutor(max_workers=worker_count) as executor:
            future_to_project = {
                executor.submit(analyze_project, server_name, project_dir, parser_module, args): (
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
                    failures = [make_failure(server_name, path_to_text(project_dir), "project", exc)]
                    language_summary = language_summary_from_tools(
                        project_dir=project_dir,
                        project_tools_name=args.project_tools_name,
                        parser_stats={},
                        raw_tool_count=0,
                        pattern_counts_raw={},
                        tools=[],
                        failures=failures,
                        elapsed_ms=0,
                    )
                    result = ProjectResult(
                        server_name=server_name,
                        project_path=path_to_text(project_dir),
                        tools=[],
                        failures=failures,
                        summary=build_project_summary(
                            server_name=server_name,
                            project_dir=project_dir,
                            language_summary=language_summary,
                            elapsed_ms=0,
                        ),
                    )

                write_failures = write_project_outputs(result, project_dir, args)
                result.failures.extend(write_failures)

                public_rows = public_tool_records(result.tools, args.include_location)
                if output_handle is not None:
                    if args.output == "-":
                        write_jsonl(output_handle, public_rows)
                        output_handle.flush()
                    else:
                        output_rows.extend(public_rows)

                if failure_handle is not None and result.failures:
                    write_jsonl(failure_handle, result.failures)
                    failure_handle.flush()

                scanned_summaries.append(result.summary)
                if args.progress_every and (processed % args.progress_every == 0 or processed == len(projects)):
                    print_progress(processed, len(projects), [*resumed_summaries, *scanned_summaries])

        if output_handle is not None and args.output != "-":
            write_jsonl(output_handle, output_rows)

    global_summary = build_global_summary(
        all_projects=all_projects,
        scanned_summaries=scanned_summaries,
        resumed_summaries=resumed_summaries,
        missing_resume_summary_count=missing_resume_summary_count,
        args=args,
        elapsed_ms=int((time.perf_counter() - started_at) * 1000),
    )
    write_json_file(Path(args.global_summary), global_summary)

    tool_count = global_summary["languages"][LANGUAGE]["unique_tool_count"]
    print(
        f"[redacted non-English text]: scanned_projects={processed}, resumed_projects={len(resumed_summaries)}, rust_tools={tool_count}, global_summary={args.global_summary}",
        file=sys.stderr,
        flush=True,
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
