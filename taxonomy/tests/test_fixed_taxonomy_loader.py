import unittest
from pathlib import Path

from mcp_taxonomy_platform.fixed_taxonomy_loader import load_fixed_taxonomy


PROJECT_ROOT = Path(__file__).resolve().parents[1]


class FixedTaxonomyTests(unittest.TestCase):
    def test_markdown_defines_two_complete_fixed_ranks(self):
        taxonomy = load_fixed_taxonomy(PROJECT_ROOT / "mcp_server_two_layer_taxonomy.md")

        self.assertEqual([rank["rank"] for rank in taxonomy["ranks"]], ["R0", "R1"])
        self.assertEqual(len(taxonomy["root_design"]["categories"]), 15)
        self.assertEqual(sum(
            len(design["categories"]) for design in taxonomy["layer_two_designs"].values()
        ), 71)
        self.assertEqual(set(taxonomy["layer_two_designs"]) | set(taxonomy["dynamic_layer_two_parents"]), {
            category["key"] for category in taxonomy["root_design"]["categories"]
        })
        self.assertEqual(taxonomy["dynamic_layer_two_parents"], ["other"])

    def test_expected_fixed_categories_are_present(self):
        taxonomy = load_fixed_taxonomy(PROJECT_ROOT / "mcp_server_two_layer_taxonomy.md")
        layer_one = {category["name"]: category for category in taxonomy["root_design"]["categories"]}

        self.assertIn("Software Development", layer_one)
        software_key = layer_one["Software Development"]["key"]
        software_children = {
            category["name"] for category in taxonomy["layer_two_designs"][software_key]["categories"]
        }
        self.assertEqual(software_children, {
            "Code Authoring",
            "Code Analysis",
            "Quality Assurance",
            "Runtime Diagnostics",
            "Release Engineering",
            "Development Automation",
        })
        self.assertNotIn("other", taxonomy["layer_two_designs"])


if __name__ == "__main__":
    unittest.main()
