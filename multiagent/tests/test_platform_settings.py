import json
import tempfile
import unittest
from pathlib import Path

from mcp_taxonomy_platform.platform_settings import Settings


class ConfigTests(unittest.TestCase):
    def test_defaults_are_million_scale_safe(self):
        value = Settings.load(None)
        self.assertEqual(value.fixed_taxonomy_path, "../taxonomy/mcp_server_two_layer_taxonomy.md")
        self.assertEqual(value.root_max_categories, 15)
        self.assertIsNone(value.max_depth)
        self.assertTrue(value.enforce_interchangeable_leaves)
        self.assertEqual(value.leaf_validation_sample_size, 200)
        self.assertEqual(value.classification_batch_size, 100)
        self.assertEqual(value.diagnostic_rate_threshold, 0.05)
        self.assertEqual(value.classifier_retry_count, 2)
        self.assertEqual(value.classifier_only_retry_count, 0)
        self.assertEqual(value.classifier_retry_batch_size, 20)
        self.assertTrue(value.classifier_only_batch_api)
        self.assertEqual(value.batch_poll_seconds, 30)
        self.assertEqual(value.category_prototype_weight, 0.50)
        self.assertEqual(value.category_prototype_max_tools, 500)
        self.assertEqual(value.pilot_estimated_failure_limit, 50)
        self.assertEqual(value.post_classification_failure_rate, 0.03)
        self.assertEqual(value.post_classification_failure_count, 30)
        self.assertTrue(value.parent_reroute_enabled)
        self.assertTrue(value.router_enabled)
        self.assertEqual([value.designer_sample_size(depth) for depth in range(6)], [1000, 1000, 500, 200, 100, 50])
        self.assertEqual([value.pilot_sample_size(depth) for depth in range(6)], [1000, 1000, 500, 200, 100, 50])
        self.assertEqual(value.input_price_per_million, 0.20)
        self.assertEqual(value.cached_input_price_per_million, 0.02)
        self.assertEqual(value.output_price_per_million, 1.20)
        self.assertEqual(value.embedding_input_price_per_million, 0.02)

    def test_unknown_setting_is_rejected(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "config.json"
            path.write_text(json.dumps({"unknown": True}))
            with self.assertRaises(ValueError):
                Settings.load(path)

    def test_negative_price_is_rejected(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "config.json"
            path.write_text(json.dumps({"embedding_input_price_per_million": -0.01}))
            with self.assertRaises(ValueError):
                Settings.load(path)


if __name__ == "__main__":
    unittest.main()
