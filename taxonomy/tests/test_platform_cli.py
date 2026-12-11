import unittest
from unittest.mock import patch

from mcp_taxonomy_platform.platform_cli import parser, reset_taxonomy_state


class _Result:
    def fetchone(self):
        return {
            "tools": 100,
            "embeddings": 97,
            "excluded_tools": 3,
            "versions": 1,
            "nodes": 12,
            "jobs": 20,
        }


class _Connection:
    def __init__(self):
        self.queries = []
        self.committed = False

    def execute(self, query, params=None):
        self.queries.append((" ".join(query.split()), params))
        return _Result()

    def commit(self):
        self.committed = True


class _Context:
    def __init__(self, connection):
        self.connection = connection

    def __enter__(self):
        return self.connection

    def __exit__(self, *_args):
        return False


class PlatformCliTests(unittest.TestCase):
    def test_rerun_parser_requires_a_name(self):
        args = parser().parse_args(["rerun-taxonomy", "--name", "test5000"])
        self.assertEqual(args.command, "rerun-taxonomy")
        self.assertEqual(args.name, "test5000")

    def test_resume_parser_can_requeue_leases_after_workers_stop(self):
        args = parser().parse_args([
            "resume-run", "--run", "test5000", "--requeue-running",
        ])
        self.assertEqual(args.run, "test5000")
        self.assertTrue(args.requeue_running)

    def test_dynamic_control_pool_parser(self):
        args = parser().parse_args([
            "control-pool", "--poll-interval", "1.5", "--max-workers", "32",
        ])
        self.assertEqual(args.command, "control-pool")
        self.assertEqual(args.poll_interval, 1.5)
        self.assertEqual(args.max_workers, 32)

    def test_recovery_jobs_can_run_on_classifier_workers(self):
        args = parser().parse_args(["worker", "--types", "classify", "recover", "repair"])
        self.assertEqual(args.types, ["classify", "recover", "repair"])

    def test_classifier_only_commands(self):
        create = parser().parse_args([
            "create-classifier-only-run", "--name", "large-map",
            "--taxonomy", "/imports/taxonomy.json",
            "--reuse-assignments", "/imports/reusable_assignments.jsonl",
        ])
        repair = parser().parse_args(["repair-reviews", "--run", "large-map"])
        self.assertEqual(create.name, "large-map")
        self.assertEqual(create.taxonomy, "/imports/taxonomy.json")
        self.assertEqual(create.reuse_assignments, "/imports/reusable_assignments.jsonl")
        self.assertEqual(repair.run, "large-map")

    def test_reset_taxonomy_preserves_tool_tables(self):
        connection = _Connection()
        with patch(
            "mcp_taxonomy_platform.platform_cli.connect",
            return_value=_Context(connection),
        ):
            result = reset_taxonomy_state()

        truncate = connection.queries[1][0]
        self.assertIn("TRUNCATE taxonomy_versions,jobs", truncate)
        self.assertNotIn("tools,excluded_tools", truncate)
        self.assertTrue(connection.committed)
        self.assertEqual(result["preserved_tools"], 100)
        self.assertEqual(result["preserved_embeddings"], 97)


if __name__ == "__main__":
    unittest.main()
