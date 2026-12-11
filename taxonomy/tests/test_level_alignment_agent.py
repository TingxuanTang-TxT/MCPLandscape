import unittest

from mcp_taxonomy_platform.level_alignment_agent import (
    compact_alignment_dimensions,
    validate_alignment,
)


class LevelAlignmentValidationTests(unittest.TestCase):
    def setUp(self):
        self.fixed = [
            {"rank": "R0", "name": "Primary use domain"},
            {"rank": "R1", "name": "Primary capability"},
        ]
        self.dimensions = [
            {"splitting_dimension": "Target entity"},
            {"splitting_dimension": "Result form"},
        ]
        self.valid = {
            "ranks": [
                {
                    "rank": "R2",
                    "name": "Target entity",
                    "definition": "Which concrete entity is acted upon by the tool?",
                },
                {
                    "rank": "R3",
                    "name": "Result form",
                    "definition": "What form does the tool return after completing the action?",
                },
            ],
            "dimension_mapping": [
                {"dimension_name": "Target entity", "rank": "R2"},
                {"dimension_name": "Result form", "rank": "R3"},
            ],
        }

    def test_clear_distinct_global_ranks_are_valid(self):
        validate_alignment(self.valid, self.dimensions, self.fixed)

    def test_global_rank_cannot_repeat_fixed_capability_axis(self):
        invalid = {**self.valid, "ranks": [
            {
                "rank": "R2",
                "name": "Operational function",
                "definition": "Which operation is performed within the current branch?",
            },
            self.valid["ranks"][1],
        ]}
        with self.assertRaisesRegex(ValueError, "repeats semantic axis"):
            validate_alignment(invalid, self.dimensions, self.fixed)

    def test_every_observed_dimension_is_mapped_once(self):
        invalid = {**self.valid, "dimension_mapping": [
            *self.valid["dimension_mapping"],
            {"dimension_name": "Target entity", "rank": "R2"},
        ]}
        with self.assertRaisesRegex(ValueError, "exactly once"):
            validate_alignment(invalid, self.dimensions, self.fixed)

    def test_dynamic_ranks_cannot_restart_at_r0(self):
        invalid = {**self.valid, "ranks": [
            {**self.valid["ranks"][0], "rank": "R0"},
            {**self.valid["ranks"][1], "rank": "R1"},
        ]}
        with self.assertRaisesRegex(ValueError, "contiguous from R2"):
            validate_alignment(invalid, self.dimensions, self.fixed)

    def test_compaction_aggregates_variants_and_stratifies_depths(self):
        rows = [
            {"splitting_dimension": "Target entity", "dimension_definition": "short", "depth": 2, "occurrences": 8},
            {"splitting_dimension": " target   entity ", "dimension_definition": "the more common definition", "depth": 3, "occurrences": 10},
            {"splitting_dimension": "Result form", "dimension_definition": "result definition", "depth": 4, "occurrences": 4},
            {"splitting_dimension": "Platform binding", "dimension_definition": "platform definition", "depth": 5, "occurrences": 2},
        ]
        compact = compact_alignment_dimensions(rows, maximum=3)
        self.assertEqual(len(compact), 3)
        target = next(item for item in compact if item["splitting_dimension"].casefold() == "target entity")
        self.assertEqual(target["occurrences"], 18)
        self.assertEqual(target["min_depth"], 2)
        self.assertEqual(target["max_depth"], 3)
        self.assertEqual(target["dimension_definition"], "the more common definition")


if __name__ == "__main__":
    unittest.main()
