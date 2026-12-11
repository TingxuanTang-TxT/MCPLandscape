import unittest

from mcp_taxonomy_platform.fixed_r1_refinement_policy import validate_fixed_r1_refinement


def design():
    return {
        "dimension_name": "Specific functional capability",
        "dimension_definition": "The concrete operation performed.",
        "rationale": "fixed",
        "terminal": False,
        "fixed_rank": "R1",
        "fixed_source": "test.md",
        "categories": [
            {
                "key": "search",
                "name": "Search",
                "definition": "Find records.",
                "inclusion_criteria": "Search operations.",
                "exclusion_criteria": "Not browsing.",
            },
            {
                "key": "browse",
                "name": "Browse",
                "definition": "Navigate pages.",
                "inclusion_criteria": "Browser operations.",
                "exclusion_criteria": "Not search-only.",
            },
        ],
    }


class FixedR1RefinementPolicyTests(unittest.TestCase):
    def test_allows_definition_changes_and_new_categories(self):
        current = design()
        candidate = design()
        candidate["categories"][0]["definition"] = "Find matching records in a corpus."
        candidate["categories"].append({
            "key": "scrape",
            "name": "Scrape",
            "definition": "Extract page content.",
            "inclusion_criteria": "Page extraction operations.",
            "exclusion_criteria": "Not interactive browsing.",
        })

        revised = validate_fixed_r1_refinement(current, candidate)

        self.assertEqual(revised["dimension_name"], current["dimension_name"])
        self.assertEqual(revised["categories"][0]["definition"], "Find matching records in a corpus.")
        self.assertEqual([item["key"] for item in revised["categories"]], ["search", "browse", "scrape"])

    def test_rejects_dimension_changes(self):
        current = design()
        candidate = design()
        candidate["dimension_name"] = "Different dimension"
        with self.assertRaisesRegex(ValueError, "cannot change dimension_name"):
            validate_fixed_r1_refinement(current, candidate)

    def test_rejects_removing_or_renaming_existing_categories(self):
        current = design()
        removed = design()
        removed["categories"] = removed["categories"][:1]
        with self.assertRaisesRegex(ValueError, "cannot remove category"):
            validate_fixed_r1_refinement(current, removed)

        renamed = design()
        renamed["categories"][0]["name"] = "Record Search"
        with self.assertRaisesRegex(ValueError, "cannot rename category"):
            validate_fixed_r1_refinement(current, renamed)

    def test_atomic_name_rule_applies_only_to_new_fixed_r1_categories(self):
        current = design()
        current["categories"][0]["name"] = "Search and Retrieval"
        candidate = design()
        candidate["categories"][0]["name"] = "Search and Retrieval"
        candidate["categories"].append({
            "key": "combined",
            "name": "Scraping & Extraction",
            "definition": "Extract content.",
            "inclusion_criteria": "Content extraction operations.",
            "exclusion_criteria": "Not interactive browsing.",
        })
        with self.assertRaisesRegex(ValueError, "atomic noun phrases"):
            validate_fixed_r1_refinement(current, candidate)


if __name__ == "__main__":
    unittest.main()
