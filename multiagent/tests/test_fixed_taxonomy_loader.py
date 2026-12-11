import json
import unittest
from pathlib import Path

from mcp_taxonomy_platform.fixed_taxonomy_loader import load_fixed_taxonomy


TAXONOMY_DIR = Path(__file__).resolve().parents[2] / "taxonomy"


class FixedTaxonomyTests(unittest.TestCase):
    def setUp(self):
        self.seed = load_fixed_taxonomy(TAXONOMY_DIR / "mcp_server_two_layer_taxonomy.md")

    def test_seed_matches_first_two_layers_of_release(self):
        with (TAXONOMY_DIR / "taxonomy.json").open(encoding="utf-8") as handle:
            root = json.load(handle)["root"]
        released = {
            domain["name"]: {category["name"] for category in domain["children"]}
            for domain in root["children"]
        }
        seed = {
            domain["name"]: {
                category["name"]
                for category in self.seed["layer_two_designs"].get(domain["key"], {}).get("categories", [])
            }
            for domain in self.seed["root_design"]["categories"]
        }
        self.assertEqual(seed, released)
        self.assertEqual([rank["rank"] for rank in self.seed["ranks"]], ["R0", "R1"])

    def test_other_is_available_for_dynamic_splitting(self):
        self.assertEqual(self.seed["dynamic_layer_two_parents"], ["other"])
        root_keys = {domain["key"] for domain in self.seed["root_design"]["categories"]}
        self.assertIn("other", root_keys)


if __name__ == "__main__":
    unittest.main()
