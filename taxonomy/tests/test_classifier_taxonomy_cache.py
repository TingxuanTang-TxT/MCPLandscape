import unittest

import numpy as np

from mcp_taxonomy_platform.bfs_orchestration_engine import _vector_routes
from mcp_taxonomy_platform.classifier_taxonomy_cache import ClassifierTaxonomyCache
from mcp_taxonomy_platform.platform_settings import Settings


class _Result:
    def __init__(self, row=None, rows=None):
        self.row = row
        self.rows = rows or []

    def fetchone(self):
        return self.row

    def fetchall(self):
        return self.rows


class _Connection:
    def __init__(self):
        self.calls = []

    def execute(self, query, params):
        self.calls.append(query)
        if "FROM category_vectors" in query:
            return _Result(rows=[
                {"category_key": "alpha", "embedding": np.array([1.0, 0.0])},
                {"category_key": "beta", "embedding": np.array([0.0, 1.0])},
            ])
        raise AssertionError(query)


class _PgVectorLike:
    def __init__(self, values):
        self.values = values

    def to_numpy(self):
        return np.asarray(self.values, dtype=np.float32)


class ClassifierTaxonomyCacheTests(unittest.TestCase):
    def test_local_vector_routing_reuses_category_vectors(self):
        conn = _Connection()
        cache = ClassifierTaxonomyCache(node_capacity=2)
        settings = Settings(router_min_similarity=.5, router_min_margin=.1)
        tools = [{"id": "t1", "embedding": np.array([1.0, .05])}]

        first, pending = _vector_routes(conn, "node", tools, settings, cache, "version")
        second, _ = _vector_routes(conn, "node", tools, settings, cache, "version")

        self.assertEqual(first[0]["category_key"], "alpha")
        self.assertEqual(second[0]["category_key"], "alpha")
        self.assertEqual(pending, [])
        self.assertEqual(len(conn.calls), 1)

    def test_pgvector_like_values_are_normalized_for_local_routing(self):
        conn = _Connection()
        cache = ClassifierTaxonomyCache(node_capacity=2)
        settings = Settings(router_min_similarity=.5, router_min_margin=.1)
        tools = [{"id": "t1", "embedding": _PgVectorLike([1.0, .05])}]

        routed, pending = _vector_routes(conn, "node", tools, settings, cache, "version")

        self.assertEqual(routed[0]["category_key"], "alpha")
        self.assertEqual(pending, [])

    def test_vector_route_records_raw_cosine_in_reason_but_is_accepted(self):
        conn = _Connection()
        cache = ClassifierTaxonomyCache(node_capacity=2)
        settings = Settings(
            low_confidence_threshold=.55,
            router_min_similarity=.42,
            router_min_margin=.015,
        )
        routed, pending = _vector_routes(
            conn, "node", [{"id": "t1", "embedding": np.array([1.0, .05])}],
            settings, cache, "version",
        )
        self.assertEqual(pending, [])
        self.assertGreaterEqual(routed[0]["confidence"], .55)
        self.assertIn("cosine_similarity=", routed[0]["reason"])

    def test_nonleaf_top_match_bypasses_leaf_confidence_gate(self):
        conn = _Connection()
        cache = ClassifierTaxonomyCache(node_capacity=2)
        settings = Settings(router_min_similarity=.99, router_min_margin=.99)

        routed, pending = _vector_routes(
            conn, "node", [{"id": "t1", "embedding": np.array([.8, .6])}],
            settings, cache, "version", force_category_keys={"alpha"},
        )

        self.assertEqual(routed[0]["category_key"], "alpha")
        self.assertEqual(pending, [])
        self.assertIn("vector_nonleaf_top1=alpha", routed[0]["reason"])


if __name__ == "__main__":
    unittest.main()
