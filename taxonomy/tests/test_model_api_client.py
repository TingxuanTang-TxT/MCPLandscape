import json
import unittest

from mcp_taxonomy_platform.model_api_client import LLM


class CapturingLLM(LLM):
    def __init__(self):
        self.base_url = "https://example.invalid"
        self.model = "test-model"
        self.embedding_model = "test-embedding"
        self.key = "test-key"
        self._usage = []
        self.body = None

    def _post(self, endpoint, body, operation):
        self.body = body
        return {"choices": [{"message": {"content": "{}"}}]}


class ModelAPIClientTests(unittest.TestCase):
    def test_json_response_format_has_literal_lowercase_instruction(self):
        client = CapturingLLM()
        result = client.json("Return a structured result.", {"value": 1}, "test")
        self.assertEqual(result, {})
        self.assertIn("json", client.body["messages"][0]["content"])
        self.assertEqual(client.body["response_format"], {"type": "json_object"})
        self.assertEqual(json.loads(client.body["messages"][1]["content"]), {"value": 1})

    def test_cached_json_places_dynamic_tools_after_explicit_breakpoint(self):
        client = CapturingLLM()
        client.cached_json(
            "Classify tools.",
            {"design": {"categories": [{"key": "a"}]}},
            {"tools": [{"tool_id": "tool_0000"}]},
            "classifier",
        )
        stable = client.body["messages"][0]["content"][0]
        self.assertEqual(stable["prompt_cache_breakpoint"], {"mode": "explicit"})
        self.assertIn('"design"', stable["text"])
        self.assertNotIn("tool_0000", stable["text"])
        self.assertIn("tool_0000", client.body["messages"][1]["content"])
        self.assertEqual(client.body["prompt_cache_options"], {"mode": "explicit"})
        self.assertEqual(client.body["reasoning_effort"], "none")


if __name__ == "__main__":
    unittest.main()
