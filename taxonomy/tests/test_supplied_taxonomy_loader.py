import json
import tempfile
import unittest
from pathlib import Path

from mcp_taxonomy_platform.supplied_taxonomy_loader import (
    load_supplied_taxonomy,
    node_design,
)


class SuppliedTaxonomyLoaderTests(unittest.TestCase):
    def _write(self, document: dict) -> Path:
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        path = Path(directory.name) / "taxonomy.json"
        path.write_text(json.dumps(document), encoding="utf-8")
        return path

    def test_loads_exported_tree_and_synthesizes_frozen_design(self):
        path = self._write({
            "name": "sample",
            "semantic_ranks": [{"rank": "R0", "name": "Domain"}],
            "root": {
                "category_key": "root",
                "name": "MCP Tools",
                "definition": "All tools",
                "splitting_dimension": "Primary domain",
                "dimension_definition": "The main domain served by the tool.",
                "children": [
                    {"category_key": "search", "name": "Search", "definition": "Find records", "children": []},
                    {"category_key": "write", "name": "Write", "definition": "Create records", "children": []},
                ],
            },
        })

        value = load_supplied_taxonomy(path)
        design = node_design(value["root"], value["source"])

        self.assertEqual(value["name"], "sample")
        self.assertEqual([item["key"] for item in design["categories"]], ["search", "write"])
        self.assertTrue(design["classifier_only"])

    def test_rejects_unary_internal_branch(self):
        path = self._write({
            "name": "Root",
            "definition": "All tools",
            "splitting_dimension": "Domain",
            "dimension_definition": "Domain split",
            "children": [{"name": "Only", "definition": "Only child"}],
        })
        with self.assertRaisesRegex(ValueError, "only one child"):
            load_supplied_taxonomy(path)

    def test_rejects_duplicate_sibling_keys(self):
        path = self._write({
            "name": "Root",
            "definition": "All tools",
            "splitting_dimension": "Domain",
            "dimension_definition": "Domain split",
            "children": [
                {"key": "same", "name": "First", "definition": "First tools"},
                {"key": "same", "name": "Second", "definition": "Second tools"},
            ],
        })
        with self.assertRaisesRegex(ValueError, "Duplicate sibling"):
            load_supplied_taxonomy(path)


if __name__ == "__main__":
    unittest.main()
