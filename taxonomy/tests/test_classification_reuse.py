import json
import tempfile
import unittest
from pathlib import Path

from mcp_taxonomy_platform.classification_reuse import (
    SEED_RECORD_TYPE,
    SEED_SCHEMA_VERSION,
    iter_seed_assignments,
    read_seed_metadata,
    taxonomy_fingerprint,
)
from mcp_taxonomy_platform.bfs_orchestration_engine import _restore_reusable_assignments


class _Rows:
    def __init__(self, rows):
        self._rows = rows

    def fetchall(self):
        return self._rows


class _Cursor:
    def __init__(self, connection):
        self.connection = connection

    def __enter__(self):
        return self

    def __exit__(self, *_args):
        return False

    def executemany(self, query, rows):
        self.connection.insert_query = query
        self.connection.inserted.extend(rows)


class _Connection:
    def __init__(self):
        self.insert_query = ""
        self.inserted = []

    def execute(self, _query, params):
        available = {"tool-1": "hash-1", "changed": "new-hash"}
        return _Rows([
            {"id": tool_id, "content_hash": available[tool_id]}
            for tool_id in params[1] if tool_id in available
        ])

    def cursor(self):
        return _Cursor(self)


class ClassificationReuseTests(unittest.TestCase):
    def _tree(self):
        return {
            "category_key": "root",
            "name": "MCP Tools",
            "definition": "All tools",
            "splitting_dimension": "Domain",
            "dimension_definition": "Primary use domain",
            "children": [
                {"category_key": "search", "name": "Search", "definition": "Find records", "children": []},
                {"category_key": "write", "name": "Write", "definition": "Create records", "children": []},
            ],
        }

    def test_fingerprint_ignores_runtime_fields_and_child_order(self):
        first = self._tree()
        second = self._tree()
        second["id"] = "new-run-id"
        second["tool_count"] = 999
        second["children"].reverse()
        for child in second["children"]:
            child["status"] = "terminal"
        self.assertEqual(taxonomy_fingerprint(first), taxonomy_fingerprint(second))

    def test_fingerprint_changes_when_definition_changes(self):
        first = self._tree()
        second = self._tree()
        second["children"][0]["definition"] = "Different boundary"
        self.assertNotEqual(taxonomy_fingerprint(first), taxonomy_fingerprint(second))

    def test_reads_metadata_and_assignment_records(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "reusable_assignments.jsonl"
            records = [
                {
                    "record_type": SEED_RECORD_TYPE,
                    "schema_version": SEED_SCHEMA_VERSION,
                    "taxonomy_fingerprint": "abc",
                    "source_version_status": "completed",
                },
                {
                    "record_type": "assignment",
                    "tool_id": "tool-1",
                    "content_hash": "hash-1",
                    "category_path": ["root", "search"],
                },
            ]
            path.write_text("".join(json.dumps(item) + "\n" for item in records), encoding="utf-8")
            self.assertEqual(read_seed_metadata(path)["taxonomy_fingerprint"], "abc")
            self.assertEqual(list(iter_seed_assignments(path))[0][1]["tool_id"], "tool-1")

    def test_restores_only_exact_content_to_a_complete_leaf_path(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "reusable_assignments.jsonl"
            records = [
                {"record_type": SEED_RECORD_TYPE, "schema_version": SEED_SCHEMA_VERSION,
                 "taxonomy_fingerprint": "abc", "source_version_status": "completed"},
                {"record_type": "assignment", "tool_id": "tool-1", "content_hash": "hash-1",
                 "category_path": ["root", "search", "code"]},
                {"record_type": "assignment", "tool_id": "changed", "content_hash": "old-hash",
                 "category_path": ["root", "search", "code"]},
                {"record_type": "assignment", "tool_id": "missing", "content_hash": "hash-3",
                 "category_path": ["root", "search", "code"]},
            ]
            path.write_text("".join(json.dumps(item) + "\n" for item in records), encoding="utf-8")
            connection = _Connection()
            result = _restore_reusable_assignments(
                connection,
                "version-1",
                "root-id",
                str(path),
                {
                    ("root",): "root-id",
                    ("root", "search"): "search-id",
                    ("root", "search", "code"): "code-id",
                },
                {("root", "search", "code")},
            )

            self.assertEqual(result["seed_records"], 3)
            self.assertEqual(result["reused_tools"], 1)
            self.assertEqual(result["rejected_seed_records"], 2)
            self.assertEqual(len(connection.inserted), 2)
            self.assertEqual(connection.inserted[0][1:4], ("root-id", "tool-1", "search"))
            self.assertEqual(connection.inserted[1][1:4], ("search-id", "tool-1", "code"))


if __name__ == "__main__":
    unittest.main()
