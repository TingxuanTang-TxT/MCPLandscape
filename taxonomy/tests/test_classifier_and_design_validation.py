import unittest

from mcp_taxonomy_platform.agent_shared import (
    complete_leaf_grounded_refinement_definition,
    single_axis_split_guidance,
    validate_atomic_category_names,
    validate_design,
    validate_dimension_progression,
    stabilize_designer_category_keys,
    validate_unmapped_domain_design,
)
from mcp_taxonomy_platform.classifier_agent import ClassifierAgent
from mcp_taxonomy_platform.leaf_interchangeability_validator_agent import (
    LeafInterchangeabilityValidatorAgent,
)


class FakeLLM:
    def json(self, system, payload, operation):
        self.operation = operation
        self.payload = payload
        if operation == "classifier":
            return {"assignments": [
                {"tool_id": "tool_0000", "category_key": "read", "confidence": 0.9},
                {"tool_id": "invented", "category_key": "read", "confidence": 1},
            ]}
        return {}


class AgentTests(unittest.TestCase):
    def test_leaf_validator_uses_opaque_ids_and_accepts_interchangeable_group(self):
        class LeafLLM:
            def json(self, system, payload, operation):
                self.system = system
                self.payload = payload
                self.operation = operation
                return {
                    "interchangeable": True,
                    "rationale": "Both tools retrieve one issue by identifier.",
                    "incompatible_pairs": [],
                    "suggested_dimension": None,
                }

        llm = LeafLLM()
        tools = [
            {"id": "secret-a", "function_signature": "get_issue(id: str)", "description": "Retrieve an issue."},
            {"id": "secret-b", "function_signature": "fetch_ticket(key: str)", "description": "Retrieve one issue."},
        ]
        result = LeafInterchangeabilityValidatorAgent(llm).validate(
            {"name": "Issue retrieval", "definition": "Retrieve one issue", "depth": 4},
            tools,
        )
        self.assertTrue(result["interchangeable"])
        self.assertEqual(llm.operation, "leaf_interchangeability_validator")
        self.assertNotIn("secret-a", str(llm.payload))
        self.assertIn("same core user goal", llm.system)

    def test_leaf_validator_rejects_unknown_pair_ids(self):
        class LeafLLM:
            def json(self, system, payload, operation):
                return {
                    "interchangeable": False,
                    "rationale": "The operations have different side effects.",
                    "incompatible_pairs": [{
                        "tool_id_a": "tool_0000",
                        "tool_id_b": "invented",
                        "difference": "read versus delete",
                    }],
                    "suggested_dimension": "Action semantics",
                }

        with self.assertRaisesRegex(ValueError, "unknown tool ID"):
            LeafInterchangeabilityValidatorAgent(LeafLLM()).validate(
                {"name": "Issue operations", "definition": "Issue tools", "depth": 3},
                [
                    {"id": "a", "function_signature": "get()", "description": "Read"},
                    {"id": "b", "function_signature": "delete()", "description": "Delete"},
                ],
            )

    def test_classifier_uses_opaque_ids_and_fills_missing(self):
        llm = FakeLLM()
        tools = [
            {"id": "private-a", "function_signature": "a()", "description": "Read a record"},
            {"id": "private-b", "function_signature": "b()", "description": "Write a record"},
        ]
        result = ClassifierAgent(llm).classify({"categories": []}, tools)
        self.assertEqual(result[0]["tool_id"], "private-a")
        self.assertEqual(result[1]["tool_id"], "private-b")
        self.assertIsNone(result[1]["category_key"])
        self.assertEqual(result[1]["reason"], "llm_output_missing")
        self.assertNotIn("private-a", str(llm.payload))

    def test_parent_reroute_includes_rejected_category(self):
        llm = FakeLLM()
        tools = [{"id": "private-a", "function_signature": "a()", "description": "Read"}]
        ClassifierAgent(llm).reclassify_parent(
            {"categories": []}, tools, {"private-a": "wrong_branch"}
        )
        self.assertEqual(llm.operation, "parent_reroute_classifier")
        self.assertEqual(llm.payload["tools"][0]["rejected_category"], "wrong_branch")

    def test_terminal_and_bounded_design_validation(self):
        validate_design({"terminal": True, "categories": []}, 15)
        category = {"name": "A", "definition": "A", "inclusion_criteria": "A", "exclusion_criteria": "not A"}
        design = {"categories": [
            {**category, "key": "a"},
            {**category, "key": "b", "name": "B"},
        ]}
        validate_design(design, 2)
        with self.assertRaises(ValueError):
            validate_design(design, 1)

    def test_generated_category_names_must_be_atomic(self):
        design = {"categories": [
            {"key": "retrieval", "name": "Information Retrieval"},
            {"key": "combined", "name": "Search and Retrieval"},
        ]}
        with self.assertRaisesRegex(ValueError, "atomic noun phrases"):
            validate_atomic_category_names(design)
        design["categories"][1]["name"] = "Search & Retrieval"
        with self.assertRaisesRegex(ValueError, "atomic noun phrases"):
            validate_atomic_category_names(design)
        design["categories"][1]["name"] = "Discovery"
        validate_atomic_category_names(design)

    def test_data_grounded_sandbox_brand_is_not_treated_as_composite(self):
        validate_atomic_category_names({"categories": [{
            "key": "sbox",
            "name": "S&box",
        }]})
        validate_atomic_category_names({"categories": [{
            "key": "sbox_ecosystem",
            "name": "S&box ecosystem",
        }]})
        with self.assertRaisesRegex(ValueError, "atomic noun phrases"):
            validate_atomic_category_names({"categories": [{
                "key": "search_retrieval",
                "name": "Search & Retrieval",
            }]})

    def test_established_ampersand_names_are_not_composite_categories(self):
        for index, name in enumerate((
            "D&D",
            "D&D 5e",
            "Dungeons & Dragons",
            "Dungeons and Dragons 5e",
            "R&D",
            "M&A",
        )):
            with self.subTest(name=name):
                validate_atomic_category_names({"categories": [{
                    "key": f"proper_{index}",
                    "name": name,
                }]})

        for name in ("Search & Retrieval", "Files & Storage", "Search and Retrieval"):
            with self.subTest(name=name):
                with self.assertRaisesRegex(ValueError, "atomic noun phrases"):
                    validate_atomic_category_names({"categories": [{
                        "key": "composite",
                        "name": name,
                    }]})

    def test_other_branch_requires_concrete_unmapped_domains(self):
        design = {
            "dimension_name": "Unmapped use domain",
            "categories": [{"name": "Agriculture"}, {"name": "Civic Services"}],
        }
        validate_unmapped_domain_design(design)
        design["categories"][1]["name"] = "Insufficient Information"
        with self.assertRaisesRegex(ValueError, "residual category"):
            validate_unmapped_domain_design(design)
        design["categories"][1]["name"] = "Civic Services"
        design["dimension_name"] = "Primary capability"
        design["dimension_definition"] = "Which functional capability does the tool expose?"
        with self.assertRaisesRegex(ValueError, "primary use-domain axis"):
            validate_unmapped_domain_design(design)

    def test_other_r1_domain_dimension_name_is_not_fixed(self):
        design = {
            "dimension_name": "Application field",
            "dimension_definition": "Which primary industry domain does the tool serve?",
            "categories": [
                {"name": "Agriculture"},
                {"name": "Civic Services"},
            ],
        }
        validate_unmapped_domain_design(design)

    def test_dimension_must_advance_one_clear_semantic_axis(self):
        ancestors = [{
            "dimension_name": "Primary capability",
            "dimension_definition": "The principal capability exposed by the tool.",
        }]
        clear = {
            "dimension_name": "Target entity",
            "dimension_definition": "Which concrete entity is acted upon within this capability?",
        }
        validate_dimension_progression(clear, ancestors)

        repeated = {**clear, "dimension_name": "Operational function"}
        with self.assertRaisesRegex(ValueError, "overlaps ancestor"):
            validate_dimension_progression(repeated, ancestors)

        composite = {**clear, "dimension_name": "Target or deliverable"}
        with self.assertRaisesRegex(ValueError, "one axis"):
            validate_dimension_progression(composite, ancestors)

        implicit_composite = {**clear, "dimension_name": "Platform scope"}
        with self.assertRaisesRegex(ValueError, "multiple semantic axes"):
            validate_dimension_progression(implicit_composite, ancestors)

        # A broad capability at an ancestor and a concrete action at the
        # current node are distinct, sequential taxonomy questions.
        action = {
            "dimension_name": "Action type",
            "dimension_definition": (
                "Which concrete action, such as reading or modifying, does the tool perform?"
            ),
        }
        validate_dimension_progression(action, ancestors)

        composite_leaf_suggestion = {
            **clear,
            "dimension_name": "Configuration operation and target entity",
        }
        with self.assertRaisesRegex(ValueError, "one axis"):
            validate_dimension_progression(composite_leaf_suggestion, ancestors)

        guidance = single_axis_split_guidance(
            "configuration operation and target entity", ancestors
        )
        self.assertIn("prefer 'Action type'", guidance)
        self.assertIn("Defer 'Target entity'", guidance)

        atomic_guidance = single_axis_split_guidance("Content format", [{
            "dimension_name": "Payload preparation",
        }])
        self.assertIn("Use 'Content format'", atomic_guidance)
        self.assertIn("'Payload preparation'", atomic_guidance)
        self.assertIn("name each related ancestor verbatim", atomic_guidance)
        self.assertNotIn("composite suggestion", atomic_guidance)

        deep_entity_guidance = single_axis_split_guidance("Design artifact", [
            {"dimension_name": "Target entity"},
            {"dimension_name": "Artifact kind"},
        ])
        self.assertIn("'Target entity'", deep_entity_guidance)
        self.assertIn("'Artifact kind'", deep_entity_guidance)
        self.assertIn("materially finer-grained", deep_entity_guidance)

    def test_result_deliverable_can_be_followed_by_target_resource_type(self):
        ancestors = [{
            "dimension_name": "Help deliverable",
            "dimension_definition": (
                "The immediate form of result returned by one help-tool invocation."
            ),
        }]
        resource_type = {
            "dimension_name": "Resource type",
            "dimension_definition": (
                "Which kind of help resource, such as a topic, page, or wiki, is enumerated?"
            ),
        }
        validate_dimension_progression(resource_type, ancestors)

    def test_explicit_same_family_refinement_is_allowed_but_rename_is_not(self):
        ancestors = [{
            "dimension_name": "Payload preparation",
            "dimension_definition": "How clipboard content is prepared for writing.",
        }]
        content_format = {
            "dimension_name": "Content format",
            "dimension_definition": (
                "Which representation does the direct payload support? This differs "
                "from Payload preparation, which distinguishes direct input from "
                "serialization rather than plain text from HTML."
            ),
        }
        validate_dimension_progression(content_format, ancestors)

        unexplained = {
            "dimension_name": "Result format",
            "dimension_definition": (
                "Which output representation is returned by the operation to its caller?"
            ),
        }
        with self.assertRaisesRegex(ValueError, "same-family refinement"):
            validate_dimension_progression(unexplained, [{
                "dimension_name": "Response form",
                "dimension_definition": "The form of the returned response.",
            }])

    def test_leaf_evidence_completes_missing_ancestor_contrast_without_new_axis(self):
        ancestors = [
            {"dimension_name": "Target entity"},
            {"dimension_name": "Definition subject"},
        ]
        design = {
            "terminal": False,
            "dimension_name": "Object taxonomy level",
            "dimension_definition": "Which object classification level is listed?",
            "categories": [
                {"name": "Object Family"},
                {"name": "Object Type"},
            ],
        }
        complete_leaf_grounded_refinement_definition(
            design,
            ancestors,
            {
                "interchangeable": False,
                "suggested_dimension": "Object taxonomy level",
            },
        )
        self.assertEqual(design["dimension_name"], "Object taxonomy level")
        self.assertIn("'Target entity'", design["dimension_definition"])
        self.assertIn("'Definition subject'", design["dimension_definition"])
        self.assertIn("'Object Family'", design["dimension_definition"])
        validate_dimension_progression(design, ancestors)

        without_leaf_evidence = {
            **design,
            "dimension_definition": "Which object classification level is listed?",
        }
        complete_leaf_grounded_refinement_definition(
            without_leaf_evidence, ancestors, None
        )
        with self.assertRaisesRegex(ValueError, "same-family refinement"):
            validate_dimension_progression(without_leaf_evidence, ancestors)

        exact_repeat = {
            **design,
            "dimension_name": "Target entity",
            "dimension_definition": "Which target entity is listed?",
        }
        complete_leaf_grounded_refinement_definition(
            exact_repeat, ancestors, {"interchangeable": False}
        )
        with self.assertRaisesRegex(ValueError, "repeats ancestor"):
            validate_dimension_progression(exact_repeat, ancestors)

    def test_designer_keys_are_derived_from_category_names(self):
        design = {"categories": [
            {"key": "", "name": "Civic Services"},
            {"key": "duplicate", "name": "Agriculture"},
            {"key": "duplicate", "name": "Marine Science"},
        ]}
        stabilize_designer_category_keys(design)
        self.assertEqual(
            [category["key"] for category in design["categories"]],
            ["civic_services", "agriculture", "marine_science"],
        )


if __name__ == "__main__":
    unittest.main()
