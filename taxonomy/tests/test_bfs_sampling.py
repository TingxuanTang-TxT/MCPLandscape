import unittest

from mcp_taxonomy_platform.bfs_orchestration_engine import _disjoint_design_and_pilot_samples


class ProductionSamplingTests(unittest.TestCase):
    def test_full_requested_samples_are_disjoint(self):
        tools = [{"id": str(index)} for index in range(20)]
        designer, pilot = _disjoint_design_and_pilot_samples(tools, 10, 5)
        self.assertEqual(len(designer), 10)
        self.assertEqual(len(pilot), 5)
        self.assertTrue({item["id"] for item in designer}.isdisjoint(item["id"] for item in pilot))

    def test_small_parent_is_shared_between_disjoint_pools(self):
        tools = [{"id": str(index)} for index in range(10)]
        designer, pilot = _disjoint_design_and_pilot_samples(tools, 100, 100)
        self.assertEqual(len(designer) + len(pilot), 10)
        self.assertGreater(len(designer), 0)
        self.assertGreater(len(pilot), 0)


if __name__ == "__main__":
    unittest.main()
