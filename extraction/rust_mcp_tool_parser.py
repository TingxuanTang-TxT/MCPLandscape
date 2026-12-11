# -*- coding: utf-8 -*-
"""
Rust MCP Tool [redacted non-English text] AST [redacted non-English text]。

[redacted non-English text]：
  [redacted non-English text] rust_mcp_tool_parser_native Rust crate [redacted non-English text]，
  [redacted non-English text] syn [redacted non-English text] Rust MCP Server [redacted non-English text] AST [redacted non-English text]，[redacted non-English text] MCP Tool，[redacted non-English text]：
  server_name、tool_name、description、signature、return。

[redacted non-English text]：
  1. Python 3.10+。
  2. Rust stable toolchain，[redacted non-English text] cargo、rustc。
  3. [redacted non-English text] rust_mcp_tool_parser_native/Cargo.toml。
  4. [redacted non-English text] MCP Server [redacted non-English text]。[redacted non-English text]。

[redacted non-English text]：
  python G:\\rust_mcp_tool_parser.py --check-deps
  python G:\\rust_mcp_tool_parser.py --project-dir G:\\servers\\demo
  python G:\\rust_mcp_tool_parser.py --project-dir G:\\servers\\demo --include-tests
  python G:\\rust_mcp_tool_parser.py --project-dir G:\\servers\\demo \
      --max-file-size-mb 2 --max-rust-files-per-project 300

[redacted non-English text]：
  --check-deps                    [redacted non-English text] syn [redacted non-English text]。
  --project-dir PATH              [redacted non-English text] Rust MCP Server [redacted non-English text]。
  --max-file-size-mb N            [redacted non-English text] N MB [redacted non-English text] .rs [redacted non-English text]，[redacted non-English text] 2。
  --max-rust-files-per-project N  [redacted non-English text] N [redacted non-English text] .rs [redacted non-English text]，[redacted non-English text] 300；0 [redacted non-English text]。
  --include-tests                 [redacted non-English text] tests、*_test.rs、tests.rs；[redacted non-English text]。

[redacted non-English text]：
  stdout [redacted non-English text] UTF-8 JSON。[redacted non-English text] Rust syn，[redacted non-English text]，
  [redacted non-English text] errors="replace"，[redacted non-English text]。
"""

from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
import threading
from pathlib import Path
from typing import Any, Dict


PARSER_BACKEND = "syn_native"
NATIVE_PROJECT_DIR = Path(__file__).resolve().with_name("rust_mcp_tool_parser_native")
NATIVE_MANIFEST = NATIVE_PROJECT_DIR / "Cargo.toml"
NATIVE_BINARY = NATIVE_PROJECT_DIR / "target" / "release" / "rust_mcp_tool_parser_native.exe"
BUILD_LOCK = threading.Lock()


def native_binary_path() -> Path:
    configured = os.environ.get("RUST_MCP_TOOL_PARSER_BIN")
    return Path(configured).expanduser().resolve() if configured else NATIVE_BINARY


def cargo_environment() -> Dict[str, str]:
    environment = os.environ.copy()
    environment.setdefault("RUSTUP_HOME", str(Path.home() / ".rustup"))
    environment.setdefault("CARGO_HOME", str(Path.home() / ".cargo"))
    return environment


def ensure_native_binary() -> Path:
    binary = native_binary_path()
    if binary.is_file():
        return binary
    if not NATIVE_MANIFEST.is_file():
        raise RuntimeError(f"[redacted non-English text] Rust parser manifest: {NATIVE_MANIFEST}")

    with BUILD_LOCK:
        if binary.is_file():
            return binary
        cargo = "cargo.exe" if os.name == "nt" else "cargo"
        command = [
            cargo,
            "build",
            "--release",
            "--manifest-path",
            str(NATIVE_MANIFEST),
        ]
        try:
            completed = subprocess.run(
                command,
                capture_output=True,
                env=cargo_environment(),
                timeout=900,
                check=False,
            )
        except OSError as exc:
            raise RuntimeError(
                "[redacted non-English text] cargo。[redacted non-English text] Rust stable toolchain [redacted non-English text] cargo [redacted non-English text] PATH [redacted non-English text]"
            ) from exc
        if completed.returncode != 0:
            stderr = completed.stderr.decode("utf-8", "replace").strip()
            stdout = completed.stdout.decode("utf-8", "replace").strip()
            detail = stderr or stdout or f"cargo exited with code {completed.returncode}"
            raise RuntimeError(f"[redacted non-English text] Rust parser [redacted non-English text]: {detail[:4000]}")
        if not binary.is_file():
            raise RuntimeError(f"cargo [redacted non-English text] parser binary: {binary}")
    return binary


def run_native(arguments: list[str]) -> bytes:
    binary = ensure_native_binary()
    try:
        completed = subprocess.run(
            [str(binary), *arguments],
            capture_output=True,
            check=False,
        )
    except OSError as exc:
        raise RuntimeError(f"[redacted non-English text] Rust parser: {binary}") from exc
    if completed.returncode != 0:
        stderr = completed.stderr.decode("utf-8", "replace").strip()
        stdout = completed.stdout.decode("utf-8", "replace").strip()
        detail = stderr or stdout or f"parser exited with code {completed.returncode}"
        raise RuntimeError(detail[:4000])
    return completed.stdout


def check_dependencies() -> Dict[str, Any]:
    try:
        output = run_native(["--check-deps"])
        result = json.loads(output.decode("utf-8", "strict"))
    except (RuntimeError, UnicodeDecodeError, json.JSONDecodeError) as exc:
        return {"ok": False, "parser": PARSER_BACKEND, "error": str(exc)}
    if not isinstance(result, dict):
        return {"ok": False, "parser": PARSER_BACKEND, "error": "native parser returned non-object"}
    result.setdefault("parser", PARSER_BACKEND)
    result["binary"] = str(native_binary_path())
    return result


def analyze_project(
    project_dir: str,
    max_file_size_mb: float = 2.0,
    include_tests: bool = False,
    max_rust_files_per_project: int = 300,
) -> Dict[str, Any]:
    arguments = [
        "--project-dir",
        str(Path(project_dir).resolve()),
        "--max-file-size-mb",
        str(max_file_size_mb),
        "--max-rust-files-per-project",
        str(max_rust_files_per_project),
    ]
    if include_tests:
        arguments.append("--include-tests")
    output = run_native(arguments)
    try:
        result = json.loads(output.decode("utf-8", "strict"))
    except UnicodeDecodeError as exc:
        raise RuntimeError(f"native parser stdout [redacted non-English text] UTF-8: {exc}") from exc
    except json.JSONDecodeError as exc:
        sample = output[:1000].decode("utf-8", "replace")
        raise RuntimeError(f"native parser [redacted non-English text] JSON: {exc}; stdout prefix={sample!r}") from exc
    if not isinstance(result, dict):
        raise RuntimeError("native Rust parser returned non-dict result")
    return result


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="[redacted non-English text] syn AST [redacted non-English text] Rust MCP Server Tool。")
    parser.add_argument("--check-deps", action="store_true", help="[redacted non-English text] Rust parser。")
    parser.add_argument("--project-dir", help="[redacted non-English text] Rust MCP Server [redacted non-English text]。")
    parser.add_argument("--max-file-size-mb", type=float, default=2.0, help="[redacted non-English text] N MB [redacted non-English text] .rs [redacted non-English text]，[redacted non-English text] 2。")
    parser.add_argument(
        "--max-rust-files-per-project",
        type=int,
        default=300,
        help="[redacted non-English text] .rs [redacted non-English text]，[redacted non-English text] 300；0 [redacted non-English text]。",
    )
    parser.add_argument("--include-tests", action="store_true", help="[redacted non-English text] tests、*_test.rs、tests.rs。")
    return parser.parse_args()


def configure_utf8_streams() -> None:
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8", errors="strict")


def main() -> int:
    args = parse_args()
    configure_utf8_streams()
    if args.check_deps:
        result = check_dependencies()
        print(json.dumps(result, ensure_ascii=False, separators=(",", ":")))
        return 0 if result.get("ok") else 1
    if not args.project_dir:
        raise SystemExit("[redacted non-English text] --check-deps [redacted non-English text]，--project-dir [redacted non-English text]。")
    if args.max_file_size_mb <= 0:
        raise SystemExit("--max-file-size-mb [redacted non-English text] 0。")
    if args.max_rust_files_per_project < 0:
        raise SystemExit("--max-rust-files-per-project [redacted non-English text] 0。")
    print(
        json.dumps(
            analyze_project(
                args.project_dir,
                max_file_size_mb=args.max_file_size_mb,
                include_tests=args.include_tests,
                max_rust_files_per_project=args.max_rust_files_per_project,
            ),
            ensure_ascii=False,
            separators=(",", ":"),
        )
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
