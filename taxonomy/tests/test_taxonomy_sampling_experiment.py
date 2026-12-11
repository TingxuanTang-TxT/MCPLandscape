import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
import threading

import numpy as np

from mcp_taxonomy_platform.taxonomy_sampling_experiment import (
    ExperimentEmbeddingRouter,
    ExperimentConcurrency,
    ExperimentConfig,
    ExperimentWorkerPools,
    PilotSettings,
    _ToolsOnlyConnection,
    _assignment_metrics,
    assign_pools,
    candidate_grid,
    select_representative_nodes,
)


class SamplingExperimentTests(unittest.TestCase):
    def test_worker_defaults_match_production(self):
        concurrency = ExperimentConcurrency()
        self.assertEqual(concurrency.classifier_workers, 50)
        self.assertEqual(concurrency.embedding_workers, 16)
        self.assertEqual(concurrency.control_workers, 0)

    def test_dynamic_control_runs_ready_parents_independently_and_preserves_order(self):
        concurrency = ExperimentConcurrency(
            classifier_workers=2,
            embedding_workers=2,
            control_workers=0,
        )
        workers = ExperimentWorkerPools(concurrency)
        barrier = threading.Barrier(3)

        def process(parent):
            barrier.wait(timeout=2)
            return parent["id"], threading.current_thread().name

        try:
            results = workers.control(process, [{"id": "a"}, {"id": "b"}, {"id": "c"}])
        finally:
            workers.close()
        self.assertEqual([item[0] for item in results], ["a", "b", "c"])
        self.assertEqual(len({item[1] for item in results}), 3)

    def test_invalid_worker_counts_are_rejected(self):
        with self.assertRaises(ValueError):
            ExperimentConcurrency(classifier_workers=0).validate()
        with self.assertRaises(ValueError):
            ExperimentConcurrency(embedding_workers=0).validate()
        with self.assertRaises(ValueError):
            ExperimentConcurrency(control_workers=-1).validate()

    def test_router_matches_vector_first_then_llm_fallback(self):
        class LLM:
            def embed(self, texts, operation):
                self.operation = operation
                return [[1.0, 0.0], [0.0, 1.0]]

        class Classifier:
            def classify(self, design, tools):
                return [{
                    "tool_id": tool["id"], "category_key": "b",
                    "confidence": 0.9, "source": "llm",
                } for tool in tools]

        class Agents:
            classifier = Classifier()

        design = {"categories": [{"key": "a", "name": "A"}, {"key": "b", "name": "B"}]}
        tools = [{"id": "clear"}, {"id": "ambiguous"}]
        with TemporaryDirectory() as directory:
            router = ExperimentEmbeddingRouter(Path(directory), LLM(), PilotSettings())
            router.tool_vectors = {
                "clear": np.asarray([1.0, 0.0], dtype=np.float32),
                "ambiguous": np.asarray([1.0, 1.0], dtype=np.float32),
            }
            result = router.classify(Agents(), design, tools, 100, "test-node")
            router.close()
        self.assertEqual(result[0]["category_key"], "a")
        self.assertEqual(result[0]["source"], "vector")
        self.assertEqual(result[1]["category_key"], "b")
        self.assertEqual(result[1]["source"], "llm")

    def test_database_guard_allows_tools_select_and_blocks_production_state(self):
        class Connection:
            def execute(self, query, params=None):
                return query, params

        guarded = _ToolsOnlyConnection(Connection())
        self.assertEqual(guarded.execute("SELECT id FROM tools")[0], "SELECT id FROM tools")
        with self.assertRaises(RuntimeError):
            guarded.execute("SELECT * FROM taxonomy_nodes")
        with self.assertRaises(RuntimeError):
            guarded.execute("UPDATE tools SET description='' WHERE id='x'")

    def test_pool_split_is_exact_disjoint_and_deterministic(self):
        tools = [
            {"id": str(index), "r0_category": f"r{index % 3}"}
            for index in range(10_000)
        ]
        assign_pools(tools, 42)
        counts = {pool: sum(tool["pool"] == pool for tool in tools) for pool in ("designer", "diagnostic", "heldout")}
        self.assertEqual(counts, {"designer": 2_000, "diagnostic": 2_000, "heldout": 6_000})
        first = {tool["id"]: tool["pool"] for tool in tools}
        assign_pools(tools, 42)
        self.assertEqual(first, {tool["id"]: tool["pool"] for tool in tools})

    def test_r1_only_varies_diagnostic_fraction(self):
        config = ExperimentConfig()
        self.assertEqual(candidate_grid("R1", config), [
            (None, 0.01), (None, 0.025), (None, 0.05), (None, 0.10)
        ])
        self.assertEqual(len(candidate_grid("R2", config)), 16)

    def test_representative_nodes_cover_size_range(self):
        nodes = [{"id": str(index), "tool_ids": list(range(index + 1))} for index in range(20)]
        selected = select_representative_nodes(nodes, 5)
        sizes = [len(node["tool_ids"]) for node in selected]
        self.assertEqual(len(selected), 5)
        self.assertEqual(max(sizes), 20)
        self.assertEqual(min(sizes), 1)

    def test_uncapped_parent_selection_keeps_every_node(self):
        nodes = [{"id": str(index), "tool_ids": list(range(index + 1))} for index in range(20)]
        self.assertEqual(len(select_representative_nodes(nodes, None)), 20)

    def test_primary_metric_is_heldout_failure_rate(self):
        design = {"categories": [{"key": "a"}, {"key": "b"}]}
        assignments = [
            {"category_key": "a", "confidence": 0.9},
            {"category_key": "b", "confidence": 0.4},
            {"category_key": None, "confidence": 0.0},
            {"category_key": "a", "confidence": 0.8},
        ]
        metrics = _assignment_metrics(design, assignments, 0.55)
        self.assertEqual(metrics["failure_rate"], 0.5)
        self.assertEqual(metrics["objective_score"], metrics["failure_rate"])


if __name__ == "__main__":
    unittest.main()
