from pathlib import Path
import tempfile
import unittest

from mcp_taxonomy_platform.dataset_ingestion import _postgres_json, normalize, validate_input_stability
from mcp_taxonomy_platform.tool_input_quality_filter import semantic_quality_reason


class DatasetIngestionTests(unittest.TestCase):
    def test_missing_signature_is_not_synthesized_from_name_or_schema(self):
        _tool_id, _name, signature, _description, _server, _marketplace = normalize({
            "name": "search_records",
            "description": "Search records by query.",
            "input_schema": {"type": "object"},
        }, None, 1)
        self.assertEqual(signature, "")
        self.assertEqual(semantic_quality_reason(signature, "Search records by query."), "missing_signature")

    def test_both_required_fields_must_be_present(self):
        self.assertEqual(semantic_quality_reason("", ""), "missing_signature_and_description")
        self.assertEqual(semantic_quality_reason("search(query: str)", ""), "missing_description")
        self.assertEqual(semantic_quality_reason("", "Search records"), "missing_signature")

    def test_joint_semantic_gate_filters_placeholders_but_keeps_informative_signature(self):
        self.assertEqual(
            semantic_quality_reason("async ()", "A test tool"),
            "insufficient_semantic_information",
        )
        self.assertIsNone(
            semantic_quality_reason(
                "async def duplicate_object(object_name: str, new_name: str)",
                "description",
            )
        )

    def test_non_latin_description_can_supply_semantics(self):
        self.assertIsNone(semantic_quality_reason("async (opt)", "[redacted non-English text]"))

    def test_nul_bytes_are_sanitized_for_postgresql(self):
        tool_id, name, signature, description, server, marketplace = normalize({
            "server_name": "server\x00name",
            "tool_name": "tool\x00name",
            "description": "read\x00records",
            "signature": "read(value='\x00')",
        }, None, 1)
        self.assertNotIn("\x00", "".join((tool_id, name, signature, description, server)))
        self.assertEqual(description, "read\ufffdrecords")
        self.assertIsNone(marketplace)

    def test_nul_bytes_are_sanitized_recursively_in_rejected_raw_json(self):
        value = _postgres_json({"a\x00": ["b\x00", {"c": "d\x00"}]})
        self.assertEqual(value, {"a\ufffd": ["b\ufffd", {"c": "d\ufffd"}]})

    def test_input_stability_manifest_covers_complete_directory(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            (root / "a.jsonl").write_text('{"description":"a"}\n', encoding="utf-8")
            (root / "b.jsonl").write_text('{"description":"b"}\n', encoding="utf-8")
            result = validate_input_stability([str(root)], stable_seconds=0)
        self.assertEqual(result["files"], 2)
        self.assertEqual(len(result["manifest"]), 2)


if __name__ == "__main__":
    unittest.main()
