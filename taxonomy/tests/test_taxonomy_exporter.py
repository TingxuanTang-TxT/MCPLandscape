import unittest
import json
import tempfile
from pathlib import Path

from mcp_taxonomy_platform.taxonomy_exporter import (
    _write_leaf_tool_samples,
    resolve_version,
)


class _Result:
    def __init__(self, row):
        self.row = row

    def fetchone(self):
        return self.row


class TaxonomyExporterTests(unittest.TestCase):
    def test_human_readable_run_name_is_not_cast_to_uuid(self):
        class Connection:
            def __init__(self):
                self.queries = []

            def execute(self, query, params=None):
                self.queries.append((query, params))
                return _Result({"name": "test-python"})

        connection = Connection()
        self.assertEqual(resolve_version(connection, "test-python")["name"], "test-python")
        self.assertEqual(len(connection.queries), 1)
        self.assertIn("WHERE name=%s", connection.queries[0][0])

    def test_leaf_samples_are_bounded_and_exclude_non_leaf_nodes(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            taxonomy = {
                "version_id": "version-1",
                "root": {
                    "id": "root", "children": [
                        {"id": "leaf-a", "children": []},
                        {"id": "branch", "children": [
                            {"id": "leaf-b", "children": []},
                        ]},
                    ],
                },
            }
            (root / "taxonomy.json").write_text(json.dumps(taxonomy), encoding="utf-8")
            rows = [
                {"tool_id": f"tool-{index}", "tool_name": f"Tool {index}",
                 "leaf_node_id": "leaf-a"}
                for index in range(12)
            ] + [{"tool_id": "tool-b", "tool_name": "Tool B", "leaf_node_id": "leaf-b"}]
            (root / "assignments.jsonl").write_text(
                "".join(json.dumps(row) + "\n" for row in rows), encoding="utf-8"
            )

            _write_leaf_tool_samples(
                root / "assignments.jsonl", root / "taxonomy.json",
                root / "samples.json", sample_size=10,
            )
            value = json.loads((root / "samples.json").read_text(encoding="utf-8"))
            self.assertEqual(len(value["nodes"]["leaf-a"]), 10)
            self.assertEqual(len(value["nodes"]["leaf-b"]), 1)
            self.assertNotIn("branch", value["nodes"])


if __name__ == "__main__":
    unittest.main()
