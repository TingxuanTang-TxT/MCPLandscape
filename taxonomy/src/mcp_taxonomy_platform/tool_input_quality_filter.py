from __future__ import annotations

import re
import unicodedata


PLACEHOLDER_DESCRIPTIONS = {
    "a",
    "b",
    "description",
    "n/a",
    "no description",
    "none",
    "placeholder",
    "sample tool",
    "tbd",
    "test tool",
    "todo",
    "tool a",
    "tool b",
}

GENERIC_DESCRIPTION_PATTERNS = (
    re.compile(r"^(?:a\s+)?(?:test|demo|sample|example|dummy|free|probe|broken|global|public)\s+tool$"),
    re.compile(r"^tool\s*\d+$"),
    re.compile(r"^(?:tool|function|method)(?:_fn)?\.(?:__doc__|description)$"),
    re.compile(r"^brief description of what this tool does\b"),
)

GENERIC_TOKENS = {
    "a", "an", "and", "any", "arg", "args", "async", "await", "bool", "boolean",
    "call", "calltoolresult", "cmd", "def", "desc", "description", "dict", "event",
    "fn", "func", "function", "global", "handler", "input", "inputs", "int", "integer",
    "get", "json", "kwargs", "list", "mcp", "mcperror", "method", "name", "none", "object",
    "opt", "option", "options", "output", "parameter", "parameters", "placeholder", "private",
    "public", "request", "response", "result", "return", "returns", "run", "sample", "self",
    "set", "str", "string", "test", "the", "tool", "tools", "type", "value", "void",
}


def _normalized(value: str | None) -> str:
    return re.sub(r"\s+", " ", unicodedata.normalize("NFKC", str(value or ""))).strip().casefold()


def _bad_encoding(value: str) -> bool:
    compact = "".join(character for character in value if not character.isspace())
    if not compact:
        return False
    damaged = compact.count("\ufffd") + compact.count("�")
    return damaged >= 2 or damaged / len(compact) >= 0.15


def _tokens(value: str) -> list[str]:
    # Split snake_case and camelCase while retaining words from non-Latin scripts.
    value = re.sub(r"([a-z0-9])([A-Z])", r"\1 \2", value)
    value = value.replace("_", " ")
    return [token.casefold() for token in re.findall(r"[^\W_]+", value, flags=re.UNICODE)]


def _has_distinctive_semantics(value: str) -> bool:
    if not value or _bad_encoding(value):
        return False
    for token in _tokens(value):
        if token.isdigit() or token in GENERIC_TOKENS:
            continue
        # Two CJK characters can express a complete operation (for example, “[redacted non-English text]”).
        if len(token) >= 3 or len(re.findall(r"[\u3400-\u9fff\u3040-\u30ff\uac00-\ud7af]", token)) >= 2:
            return True
    return False


def description_has_semantics(description: str | None) -> bool:
    value = _normalized(description)
    if not value or value in PLACEHOLDER_DESCRIPTIONS:
        return False
    if any(pattern.fullmatch(value) or pattern.match(value) for pattern in GENERIC_DESCRIPTION_PATTERNS):
        return False
    return _has_distinctive_semantics(value)


def signature_has_semantics(signature: str | None) -> bool:
    value = _normalized(signature)
    if not value or value in {"()", "async ()", "async()", "def ()", "fn ()"}:
        return False
    return _has_distinctive_semantics(value)


def semantic_quality_reason(function_signature: str | None, description: str | None) -> str | None:
    """Return an exclusion reason, or None when either required field carries real semantics."""
    signature = str(function_signature or "").strip()
    description = str(description or "").strip()
    if not signature and not description:
        return "missing_signature_and_description"
    if not signature:
        return "missing_signature"
    if not description:
        return "missing_description"
    if not signature_has_semantics(signature) and not description_has_semantics(description):
        return "insufficient_semantic_information"
    return None
