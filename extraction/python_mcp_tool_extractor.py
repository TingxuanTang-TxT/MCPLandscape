# -*- coding: utf-8 -*-
"""
Python MCP Tool [redacted non-English text]

[redacted non-English text]:
  [redacted non-English text] Python MCP Server [redacted non-English text]，[redacted non-English text] MCP Tool，[redacted non-English text] Tool [redacted non-English text]Entry Function，[redacted non-English text] LLM [redacted non-English text]: server_name、tool_name、description、signature、return。

[redacted non-English text]:
  P1: @xxx.tool(name=..., description=...)             [redacted non-English text] description decorator
  P2: @xxx.tool() + [redacted non-English text] docstring                     [redacted non-English text] docstring decorator
  P3: Tool(name=..., description=..., callable=foo)    Tool [redacted non-English text]/[redacted non-English text]
  P4: xxx.add_tool(foo, name=..., description=...)     add_tool [redacted non-English text]
  P5: @xxx.list_tools() [redacted non-English text] Tool(...)                 [redacted non-English text] Server list_tools [redacted non-English text]
  P6: @xxx.call_tool() [redacted non-English text] match/if [redacted non-English text]                 [redacted non-English text] Server call_tool Entry Function
  P7: @xxx_tool(name=..., description=...)             [redacted non-English text]

[redacted non-English text]:
   [redacted non-English text]:
     - [redacted non-English text] --project-dir，[redacted non-English text] MCP Server [redacted non-English text]。
     - [redacted non-English text] --root-dir，[redacted non-English text] MCP Server [redacted non-English text]。

[redacted non-English text]:
  [redacted non-English text]:
    python G:\\python_mcp_tool_extractor.py --project-dir G:\\servers\\demo

  [redacted non-English text]:
    python G:\\python_mcp_tool_extractor.py --root-dir G:\\servers --workers 16

  [redacted non-English text]，[redacted non-English text]:
    python G:\\python_mcp_tool_extractor.py --root-dir G:\\servers --include-location

  [redacted non-English text]，[redacted non-English text] JSONL [redacted non-English text] JSON [redacted non-English text] server:
    python G:\\python_mcp_tool_extractor.py --root-dir G:\\servers --resume

  [redacted non-English text] Tool JSONL，[redacted non-English text]:
    python G:\\python_mcp_tool_extractor.py --root-dir G:\\servers --output G:\\all_tools.jsonl

  [redacted non-English text] JSON [redacted non-English text]:
    python G:\\python_mcp_tool_extractor.py --root-dir G:\\servers --global-summary G:\\summary.json

  [redacted non-English text] stdout，[redacted non-English text]；[redacted non-English text] Tool JSONL:
    python G:\\python_mcp_tool_extractor.py --project-dir G:\\servers\\demo --output - --no-project-tools

([redacted non-English text]) python G:\\python_mcp_tool_extractor.py --root-dir H:\\mcp_repos --global-summary H:\\V2-python_mcp_tool_global_summary.json --failures H:\\V2-python_mcp_tool_failures.jsonl --workers 32 --resume
    
    [redacted non-English text]:
  --project-dir PATH
      [redacted non-English text] MCP Server [redacted non-English text]。[redacted non-English text] --root-dir [redacted non-English text]。

  --root-dir PATH
      [redacted non-English text]。[redacted non-English text] server [redacted non-English text]。
      [redacted non-English text] --project-dir [redacted non-English text]。

  --output PATH
      [redacted non-English text]。[redacted non-English text] Tool JSONL。[redacted non-English text]。
      [redacted non-English text] - [redacted non-English text] stdout。[redacted non-English text] Tool，[redacted non-English text] Tool JSONL [redacted non-English text]。
      [redacted non-English text]:
        server_name: [redacted non-English text]。
        tool_name: [redacted non-English text] name [redacted non-English text]，[redacted non-English text] Entry Function [redacted non-English text]。
        description: [redacted non-English text] description [redacted non-English text]，[redacted non-English text] Entry Function docstring。
        signature: [redacted non-English text]，[redacted non-English text]。
        return: Entry Function [redacted non-English text]；[redacted non-English text] null。

  --project-tools-name NAME
      [redacted non-English text] MCP Server [redacted non-English text] Tool JSONL [redacted non-English text]。
      [redacted non-English text] python_mcp_tools.jsonl。

  --write-project-tools / --no-project-tools
      [redacted non-English text] MCP Server [redacted non-English text] Tool JSONL。[redacted non-English text]。

  --include-location
      [redacted non-English text] file_path、line、end_line、pattern，[redacted non-English text] Tool Entry Function。

  --workers N
      [redacted non-English text]。[redacted non-English text] min(32, max(4, CPU[redacted non-English text] * 2))。
      [redacted non-English text] 8、16、32 [redacted non-English text]。

  --resume
      [redacted non-English text]。[redacted non-English text] Tool JSONL [redacted non-English text] JSON，[redacted non-English text]，[redacted non-English text]。
      [redacted non-English text] --output -。

  --global-summary PATH
      [redacted non-English text] JSON [redacted non-English text]。[redacted non-English text] python_mcp_tool_global_summary.json。
      [redacted non-English text]、[redacted non-English text]、[redacted non-English text]/[redacted non-English text] Tool [redacted non-English text]、[redacted non-English text]、
      description/return [redacted non-English text]、[redacted non-English text]。

  --project-summary-name NAME
      [redacted non-English text] MCP Server [redacted non-English text] JSON [redacted non-English text]。
      [redacted non-English text] mcp_tool_extraction_summary.json。

  --write-project-summary / --no-project-summary
      [redacted non-English text] MCP Server [redacted non-English text] JSON。[redacted non-English text]。

  --failures PATH
      [redacted non-English text] JSONL。[redacted non-English text]。

  --progress-every N
      [redacted non-English text] N [redacted non-English text] stderr。[redacted non-English text] 100。

  --max-file-size-mb N
      [redacted non-English text] N MB [redacted non-English text] .py [redacted non-English text]，[redacted non-English text]。[redacted non-English text] 2。
"""

from __future__ import annotations

import argparse
import ast
import json
import os
import sys
import time
from collections import Counter
from concurrent.futures import ThreadPoolExecutor, as_completed
from contextlib import nullcontext
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, Iterable, List, Optional, Sequence, Set, Tuple


DEFAULT_SKIP_DIRS = {
    "$recycle.bin",
    ".git",
    ".hg",
    ".mypy_cache",
    ".pytest_cache",
    ".ruff_cache",
    ".svn",
    ".tox",
    ".venv",
    "__pycache__",
    "build",
    "dist",
    "env",
    "node_modules",
    "site-packages",
    "system volume information",
    "test",
    "tests",
    "venv",
}

CALLABLE_KEYWORDS = ("callable", "handler", "func", "function")
NAME_KEYWORDS = ("name",)
DESCRIPTION_KEYWORDS = ("description",)
PROJECT_TOOLS_DEFAULT = "V2-python_mcp_tools.jsonl"
PROJECT_SUMMARY_DEFAULT = "mcp_tool_extraction_summary.json"
GLOBAL_SUMMARY_DEFAULT = "python_mcp_tool_global_summary.json"
PARSER_BACKEND = "python_ast_mcp_v2"
CORE_OUTPUT_FIELDS = ("server_name", "tool_name", "description", "signature", "return")
LOCATION_OUTPUT_FIELDS = ("file_path", "line", "end_line", "pattern")
PATTERN_NAMES = (
    "decorator_explicit",
    "decorator_implicit",
    "custom_tool_decorator",
    "object_registration",
    "method_registration",
    "list_tools_dispatch",
)


@dataclass(frozen=True)
class FunctionInfo:
    name: str
    qualified_name: str
    node: ast.AST
    rel_path: str
    file_path: Path
    lineno: int
    end_lineno: Optional[int]


@dataclass(frozen=True)
class ParsedFile:
    path: Path
    rel_path: str
    tree: ast.Module


@dataclass
class ProjectIndex:
    by_name: Dict[str, List[FunctionInfo]]
    by_file_name: Dict[Tuple[str, str], List[FunctionInfo]]
    by_node_id: Dict[int, FunctionInfo]
    constants_by_name: Dict[str, List[str]]
    constants_by_file_name: Dict[Tuple[str, str], str]


@dataclass
class ProjectResult:
    server_name: str
    project_path: str
    tools: List[Dict[str, Any]]
    raw_tool_count: int
    failures: List[Dict[str, Any]]
    parsed_files: int
    skipped_files: int
    elapsed_ms: int
    summary: Dict[str, Any]


class FunctionCollector(ast.NodeVisitor):
    def __init__(self, file_path: Path, rel_path: str) -> None:
        self.file_path = file_path
        self.rel_path = rel_path
        self.class_stack: List[str] = []
        self.function_stack: List[str] = []
        self.functions: List[FunctionInfo] = []

    def visit_ClassDef(self, node: ast.ClassDef) -> None:
        self.class_stack.append(node.name)
        self.generic_visit(node)
        self.class_stack.pop()

    def visit_FunctionDef(self, node: ast.FunctionDef) -> None:
        self._visit_function(node)

    def visit_AsyncFunctionDef(self, node: ast.AsyncFunctionDef) -> None:
        self._visit_function(node)

    def _visit_function(self, node: ast.AST) -> None:
        name = getattr(node, "name", "")
        qualified_parts = [*self.class_stack, *self.function_stack, name]
        qualified_name = ".".join(part for part in qualified_parts if part)
        self.functions.append(
            FunctionInfo(
                name=name,
                qualified_name=qualified_name or name,
                node=node,
                rel_path=self.rel_path,
                file_path=self.file_path,
                lineno=getattr(node, "lineno", 0),
                end_lineno=getattr(node, "end_lineno", None),
            )
        )

        self.function_stack.append(name)
        self.generic_visit(node)
        self.function_stack.pop()


def default_workers() -> int:
    return min(32, max(4, (os.cpu_count() or 4) * 2))


def normalize_rel_path(path: Path, root: Path) -> str:
    try:
        rel_path = path.relative_to(root)
    except ValueError:
        rel_path = path
    return str(rel_path).replace("\\", "/")


def path_to_text(path: Path) -> str:
    return str(path.resolve()).replace("\\", "/")


def should_skip_dir(dirname: str) -> bool:
    return dirname.lower() in DEFAULT_SKIP_DIRS


def iter_python_files(project_dir: Path) -> Iterable[Path]:
    for current_root, dirs, files in os.walk(project_dir):
        dirs[:] = [dirname for dirname in dirs if not should_skip_dir(dirname)]
        for filename in files:
            if filename.endswith(".py"):
                yield Path(current_root) / filename


def parse_python_file(
    file_path: Path,
    project_dir: Path,
    max_file_bytes: int,
    server_name: str,
) -> Tuple[Optional[ParsedFile], Optional[Dict[str, Any]], bool]:
    rel_path = normalize_rel_path(file_path, project_dir)

    try:
        file_size = file_path.stat().st_size
    except OSError as exc:
        return None, make_failure(server_name, rel_path, "stat", exc), False

    if file_size > max_file_bytes:
        return None, None, True

    try:
        source = file_path.read_text(encoding="utf-8", errors="ignore")
    except OSError as exc:
        return None, make_failure(server_name, rel_path, "read", exc), False

    try:
        tree = ast.parse(source, filename=str(file_path), type_comments=True)
    except SyntaxError as exc:
        return None, make_failure(server_name, rel_path, "parse", exc), False
    except ValueError as exc:
        return None, make_failure(server_name, rel_path, "parse", exc), False

    return ParsedFile(path=file_path, rel_path=rel_path, tree=tree), None, False


def make_failure(
    server_name: str,
    file_path: Optional[str],
    stage: str,
    exc: BaseException,
) -> Dict[str, Any]:
    return {
        "server_name": server_name,
        "file_path": file_path,
        "stage": stage,
        "error_type": type(exc).__name__,
        "error": str(exc),
    }


def build_project_index(parsed_files: Sequence[ParsedFile]) -> ProjectIndex:
    by_name: Dict[str, List[FunctionInfo]] = {}
    by_file_name: Dict[Tuple[str, str], List[FunctionInfo]] = {}
    by_node_id: Dict[int, FunctionInfo] = {}
    constants_by_name: Dict[str, List[str]] = {}
    constants_by_file_name: Dict[Tuple[str, str], str] = {}

    for parsed_file in parsed_files:
        collector = FunctionCollector(parsed_file.path, parsed_file.rel_path)
        collector.visit(parsed_file.tree)
        for function in collector.functions:
            by_name.setdefault(function.name, []).append(function)
            by_file_name.setdefault((function.rel_path, function.name), []).append(function)
            by_node_id[id(function.node)] = function

        for name, value in collect_module_string_constants(parsed_file.tree):
            constants_by_name.setdefault(name, []).append(value)
            constants_by_file_name[(parsed_file.rel_path, name)] = value

    return ProjectIndex(
        by_name=by_name,
        by_file_name=by_file_name,
        by_node_id=by_node_id,
        constants_by_name=constants_by_name,
        constants_by_file_name=constants_by_file_name,
    )


def collect_module_string_constants(tree: ast.Module) -> Iterable[Tuple[str, str]]:
    for stmt in tree.body:
        if isinstance(stmt, ast.Assign):
            value = literal_string(stmt.value)
            if value is None:
                continue
            for target in stmt.targets:
                if isinstance(target, ast.Name):
                    yield target.id, value
        elif isinstance(stmt, ast.AnnAssign) and isinstance(stmt.target, ast.Name):
            value = literal_string(stmt.value)
            if value is not None:
                yield stmt.target.id, value
        elif isinstance(stmt, ast.ClassDef):
            for class_stmt in stmt.body:
                if isinstance(class_stmt, ast.Assign):
                    value = literal_string(class_stmt.value)
                    if value is None:
                        continue
                    for target in class_stmt.targets:
                        if isinstance(target, ast.Name):
                            qualified_name = f"{stmt.name}.{target.id}"
                            yield qualified_name, value
                            yield f"{qualified_name}.value", value
                elif isinstance(class_stmt, ast.AnnAssign) and isinstance(class_stmt.target, ast.Name):
                    value = literal_string(class_stmt.value)
                    if value is not None:
                        qualified_name = f"{stmt.name}.{class_stmt.target.id}"
                        yield qualified_name, value
                        yield f"{qualified_name}.value", value


def literal_string(node: Optional[ast.AST]) -> Optional[str]:
    if node is None:
        return None
    try:
        value = ast.literal_eval(node)
    except (ValueError, SyntaxError):
        return None
    return value if isinstance(value, str) else None


def expression_to_text(node: Optional[ast.AST]) -> Optional[str]:
    if node is None:
        return None
    try:
        return ast.unparse(node)
    except Exception:
        return None


def text_from_node(
    node: Optional[ast.AST],
    current_rel_path: str,
    index: ProjectIndex,
    allow_expression_fallback: bool = True,
) -> Optional[str]:
    value = literal_string(node)
    if value is not None:
        return value

    if isinstance(node, ast.Name):
        same_file_value = index.constants_by_file_name.get((current_rel_path, node.id))
        if same_file_value is not None:
            return same_file_value

        global_values = index.constants_by_name.get(node.id, [])
        unique_values = set(global_values)
        if len(unique_values) == 1:
            return global_values[0]

    if isinstance(node, ast.Attribute):
        attribute_name = full_attribute_name(node)
        candidate_names = [attribute_name]
        if attribute_name.endswith(".value"):
            candidate_names.append(attribute_name[: -len(".value")])

        for candidate_name in candidate_names:
            same_file_value = index.constants_by_file_name.get(
                (current_rel_path, candidate_name)
            )
            if same_file_value is not None:
                return same_file_value

            global_values = index.constants_by_name.get(candidate_name, [])
            unique_values = set(global_values)
            if len(unique_values) == 1:
                return global_values[0]

    if allow_expression_fallback:
        return expression_to_text(node)

    return None


def final_name(node: ast.AST) -> str:
    if isinstance(node, ast.Call):
        return final_name(node.func)
    if isinstance(node, ast.Attribute):
        return node.attr
    if isinstance(node, ast.Name):
        return node.id
    return ""


def full_attribute_name(node: ast.AST) -> str:
    if isinstance(node, ast.Name):
        return node.id
    if isinstance(node, ast.Attribute):
        prefix = full_attribute_name(node.value)
        return f"{prefix}.{node.attr}" if prefix else node.attr
    return ""


def is_tool_decorator(decorator: ast.AST) -> bool:
    return final_name(decorator).lower() == "tool"


def is_custom_tool_decorator(decorator: ast.AST) -> bool:
    name = final_name(decorator).lower()
    if name == "tool":
        return False
    if name != "mcp_tool" and not name.endswith("_tool"):
        return False

    call = decorator_call(decorator)
    if call is None:
        return False
    return (
        keyword_node(call, NAME_KEYWORDS) is not None
        or keyword_node(call, DESCRIPTION_KEYWORDS) is not None
    )


def is_list_tools_decorator(decorator: ast.AST) -> bool:
    return final_name(decorator).lower() == "list_tools"


def is_call_tool_decorator(decorator: ast.AST) -> bool:
    return final_name(decorator).lower() == "call_tool"


def is_tool_constructor_call(node: ast.Call) -> bool:
    return final_name(node.func) == "Tool"


def is_add_tool_call(node: ast.Call) -> bool:
    return isinstance(node.func, ast.Attribute) and node.func.attr == "add_tool"


def keyword_node(call: ast.Call, names: Sequence[str]) -> Optional[ast.AST]:
    allowed = set(names)
    for keyword in call.keywords:
        if keyword.arg in allowed:
            return keyword.value
    return None


def text_keyword(
    call: ast.Call,
    names: Sequence[str],
    current_rel_path: str,
    index: ProjectIndex,
    allow_expression_fallback: bool = True,
) -> Optional[str]:
    return text_from_node(
        keyword_node(call, names),
        current_rel_path,
        index,
        allow_expression_fallback=allow_expression_fallback,
    )


def positional_text(
    call: ast.Call,
    position: int,
    current_rel_path: str,
    index: ProjectIndex,
    allow_expression_fallback: bool = True,
) -> Optional[str]:
    if len(call.args) <= position:
        return None
    return text_from_node(
        call.args[position],
        current_rel_path,
        index,
        allow_expression_fallback=allow_expression_fallback,
    )


def decorator_call(decorator: ast.AST) -> Optional[ast.Call]:
    return decorator if isinstance(decorator, ast.Call) else None


def callable_candidate_names(node: Optional[ast.AST]) -> List[str]:
    if node is None:
        return []

    if isinstance(node, ast.Name):
        return [node.id]

    if isinstance(node, ast.Attribute):
        names = []
        full_name = full_attribute_name(node)
        if full_name:
            names.append(full_name)
        if node.attr not in names:
            names.append(node.attr)
        return names

    if isinstance(node, ast.Call) and is_partial_call(node) and node.args:
        return callable_candidate_names(node.args[0])

    return []


def is_partial_call(node: ast.Call) -> bool:
    name = full_attribute_name(node.func)
    return name in {"partial", "functools.partial"}


def is_callable_reference(node: ast.AST) -> bool:
    if isinstance(node, (ast.Name, ast.Attribute)):
        return True
    return isinstance(node, ast.Call) and is_partial_call(node) and bool(node.args)


def resolve_callable(
    node: Optional[ast.AST],
    current_rel_path: str,
    index: ProjectIndex,
) -> Optional[FunctionInfo]:
    for name in callable_candidate_names(node):
        simple_name = name.rsplit(".", 1)[-1]

        same_file_candidates = index.by_file_name.get((current_rel_path, simple_name), [])
        if same_file_candidates:
            return same_file_candidates[0]

        global_candidates = index.by_name.get(simple_name, [])
        if global_candidates:
            return global_candidates[0]

    return None


def tool_constructor_callable(call: ast.Call) -> Optional[ast.AST]:
    explicit = keyword_node(call, CALLABLE_KEYWORDS)
    if explicit is not None:
        return explicit

    for arg in call.args:
        if is_callable_reference(arg):
            return arg

    return None


def add_tool_callable(call: ast.Call) -> Optional[ast.AST]:
    if call.args:
        return call.args[0]
    return keyword_node(call, CALLABLE_KEYWORDS)


def registered_name_from_decorator(
    call: Optional[ast.Call],
    fallback_name: str,
    current_rel_path: str,
    index: ProjectIndex,
) -> str:
    if call is not None:
        name = text_keyword(
            call,
            NAME_KEYWORDS,
            current_rel_path,
            index,
            allow_expression_fallback=False,
        )
        if name:
            return name

        positional_name = positional_text(
            call,
            0,
            current_rel_path,
            index,
            allow_expression_fallback=False,
        )
        if positional_name:
            return positional_name

    return fallback_name


def registered_name_from_tool_call(
    call: ast.Call,
    fallback_name: str,
    current_rel_path: str,
    index: ProjectIndex,
) -> str:
    name = text_keyword(
        call,
        NAME_KEYWORDS,
        current_rel_path,
        index,
        allow_expression_fallback=False,
    )
    if name:
        return name

    positional_name = positional_text(
        call,
        0,
        current_rel_path,
        index,
        allow_expression_fallback=False,
    )
    return positional_name or fallback_name


def registered_name_from_add_tool_call(
    call: ast.Call,
    fallback_name: str,
    current_rel_path: str,
    index: ProjectIndex,
) -> str:
    name = text_keyword(
        call,
        NAME_KEYWORDS,
        current_rel_path,
        index,
        allow_expression_fallback=False,
    )
    if name:
        return name

    positional_name = positional_text(
        call,
        1,
        current_rel_path,
        index,
        allow_expression_fallback=False,
    )
    return positional_name or fallback_name


def description_from_decorator(
    call: Optional[ast.Call],
    function_node: ast.AST,
    current_rel_path: str,
    index: ProjectIndex,
) -> Optional[str]:
    if call is not None:
        description = text_keyword(call, DESCRIPTION_KEYWORDS, current_rel_path, index)
        if description:
            return description

        positional_description = positional_text(call, 1, current_rel_path, index)
        if positional_description:
            return positional_description

    return ast.get_docstring(function_node)


def description_from_tool_call(
    call: ast.Call,
    function_node: ast.AST,
    current_rel_path: str,
    index: ProjectIndex,
) -> Optional[str]:
    description = text_keyword(call, DESCRIPTION_KEYWORDS, current_rel_path, index)
    if description:
        return description

    positional_description = positional_text(call, 1, current_rel_path, index)
    if positional_description:
        return positional_description

    return ast.get_docstring(function_node)


def description_from_add_tool_call(
    call: ast.Call,
    function_node: ast.AST,
    current_rel_path: str,
    index: ProjectIndex,
) -> Optional[str]:
    description = text_keyword(call, DESCRIPTION_KEYWORDS, current_rel_path, index)
    if description:
        return description

    positional_description = positional_text(call, 2, current_rel_path, index)
    if positional_description:
        return positional_description

    return ast.get_docstring(function_node)


def tool_metadata_from_list_tools_call(
    call: ast.Call,
    current_rel_path: str,
    index: ProjectIndex,
) -> Optional[Tuple[str, Optional[str]]]:
    tool_name = text_keyword(
        call,
        NAME_KEYWORDS,
        current_rel_path,
        index,
        allow_expression_fallback=False,
    )
    if not tool_name:
        tool_name = positional_text(
            call,
            0,
            current_rel_path,
            index,
            allow_expression_fallback=False,
        )
    if not tool_name:
        return None

    description = text_keyword(call, DESCRIPTION_KEYWORDS, current_rel_path, index)
    if not description:
        description = positional_text(call, 1, current_rel_path, index)

    return tool_name, description


def list_tools_metadata_from_function(
    function_node: ast.AST,
    current_rel_path: str,
    index: ProjectIndex,
) -> List[Tuple[str, Optional[str]]]:
    result: List[Tuple[str, Optional[str]]] = []
    for node in ast.walk(function_node):
        if not isinstance(node, ast.Call) or not is_tool_constructor_call(node):
            continue
        item = tool_metadata_from_list_tools_call(node, current_rel_path, index)
        if item is not None:
            result.append(item)
    return result


def decorated_functions(
    index: ProjectIndex,
    predicate: Any,
) -> List[FunctionInfo]:
    functions: List[FunctionInfo] = []
    seen: Set[int] = set()
    for candidates in index.by_name.values():
        for function_info in candidates:
            node_id = id(function_info.node)
            if node_id in seen:
                continue
            seen.add(node_id)
            node = function_info.node
            if not isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
                continue
            if any(predicate(decorator) for decorator in node.decorator_list):
                functions.append(function_info)
    return functions


def call_tool_handlers(index: ProjectIndex, current_rel_path: str) -> List[FunctionInfo]:
    handlers = decorated_functions(index, is_call_tool_decorator)
    handlers.sort(key=lambda item: 0 if item.rel_path == current_rel_path else 1)
    return handlers


def resolve_low_level_tool_entry(
    tool_name: str,
    current_rel_path: str,
    index: ProjectIndex,
) -> Optional[FunctionInfo]:
    fallback: Optional[FunctionInfo] = None
    for handler in call_tool_handlers(index, current_rel_path):
        if fallback is None:
            fallback = handler
        target = resolve_dispatch_target(handler, tool_name, index)
        if target is not None:
            return target
    return fallback


def resolve_dispatch_target(
    call_tool_info: FunctionInfo,
    tool_name: str,
    index: ProjectIndex,
) -> Optional[FunctionInfo]:
    node = call_tool_info.node
    if not isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
        return None

    for child in ast.walk(node):
        if isinstance(child, ast.Match):
            for case in child.cases:
                if match_pattern_matches_tool(case.pattern, tool_name, call_tool_info.rel_path, index):
                    target = first_resolved_callable_in_statements(
                        case.body,
                        call_tool_info,
                        index,
                    )
                    if target is not None:
                        return target
        elif isinstance(child, ast.If):
            if condition_matches_tool(child.test, tool_name, call_tool_info.rel_path, index):
                target = first_resolved_callable_in_statements(
                    child.body,
                    call_tool_info,
                    index,
                )
                if target is not None:
                    return target

    return None


def match_pattern_matches_tool(
    pattern: ast.AST,
    tool_name: str,
    current_rel_path: str,
    index: ProjectIndex,
) -> bool:
    if isinstance(pattern, ast.MatchValue):
        return (
            text_from_node(
                pattern.value,
                current_rel_path,
                index,
                allow_expression_fallback=False,
            )
            == tool_name
        )
    if isinstance(pattern, ast.MatchOr):
        return any(
            match_pattern_matches_tool(item, tool_name, current_rel_path, index)
            for item in pattern.patterns
        )
    return False


def condition_matches_tool(
    node: ast.AST,
    tool_name: str,
    current_rel_path: str,
    index: ProjectIndex,
) -> bool:
    if isinstance(node, ast.BoolOp) and isinstance(node.op, ast.Or):
        return any(condition_matches_tool(item, tool_name, current_rel_path, index) for item in node.values)

    if not isinstance(node, ast.Compare):
        return False

    values = [node.left, *node.comparators]
    text_values = [
        text_from_node(value, current_rel_path, index, allow_expression_fallback=False)
        for value in values
    ]
    if any(isinstance(operator, ast.Eq) for operator in node.ops) and tool_name in text_values:
        return True

    for operator, comparator in zip(node.ops, node.comparators):
        if not isinstance(operator, ast.In):
            continue
        if text_from_node(node.left, current_rel_path, index, allow_expression_fallback=True) not in {"name", "tool_name"}:
            continue
        if sequence_contains_tool_name(comparator, tool_name, current_rel_path, index):
            return True

    return False


def sequence_contains_tool_name(
    node: ast.AST,
    tool_name: str,
    current_rel_path: str,
    index: ProjectIndex,
) -> bool:
    if isinstance(node, (ast.List, ast.Tuple, ast.Set)):
        values = node.elts
    else:
        values = [node]
    for value in values:
        if (
            text_from_node(value, current_rel_path, index, allow_expression_fallback=False)
            == tool_name
        ):
            return True
    return False


def first_resolved_callable_in_statements(
    statements: Sequence[ast.stmt],
    call_tool_info: FunctionInfo,
    index: ProjectIndex,
) -> Optional[FunctionInfo]:
    for statement in statements:
        for child in ast.walk(statement):
            if not isinstance(child, ast.Call):
                continue
            function_info = resolve_callable(child.func, call_tool_info.rel_path, index)
            if function_info is None:
                continue
            if id(function_info.node) == id(call_tool_info.node):
                continue
            return function_info
    return None


def is_explicit_description(call: Optional[ast.Call]) -> bool:
    if call is None:
        return False
    return keyword_node(call, DESCRIPTION_KEYWORDS) is not None


def signature_from_function(function_node: ast.AST) -> Optional[str]:
    if not isinstance(function_node, (ast.FunctionDef, ast.AsyncFunctionDef)):
        return None

    try:
        prefix = "async def" if isinstance(function_node, ast.AsyncFunctionDef) else "def"
        params = format_arguments(function_node.args)
        return_text = (
            f" -> {ast.unparse(function_node.returns)}"
            if function_node.returns is not None
            else ""
        )
        return f"{prefix} {function_node.name}({params}){return_text}"
    except Exception:
        prefix = "async def" if isinstance(function_node, ast.AsyncFunctionDef) else "def"
        return f"{prefix} {function_node.name}(...)"


def format_arguments(arguments: ast.arguments) -> str:
    params: List[str] = []

    positional_args = [*arguments.posonlyargs, *arguments.args]
    positional_defaults: List[Optional[ast.AST]] = [None] * (
        len(positional_args) - len(arguments.defaults)
    ) + list(arguments.defaults)

    for index, (arg, default) in enumerate(zip(positional_args, positional_defaults)):
        params.append(format_arg(arg, default))
        if arguments.posonlyargs and index == len(arguments.posonlyargs) - 1:
            params.append("/")

    if arguments.vararg is not None:
        params.append("*" + format_arg(arguments.vararg, None))
    elif arguments.kwonlyargs:
        params.append("*")

    for arg, default in zip(arguments.kwonlyargs, arguments.kw_defaults):
        params.append(format_arg(arg, default))

    if arguments.kwarg is not None:
        params.append("**" + format_arg(arguments.kwarg, None))

    return ", ".join(params)


def format_arg(arg: ast.arg, default: Optional[ast.AST]) -> str:
    text = arg.arg
    annotation = arg.annotation
    if annotation is not None:
        text += f": {ast.unparse(annotation)}"
    elif arg.type_comment:
        text += f": {arg.type_comment}"

    if default is not None:
        text += f" = {ast.unparse(default)}"

    return text


def return_from_function(function_node: ast.AST) -> Optional[str]:
    if not isinstance(function_node, (ast.FunctionDef, ast.AsyncFunctionDef)):
        return None

    if function_node.returns is not None:
        try:
            return ast.unparse(function_node.returns)
        except Exception:
            return None

    type_comment = getattr(function_node, "type_comment", None)
    if type_comment and "->" in type_comment:
        return type_comment.rsplit("->", 1)[-1].strip() or None

    return None


def make_tool_record(
    server_name: str,
    tool_name: str,
    description: Optional[str],
    function_info: FunctionInfo,
    pattern: str,
    include_location: bool,
) -> Dict[str, Any]:
    record: Dict[str, Any] = {
        "server_name": server_name,
        "tool_name": tool_name,
        "description": description,
        "signature": signature_from_function(function_info.node),
        "return": return_from_function(function_info.node),
    }

    if include_location:
        record.update(
            {
                "file_path": function_info.rel_path,
                "line": function_info.lineno,
                "end_line": function_info.end_lineno,
                "pattern": pattern,
            }
        )

    return record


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


def extract_tools_from_file(
    parsed_file: ParsedFile,
    server_name: str,
    index: ProjectIndex,
    include_location: bool,
) -> List[Dict[str, Any]]:
    tools: List[Dict[str, Any]] = []

    for node in ast.walk(parsed_file.tree):
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            for decorator in node.decorator_list:
                if not is_tool_decorator(decorator):
                    if is_custom_tool_decorator(decorator):
                        function_info = index.by_node_id.get(id(node))
                        if function_info is None:
                            continue
                        call = decorator_call(decorator)
                        tool_name = registered_name_from_decorator(
                            call,
                            node.name,
                            parsed_file.rel_path,
                            index,
                        )
                        description = description_from_decorator(
                            call,
                            node,
                            parsed_file.rel_path,
                            index,
                        )
                        tools.append(
                            make_tool_record(
                                server_name,
                                tool_name,
                                description,
                                function_info,
                                "custom_tool_decorator",
                                include_location,
                            )
                        )
                    elif is_list_tools_decorator(decorator):
                        list_tools_info = index.by_node_id.get(id(node))
                        if list_tools_info is None:
                            continue
                        for tool_name, description in list_tools_metadata_from_function(
                            node,
                            parsed_file.rel_path,
                            index,
                        ):
                            entry_info = resolve_low_level_tool_entry(
                                tool_name,
                                parsed_file.rel_path,
                                index,
                            ) or list_tools_info
                            if description is None:
                                description = ast.get_docstring(entry_info.node)
                            tools.append(
                                make_tool_record(
                                    server_name,
                                    tool_name,
                                    description,
                                    entry_info,
                                    "list_tools_dispatch",
                                    include_location,
                                )
                            )
                    continue

                function_info = index.by_node_id.get(id(node))
                if function_info is None:
                    continue

                call = decorator_call(decorator)
                tool_name = registered_name_from_decorator(
                    call,
                    node.name,
                    parsed_file.rel_path,
                    index,
                )
                description = description_from_decorator(
                    call,
                    node,
                    parsed_file.rel_path,
                    index,
                )
                pattern = (
                    "decorator_explicit"
                    if is_explicit_description(call)
                    else "decorator_implicit"
                )
                tools.append(
                    make_tool_record(
                        server_name,
                        tool_name,
                        description,
                        function_info,
                        pattern,
                        include_location,
                    )
                )

        elif isinstance(node, ast.Call):
            if is_tool_constructor_call(node):
                callable_expr = tool_constructor_callable(node)
                function_info = resolve_callable(callable_expr, parsed_file.rel_path, index)
                if function_info is None:
                    continue

                tool_name = registered_name_from_tool_call(
                    node,
                    function_info.name,
                    parsed_file.rel_path,
                    index,
                )
                description = description_from_tool_call(
                    node,
                    function_info.node,
                    parsed_file.rel_path,
                    index,
                )
                tools.append(
                    make_tool_record(
                        server_name,
                        tool_name,
                        description,
                        function_info,
                        "object_registration",
                        include_location,
                    )
                )

            elif is_add_tool_call(node):
                callable_expr = add_tool_callable(node)
                function_info = resolve_callable(callable_expr, parsed_file.rel_path, index)
                if function_info is None:
                    continue

                tool_name = registered_name_from_add_tool_call(
                    node,
                    function_info.name,
                    parsed_file.rel_path,
                    index,
                )
                description = description_from_add_tool_call(
                    node,
                    function_info.node,
                    parsed_file.rel_path,
                    index,
                )
                tools.append(
                    make_tool_record(
                        server_name,
                        tool_name,
                        description,
                        function_info,
                        "method_registration",
                        include_location,
                    )
                )

    return tools


def deduplicate_tools(tools: Sequence[Dict[str, Any]]) -> List[Dict[str, Any]]:
    unique: Dict[Tuple[str, str], Dict[str, Any]] = {}

    for tool in tools:
        key = (str(tool.get("tool_name") or ""), str(tool.get("signature") or ""))
        existing = unique.get(key)
        if existing is None:
            unique[key] = dict(tool)
            continue

        if not existing.get("description") and tool.get("description"):
            unique[key] = dict(tool)

    return list(unique.values())


def current_timestamp() -> str:
    return datetime.now().astimezone().isoformat(timespec="seconds")


def count_patterns(tools: Sequence[Dict[str, Any]]) -> Dict[str, int]:
    counter = Counter(str(tool.get("pattern") or "unknown") for tool in tools)
    counts = {pattern: int(counter.get(pattern, 0)) for pattern in PATTERN_NAMES}
    for pattern in sorted(counter):
        if pattern not in counts:
            counts[pattern] = int(counter[pattern])
    return counts


def project_tool_index(tools: Sequence[Dict[str, Any]]) -> List[Dict[str, Any]]:
    indexed_tools: List[Dict[str, Any]] = []
    for tool in tools:
        indexed_tools.append(
            {
                "tool_name": tool.get("tool_name"),
                "signature": tool.get("signature"),
                "return": tool.get("return"),
                "description_present": bool(tool.get("description")),
                "pattern": tool.get("pattern"),
                "file_path": tool.get("file_path"),
                "line": tool.get("line"),
            }
        )
    return indexed_tools


def build_project_summary(
    server_name: str,
    project_dir: Path,
    project_tools_name: str,
    parsed_files: int,
    skipped_files: int,
    failures: Sequence[Dict[str, Any]],
    raw_tools: Sequence[Dict[str, Any]],
    unique_tools: Sequence[Dict[str, Any]],
    elapsed_ms: int,
) -> Dict[str, Any]:
    raw_tool_count = len(raw_tools)
    unique_tool_count = len(unique_tools)
    with_description_count = sum(1 for tool in unique_tools if tool.get("description"))
    with_return_count = sum(1 for tool in unique_tools if tool.get("return"))

    return {
        "schema_version": 2,
        "parser_backend": PARSER_BACKEND,
        "generated_at": current_timestamp(),
        "server_name": server_name,
        "project_path": path_to_text(project_dir),
        "output": {
            "project_tools_jsonl": project_tools_name,
            "project_tools_path": path_to_text(project_tools_path(project_dir, project_tools_name)),
        },
        "parsed_files": parsed_files,
        "skipped_large_files": skipped_files,
        "failure_count": len(failures),
        "raw_tool_count": raw_tool_count,
        "unique_tool_count": unique_tool_count,
        "duplicate_tool_count": max(0, raw_tool_count - unique_tool_count),
        "pattern_counts_raw": count_patterns(raw_tools),
        "description": {
            "with_description_count": with_description_count,
            "without_description_count": unique_tool_count - with_description_count,
        },
        "return": {
            "with_return_count": with_return_count,
            "without_return_count": unique_tool_count - with_return_count,
        },
        "elapsed_ms": elapsed_ms,
        "tools": project_tool_index(unique_tools),
    }


def compact_server_summary(summary: Dict[str, Any]) -> Dict[str, Any]:
    return {
        "server_name": summary.get("server_name"),
        "project_path": summary.get("project_path"),
        "parser_backend": summary.get("parser_backend"),
        "raw_tool_count": int(summary.get("raw_tool_count") or 0),
        "unique_tool_count": int(summary.get("unique_tool_count") or 0),
        "duplicate_tool_count": int(summary.get("duplicate_tool_count") or 0),
        "failure_count": int(summary.get("failure_count") or 0),
        "parsed_files": int(summary.get("parsed_files") or 0),
        "skipped_large_files": int(summary.get("skipped_large_files") or 0),
    }


def merge_pattern_counts(summaries: Sequence[Dict[str, Any]]) -> Dict[str, int]:
    merged: Counter[str] = Counter()
    for summary in summaries:
        for pattern, count in (summary.get("pattern_counts_raw") or {}).items():
            try:
                merged[str(pattern)] += int(count)
            except (TypeError, ValueError):
                continue

    counts = {pattern: int(merged.get(pattern, 0)) for pattern in PATTERN_NAMES}
    for pattern in sorted(merged):
        if pattern not in counts:
            counts[pattern] = int(merged[pattern])
    return counts


def sum_nested_count(
    summaries: Sequence[Dict[str, Any]],
    parent_key: str,
    child_key: str,
) -> int:
    total = 0
    for summary in summaries:
        section = summary.get(parent_key) or {}
        try:
            total += int(section.get(child_key) or 0)
        except (TypeError, ValueError):
            continue
    return total


def build_global_summary(
    all_projects: Sequence[Tuple[str, Path]],
    scanned_summaries: Sequence[Dict[str, Any]],
    resumed_summaries: Sequence[Dict[str, Any]],
    resume_missing_project_summary_count: int,
    args: argparse.Namespace,
    elapsed_ms: int,
) -> Dict[str, Any]:
    all_summaries = [*resumed_summaries, *scanned_summaries]
    server_summaries = sorted(
        (compact_server_summary(summary) for summary in all_summaries),
        key=lambda item: str(item.get("server_name") or "").lower(),
    )

    input_mode = "project_dir" if args.project_dir else "root_dir"
    input_path = Path(args.project_dir or args.root_dir)
    parsed_files = sum(int(summary.get("parsed_files") or 0) for summary in all_summaries)
    skipped_files = sum(
        int(summary.get("skipped_large_files") or 0) for summary in all_summaries
    )
    failure_count = sum(int(summary.get("failure_count") or 0) for summary in all_summaries)
    raw_tool_count = sum(int(summary.get("raw_tool_count") or 0) for summary in all_summaries)
    unique_tool_count = sum(
        int(summary.get("unique_tool_count") or 0) for summary in all_summaries
    )
    duplicate_tool_count = sum(
        int(summary.get("duplicate_tool_count") or 0) for summary in all_summaries
    )

    return {
        "schema_version": 2,
        "parser_backend": PARSER_BACKEND,
        "generated_at": current_timestamp(),
        "input": {
            "mode": input_mode,
            "path": path_to_text(input_path),
        },
        "output": {
            "global_tools_jsonl": args.output,
            "global_summary": args.global_summary,
            "project_tools_name": args.project_tools_name,
            "project_tools_enabled": bool(args.write_project_tools),
            "project_summary_name": args.project_summary_name,
            "project_summary_enabled": bool(args.write_project_summary),
            "failures_jsonl": args.failures,
        },
        "config": {
            "parser_backend": PARSER_BACKEND,
            "workers": args.workers,
            "include_location": bool(args.include_location),
            "resume": bool(args.resume),
            "max_file_size_mb": args.max_file_size_mb,
        },
        "totals": {
            "server_count": len(all_projects),
            "processed_server_count": len(all_summaries),
            "scanned_server_count": len(scanned_summaries),
            "resumed_server_count": len(resumed_summaries),
            "resume_missing_project_summary_count": resume_missing_project_summary_count,
            "parsed_files": parsed_files,
            "skipped_large_files": skipped_files,
            "failure_count": failure_count,
            "raw_tool_count": raw_tool_count,
            "unique_tool_count": unique_tool_count,
            "duplicate_tool_count": duplicate_tool_count,
            "elapsed_ms": elapsed_ms,
        },
        "pattern_counts_raw": merge_pattern_counts(all_summaries),
        "description": {
            "with_description_count": sum_nested_count(
                all_summaries,
                "description",
                "with_description_count",
            ),
            "without_description_count": sum_nested_count(
                all_summaries,
                "description",
                "without_description_count",
            ),
        },
        "return": {
            "with_return_count": sum_nested_count(
                all_summaries,
                "return",
                "with_return_count",
            ),
            "without_return_count": sum_nested_count(
                all_summaries,
                "return",
                "without_return_count",
            ),
        },
        "servers": server_summaries,
    }


def analyze_project(
    server_name: str,
    project_dir: Path,
    include_location: bool,
    max_file_bytes: int,
    project_tools_name: str,
) -> ProjectResult:
    started_at = time.perf_counter()
    parsed_files: List[ParsedFile] = []
    failures: List[Dict[str, Any]] = []
    skipped_files = 0

    for file_path in iter_python_files(project_dir):
        parsed_file, failure, skipped = parse_python_file(
            file_path,
            project_dir,
            max_file_bytes,
            server_name,
        )
        if skipped:
            skipped_files += 1
        if failure is not None:
            failures.append(failure)
        if parsed_file is not None:
            parsed_files.append(parsed_file)

    index = build_project_index(parsed_files)
    raw_tools: List[Dict[str, Any]] = []
    for parsed_file in parsed_files:
        try:
            raw_tools.extend(
                extract_tools_from_file(
                    parsed_file,
                    server_name,
                    index,
                    True,
                )
            )
        except Exception as exc:
            failures.append(make_failure(server_name, parsed_file.rel_path, "extract", exc))

    unique_tools = deduplicate_tools(raw_tools)
    elapsed_ms = int((time.perf_counter() - started_at) * 1000)
    summary = build_project_summary(
        server_name=server_name,
        project_dir=project_dir,
        project_tools_name=project_tools_name,
        parsed_files=len(parsed_files),
        skipped_files=skipped_files,
        failures=failures,
        raw_tools=raw_tools,
        unique_tools=unique_tools,
        elapsed_ms=elapsed_ms,
    )

    return ProjectResult(
        server_name=server_name,
        project_path=path_to_text(project_dir),
        tools=unique_tools,
        raw_tool_count=len(raw_tools),
        failures=failures,
        parsed_files=len(parsed_files),
        skipped_files=skipped_files,
        elapsed_ms=elapsed_ms,
        summary=summary,
    )


def discover_projects(args: argparse.Namespace) -> List[Tuple[str, Path]]:
    if args.project_dir:
        project_dir = Path(args.project_dir).resolve()
        return [(project_dir.name, project_dir)]

    root_dir = Path(args.root_dir).resolve()
    projects: List[Tuple[str, Path]] = []
    for child in sorted(root_dir.iterdir(), key=lambda item: item.name.lower()):
        if child.is_dir() and not should_skip_dir(child.name):
            projects.append((child.name, child))
    return projects


def load_completed_servers(output_path: Path) -> Set[str]:
    completed: Set[str] = set()
    if not output_path.exists():
        return completed

    try:
        with output_path.open("r", encoding="utf-8") as handle:
            for line in handle:
                line = line.strip()
                if not line:
                    continue
                try:
                    item = json.loads(line)
                except json.JSONDecodeError:
                    continue
                server_name = item.get("server_name")
                if isinstance(server_name, str) and server_name:
                    completed.add(server_name)
    except OSError:
        return completed

    return completed


def project_summary_path(project_dir: Path, summary_name: str) -> Path:
    return project_dir / summary_name


def project_tools_path(project_dir: Path, tools_name: str) -> Path:
    return project_dir / tools_name


def load_json_dict(path: Path) -> Optional[Dict[str, Any]]:
    try:
        with path.open("r", encoding="utf-8") as handle:
            data = json.load(handle)
    except (OSError, json.JSONDecodeError):
        return None
    return data if isinstance(data, dict) else None


def load_project_summary(
    server_name: str,
    project_dir: Path,
    summary_name: str,
) -> Optional[Dict[str, Any]]:
    summary = load_json_dict(project_summary_path(project_dir, summary_name))
    if summary is None:
        return None
    if summary.get("server_name") not in (None, server_name):
        return None
    summary.setdefault("server_name", server_name)
    summary.setdefault("project_path", path_to_text(project_dir))
    return summary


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


def write_project_tools_file(
    server_name: str,
    project_dir: Path,
    tools_name: str,
    tools: Sequence[Dict[str, Any]],
    include_location: bool,
) -> Optional[Dict[str, Any]]:
    try:
        write_jsonl_file(
            project_tools_path(project_dir, tools_name),
            public_tool_records(tools, include_location),
        )
    except OSError as exc:
        return make_failure(server_name, tools_name, "write_project_tools", exc)
    return None


def write_project_summary_file(
    server_name: str,
    project_dir: Path,
    summary_name: str,
    summary: Dict[str, Any],
) -> Optional[Dict[str, Any]]:
    try:
        write_json_file(project_summary_path(project_dir, summary_name), summary)
    except OSError as exc:
        return make_failure(server_name, summary_name, "write_project_summary", exc)
    return None


def write_jsonl(handle: Any, rows: Sequence[Dict[str, Any]]) -> None:
    for row in rows:
        handle.write(json.dumps(row, ensure_ascii=False, separators=(",", ":")) + "\n")


def open_output_handle(path_text: Optional[str], append: bool):
    if not path_text:
        return nullcontext(None)
    if path_text == "-":
        return nullcontext(sys.stdout)

    output_path = Path(path_text)
    if output_path.parent and str(output_path.parent) != ".":
        output_path.parent.mkdir(parents=True, exist_ok=True)
    mode = "a" if append else "w"
    return output_path.open(mode, encoding="utf-8", newline="\n")


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="[redacted non-English text] Python MCP Server [redacted non-English text] MCP Tool [redacted non-English text] description、signature [redacted non-English text] return。"
    )
    source_group = parser.add_mutually_exclusive_group(required=True)
    source_group.add_argument("--project-dir", help="[redacted non-English text] MCP Server [redacted non-English text]。")
    source_group.add_argument("--root-dir", help="[redacted non-English text] MCP Server [redacted non-English text]。")

    parser.add_argument(
        "--output",
        help="[redacted non-English text]。[redacted non-English text] Tool JSONL；[redacted non-English text] - [redacted non-English text] stdout。[redacted non-English text]。",
    )
    parser.set_defaults(write_project_tools=True)
    parser.add_argument(
        "--write-project-tools",
        dest="write_project_tools",
        action="store_true",
        help="[redacted non-English text] MCP Server [redacted non-English text] Tool JSONL。[redacted non-English text]。",
    )
    parser.add_argument(
        "--no-project-tools",
        dest="write_project_tools",
        action="store_false",
        help="[redacted non-English text] MCP Server [redacted non-English text] Tool JSONL。",
    )
    parser.add_argument(
        "--project-tools-name",
        default=PROJECT_TOOLS_DEFAULT,
        help=f"[redacted non-English text] Tool JSONL [redacted non-English text]。[redacted non-English text] {PROJECT_TOOLS_DEFAULT}。",
    )
    parser.add_argument(
        "--include-location",
        action="store_true",
        help="[redacted non-English text] file_path、line、end_line、pattern。",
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
        help="[redacted non-English text]，[redacted non-English text] Tool JSONL [redacted non-English text] summary [redacted non-English text] server。[redacted non-English text] --output -。",
    )
    parser.add_argument(
        "--global-summary",
        default=GLOBAL_SUMMARY_DEFAULT,
        help=f"[redacted non-English text] JSON [redacted non-English text]。[redacted non-English text] {GLOBAL_SUMMARY_DEFAULT}。",
    )
    parser.set_defaults(write_project_summary=True)
    parser.add_argument(
        "--write-project-summary",
        dest="write_project_summary",
        action="store_true",
        help="[redacted non-English text] MCP Server [redacted non-English text] JSON。[redacted non-English text]。",
    )
    parser.add_argument(
        "--no-project-summary",
        dest="write_project_summary",
        action="store_false",
        help="[redacted non-English text] MCP Server [redacted non-English text] JSON。",
    )
    parser.add_argument(
        "--project-summary-name",
        default=PROJECT_SUMMARY_DEFAULT,
        help=f"[redacted non-English text] JSON [redacted non-English text]。[redacted non-English text] {PROJECT_SUMMARY_DEFAULT}。",
    )
    parser.add_argument(
        "--failures",
        help="[redacted non-English text]。[redacted non-English text] JSONL [redacted non-English text]。",
    )
    parser.add_argument(
        "--progress-every",
        type=int,
        default=100,
        help="[redacted non-English text] N [redacted non-English text] stderr [redacted non-English text]。[redacted non-English text] 100；[redacted non-English text] 0 [redacted non-English text]。",
    )
    parser.add_argument(
        "--max-file-size-mb",
        type=float,
        default=2.0,
        help="[redacted non-English text] N MB [redacted non-English text] .py [redacted non-English text]。[redacted non-English text] 2。",
    )
    return parser.parse_args()


def validate_args(args: argparse.Namespace) -> None:
    if args.workers < 1:
        raise SystemExit("--workers [redacted non-English text] 1")
    if args.max_file_size_mb <= 0:
        raise SystemExit("--max-file-size-mb [redacted non-English text] 0")
    if args.resume and args.output == "-":
        raise SystemExit("--resume [redacted non-English text] --output -")
    if not args.write_project_tools and not args.output:
        raise SystemExit("[redacted non-English text] Tool JSONL，[redacted non-English text] --output [redacted non-English text] Tool JSONL")
    if args.global_summary == "-":
        raise SystemExit("--global-summary [redacted non-English text]，[redacted non-English text] -")
    if args.failures == "-":
        raise SystemExit("--failures [redacted non-English text] -，[redacted non-English text]")
    project_tools_name = Path(args.project_tools_name)
    if (
        not args.project_tools_name
        or project_tools_name.is_absolute()
        or project_tools_name.name != args.project_tools_name
        or "/" in args.project_tools_name
        or "\\" in args.project_tools_name
    ):
        raise SystemExit("--project-tools-name [redacted non-English text]，[redacted non-English text]")
    project_summary_name = Path(args.project_summary_name)
    if (
        not args.project_summary_name
        or project_summary_name.is_absolute()
        or project_summary_name.name != args.project_summary_name
        or "/" in args.project_summary_name
        or "\\" in args.project_summary_name
    ):
        raise SystemExit("--project-summary-name [redacted non-English text]，[redacted non-English text]")
    if args.project_tools_name == args.project_summary_name:
        raise SystemExit("--project-tools-name [redacted non-English text] --project-summary-name [redacted non-English text]")

    global_summary_path = Path(args.global_summary).resolve()
    if args.output and args.output != "-":
        output_path = Path(args.output).resolve()
        if output_path == global_summary_path:
            raise SystemExit("--global-summary [redacted non-English text] --output [redacted non-English text]")
    if args.failures and args.output and args.output != "-":
        output_path = Path(args.output).resolve()
        failures_path = Path(args.failures).resolve()
        if output_path == failures_path:
            raise SystemExit("--failures [redacted non-English text] --output [redacted non-English text]")
        if failures_path == global_summary_path:
            raise SystemExit("--failures [redacted non-English text] --global-summary [redacted non-English text]")
    elif args.failures:
        failures_path = Path(args.failures).resolve()
        if failures_path == global_summary_path:
            raise SystemExit("--failures [redacted non-English text] --global-summary [redacted non-English text]")

    input_path = Path(args.project_dir or args.root_dir)
    if not input_path.exists():
        raise SystemExit(f"[redacted non-English text]: {input_path}")
    if not input_path.is_dir():
        raise SystemExit(f"[redacted non-English text]: {input_path}")


def print_progress(
    processed: int,
    total: int,
    total_tools: int,
    total_failures: int,
    total_skipped_files: int,
) -> None:
    print(
        (
            f"[progress] projects={processed}/{total}, "
            f"tools={total_tools}, failures={total_failures}, "
            f"skipped_large_files={total_skipped_files}"
        ),
        file=sys.stderr,
        flush=True,
    )


def main() -> int:
    started_at = time.perf_counter()
    args = parse_args()
    validate_args(args)

    all_projects = discover_projects(args)
    if not all_projects:
        print("[redacted non-English text]。", file=sys.stderr)
        empty_summary = build_global_summary(
            all_projects=[],
            scanned_summaries=[],
            resumed_summaries=[],
            resume_missing_project_summary_count=0,
            args=args,
            elapsed_ms=int((time.perf_counter() - started_at) * 1000),
        )
        write_json_file(Path(args.global_summary), empty_summary)
        return 0

    output_path = Path(args.output) if args.output and args.output != "-" else None
    projects = list(all_projects)
    resumed_summaries: List[Dict[str, Any]] = []
    resume_missing_project_summary_count = 0

    if args.resume:
        completed_servers = load_completed_servers(output_path) if output_path else set()
        pending_projects: List[Tuple[str, Path]] = []

        for server_name, project_dir in all_projects:
            existing_summary = load_project_summary(
                server_name,
                project_dir,
                args.project_summary_name,
            )
            existing_project_tools = project_tools_path(
                project_dir,
                args.project_tools_name,
            ).exists()
            has_current_summary = (
                existing_summary is not None
                and existing_summary.get("parser_backend") == PARSER_BACKEND
            )
            has_required_summary = has_current_summary or not args.write_project_summary
            has_required_project_tools = existing_project_tools or not args.write_project_tools

            if has_required_summary and has_required_project_tools:
                if has_current_summary and existing_summary is not None:
                    resumed_summaries.append(existing_summary)
                else:
                    resume_missing_project_summary_count += 1
                continue

            if (
                server_name in completed_servers
                and not args.write_project_summary
                and not args.write_project_tools
            ):
                resume_missing_project_summary_count += 1
                continue

            pending_projects.append((server_name, project_dir))

        projects = pending_projects

    if not projects:
        print("[redacted non-English text]，[redacted non-English text]。", file=sys.stderr)
        global_summary = build_global_summary(
            all_projects=all_projects,
            scanned_summaries=[],
            resumed_summaries=resumed_summaries,
            resume_missing_project_summary_count=resume_missing_project_summary_count,
            args=args,
            elapsed_ms=int((time.perf_counter() - started_at) * 1000),
        )
        write_json_file(Path(args.global_summary), global_summary)
        return 0

    max_file_bytes = int(args.max_file_size_mb * 1024 * 1024)
    worker_count = min(args.workers, len(projects))

    print(
        (
            f"[redacted non-English text]: pending_projects={len(projects)}, workers={worker_count}, "
            f"resumed_projects={len(resumed_summaries)}, "
            f"include_location={args.include_location}, max_file_size_mb={args.max_file_size_mb}"
        ),
        file=sys.stderr,
        flush=True,
    )

    output_append = bool(args.resume and output_path is not None and output_path.exists())
    failure_append = bool(args.resume and args.failures and Path(args.failures).exists())

    processed = 0
    scanned_summaries: List[Dict[str, Any]] = []
    total_tools = sum(int(s.get("unique_tool_count") or 0) for s in resumed_summaries)
    total_failures = sum(int(s.get("failure_count") or 0) for s in resumed_summaries)
    total_skipped_files = sum(
        int(s.get("skipped_large_files") or 0) for s in resumed_summaries
    )

    with open_output_handle(args.output, append=output_append) as output_handle:
        failure_context = (
            open_output_handle(args.failures, append=failure_append)
            if args.failures
            else nullcontext(None)
        )
        with failure_context as failure_handle:
            with ThreadPoolExecutor(max_workers=worker_count) as executor:
                future_to_project = {
                    executor.submit(
                        analyze_project,
                        server_name,
                        project_dir,
                        args.include_location,
                        max_file_bytes,
                        args.project_tools_name,
                    ): (server_name, project_dir)
                    for server_name, project_dir in projects
                }

                for future in as_completed(future_to_project):
                    server_name, project_dir = future_to_project[future]
                    processed += 1

                    try:
                        result = future.result()
                    except Exception as exc:
                        result = ProjectResult(
                            server_name=server_name,
                            project_path=path_to_text(project_dir),
                            tools=[],
                            raw_tool_count=0,
                            failures=[
                                make_failure(
                                    server_name,
                                    normalize_rel_path(project_dir, project_dir.parent),
                                    "project",
                                    exc,
                                )
                            ],
                            parsed_files=0,
                            skipped_files=0,
                            elapsed_ms=0,
                            summary=build_project_summary(
                                server_name=server_name,
                                project_dir=project_dir,
                                project_tools_name=args.project_tools_name,
                                parsed_files=0,
                                skipped_files=0,
                                failures=[
                                    make_failure(
                                        server_name,
                                        normalize_rel_path(project_dir, project_dir.parent),
                                        "project",
                                        exc,
                                    )
                                ],
                                raw_tools=[],
                                unique_tools=[],
                                elapsed_ms=0,
                            ),
                        )

                    if args.write_project_tools:
                        project_tools_failure = write_project_tools_file(
                            result.server_name,
                            project_dir,
                            args.project_tools_name,
                            result.tools,
                            args.include_location,
                        )
                        if project_tools_failure is not None:
                            result.failures.append(project_tools_failure)
                            result.summary["failure_count"] = len(result.failures)

                    if output_handle is not None:
                        write_jsonl(
                            output_handle,
                            public_tool_records(result.tools, args.include_location),
                        )
                        output_handle.flush()

                    if args.write_project_summary:
                        summary_failure = write_project_summary_file(
                            result.server_name,
                            project_dir,
                            args.project_summary_name,
                            result.summary,
                        )
                        if summary_failure is not None:
                            result.failures.append(summary_failure)
                            result.summary["failure_count"] = len(result.failures)

                    if failure_handle is not None and result.failures:
                        write_jsonl(failure_handle, result.failures)
                        failure_handle.flush()

                    scanned_summaries.append(result.summary)
                    total_tools += len(result.tools)
                    total_failures += len(result.failures)
                    total_skipped_files += result.skipped_files

                    if args.progress_every and (
                        processed % args.progress_every == 0 or processed == len(projects)
                    ):
                        print_progress(
                            processed,
                            len(projects),
                            total_tools,
                            total_failures,
                            total_skipped_files,
                        )

    global_summary = build_global_summary(
        all_projects=all_projects,
        scanned_summaries=scanned_summaries,
        resumed_summaries=resumed_summaries,
        resume_missing_project_summary_count=resume_missing_project_summary_count,
        args=args,
        elapsed_ms=int((time.perf_counter() - started_at) * 1000),
    )
    write_json_file(Path(args.global_summary), global_summary)

    print(
        (
            f"[redacted non-English text]: scanned_projects={processed}, resumed_projects={len(resumed_summaries)}, "
            f"tools={total_tools}, failures={total_failures}, "
            f"skipped_large_files={total_skipped_files}, global_summary={args.global_summary}"
        ),
        file=sys.stderr,
        flush=True,
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
