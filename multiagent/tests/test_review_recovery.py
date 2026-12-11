import unittest

from mcp_taxonomy_platform.bfs_orchestration_engine import (
    _classify_pilot,
    _classify_tools_with_retries,
    _cluster_failure_representatives,
    _normalized_prototype,
    _sanitize_assignments,
)
from mcp_taxonomy_platform.platform_settings import Settings


class _SequenceClassifier:
    def __init__(self):
        self.calls = []

    def classify(self, _design, tools):
        self.calls.append([tool["id"] for tool in tools])
        if len(self.calls) == 1:
            return [
                {
                    "tool_id": tool["id"],
                    "category_key": None if index == 0 else "valid",
                    "confidence": 0.0 if index == 0 else 0.9,
                    "reason": "no_applicable_category" if index == 0 else None,
                }
                for index, tool in enumerate(tools)
            ]
        return [
            {"tool_id": tool["id"], "category_key": "valid", "confidence": 0.8, "reason": None}
            for tool in tools
        ]


class _Agents:
    def __init__(self, classifier):
        self.classifier = classifier


class _DatabaseVector:
    """Minimal stand-in for the pgvector.Vector returned by PostgreSQL."""
    def __init__(self, values):
        self.values = values

    def to_list(self):
        return self.values


class ReviewRecoveryTests(unittest.TestCase):
    def test_category_prototype_blends_definition_and_successful_tools(self):
        result = _normalized_prototype([1.0, 0.0], [[0.0, 1.0], [0.0, 2.0]], 0.5)
        self.assertAlmostEqual(float(result[0]), 2 ** -0.5, places=5)
        self.assertAlmostEqual(float(result[1]), 2 ** -0.5, places=5)

    def test_category_prototype_accepts_database_vector_objects(self):
        result = _normalized_prototype(
            _DatabaseVector([1.0, 0.0]),
            [_DatabaseVector([0.0, 1.0]), _DatabaseVector([0.0, 2.0])],
            0.5,
        )
        self.assertAlmostEqual(float(result[0]), 2 ** -0.5, places=5)
        self.assertAlmostEqual(float(result[1]), 2 ** -0.5, places=5)

    def test_invalid_category_is_not_conflated_with_semantic_null(self):
        rows = [{"tool_id": "a", "category_key": "invented", "confidence": 0.9}]
        _sanitize_assignments(rows, {"valid"})
        self.assertIsNone(rows[0]["category_key"])
        self.assertEqual(rows[0]["reason"], "invalid_category_key")

    def test_failed_assignments_are_retried_in_smaller_batches(self):
        classifier = _SequenceClassifier()
        settings = Settings(classifier_retry_count=2, classifier_retry_batch_size=1)
        tools = [
            {"id": "a", "function_signature": "a()", "description": "A"},
            {"id": "b", "function_signature": "b()", "description": "B"},
        ]
        result = _classify_tools_with_retries(
            _Agents(classifier), {"categories": []}, tools, {"valid"}, settings
        )
        self.assertEqual(len(classifier.calls), 2)
        self.assertEqual(classifier.calls[1], ["a"])
        self.assertEqual([item["category_key"] for item in result], ["valid", "valid"])
        self.assertEqual(result[0]["source"], "llm_retry_1")

    def test_absolute_failure_estimate_can_trigger_pilot_refinement(self):
        classifier = _SequenceClassifier()
        settings = Settings(
            classifier_retry_count=0,
            classification_batch_size=100,
            diagnostic_rate_threshold=0.05,
            pilot_estimated_failure_limit=50,
        )
        tools = [
            {"id": str(index), "function_signature": "f()", "description": "description"}
            for index in range(100)
        ]
        _assigned, triggered = _classify_pilot(
            _Agents(classifier), {"categories": [{"key": "valid"}]}, tools, settings,
            population_size=10_000,
        )
        self.assertTrue(triggered)

    def test_embedding_cluster_sample_is_bounded_and_diverse(self):
        rows = []
        for index in range(60):
            rows.append({"id": f"a-{index}", "embedding": [1.0, 0.01 * index, 0.0]})
        for index in range(60):
            rows.append({"id": f"b-{index}", "embedding": [0.0, 0.01 * index, 1.0]})
        selected = _cluster_failure_representatives(rows, 10)
        self.assertEqual(len(selected), 10)
        self.assertEqual(len({row["id"] for row in selected}), 10)
        self.assertTrue(any(row["id"].startswith("a-") for row in selected))
        self.assertTrue(any(row["id"].startswith("b-") for row in selected))

    def test_embedding_cluster_accepts_database_vector_objects(self):
        rows = [
            {"id": str(index), "embedding": _DatabaseVector([1.0, float(index), 0.0])}
            for index in range(12)
        ]
        selected = _cluster_failure_representatives(rows, 4)
        self.assertEqual(len(selected), 4)


if __name__ == "__main__":
    unittest.main()
