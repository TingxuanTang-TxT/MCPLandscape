import unittest
from types import SimpleNamespace

from mcp_taxonomy_platform.platform_settings import Settings
from mcp_taxonomy_platform.usage_pricing import estimate_usage_cost


class UsagePricingTests(unittest.TestCase):
    def test_gpt_and_embedding_calls_use_different_rates(self):
        settings = Settings()
        rows = [
            SimpleNamespace(
                operation="classifier",
                model=settings.model,
                prompt_tokens=1_000_000,
                cached_prompt_tokens=100_000,
                completion_tokens=100_000,
            ),
            SimpleNamespace(
                operation="tool_embedding",
                model=settings.embedding_model,
                prompt_tokens=1_000_000,
                cached_prompt_tokens=0,
                completion_tokens=0,
            ),
        ]

        self.assertAlmostEqual(estimate_usage_cost(rows[0], settings), 0.302)
        self.assertAlmostEqual(estimate_usage_cost(rows[1], settings), 0.02)

    def test_batch_usage_receives_half_price_discount(self):
        settings = Settings()
        usage = SimpleNamespace(
            model=settings.model,
            prompt_tokens=1_000_000,
            cached_prompt_tokens=100_000,
            completion_tokens=100_000,
            batch_discount=True,
        )
        self.assertAlmostEqual(estimate_usage_cost(usage, settings), 0.151)


if __name__ == "__main__":
    unittest.main()
