import os
import unittest

from mcp_taxonomy_platform.postgres_database import (
    claim_job,
    claim_ready_control_job,
    connect,
    ready_control_capacity,
)


@unittest.skipUnless(os.environ.get("DATABASE_URL"), "requires PostgreSQL")
class AsyncControlSchedulingSqlTests(unittest.TestCase):
    def test_data_worker_does_not_claim_jobs_from_failed_version(self):
        with connect() as conn:
            conn.execute("CREATE TEMP TABLE taxonomy_versions(id text PRIMARY KEY,status text NOT NULL)")
            conn.execute("""
              CREATE TEMP TABLE jobs(
                id bigint PRIMARY KEY,version_id text,node_id text,type text,status text,
                available_at timestamptz,lease_until timestamptz,attempt integer,
                max_attempts integer,leased_by text,updated_at timestamptz
              )
            """)
            conn.execute("INSERT INTO taxonomy_versions VALUES('failed-version','failed'),('active-version','building')")
            conn.execute("""
              INSERT INTO jobs VALUES
                (1,'failed-version',NULL,'classify','queued',now(),NULL,0,5,NULL,now()),
                (2,'active-version',NULL,'classify','queued',now(),NULL,0,5,NULL,now())
            """)
            conn.commit()
            claimed = claim_job(conn, "classifier", ["classify"], 300)
            self.assertEqual(claimed["id"], 2)

    def test_child_is_ready_before_other_branch_finishes(self):
        with connect() as conn:
            conn.execute("""
              CREATE TEMP TABLE taxonomy_versions(
                id text PRIMARY KEY,status text NOT NULL
              )
            """)
            conn.execute("""
              CREATE TEMP TABLE taxonomy_nodes(
                id text PRIMARY KEY,version_id text NOT NULL,depth integer NOT NULL
              )
            """)
            conn.execute("""
              CREATE TEMP TABLE jobs(
                id bigint PRIMARY KEY,version_id text,node_id text,type text,status text,
                available_at timestamptz,lease_until timestamptz,attempt integer,
                max_attempts integer,leased_by text,updated_at timestamptz
              )
            """)
            conn.execute("INSERT INTO taxonomy_versions VALUES('version','building')")
            conn.execute("""
              INSERT INTO taxonomy_nodes VALUES
                ('unfinished-parent','version',1),
                ('ready-sibling','version',1),
                ('ready-child','version',2)
            """)
            conn.execute("""
              INSERT INTO jobs VALUES
                (1,'version','unfinished-parent','classify','running',now(),now()+interval '10 minutes',1,5,'classifier',now()),
                (2,'version','ready-child','control','queued',now(),NULL,0,5,NULL,now()),
                (3,'version','ready-sibling','control','queued',now(),NULL,0,5,NULL,now())
            """)
            conn.commit()

            ready = ready_control_capacity(conn)
            self.assertEqual(ready, {"claimable": 2, "depth": 1, "nodes": 2})

            # Shallow work is preferred, but the deeper child is not blocked by
            # the unrelated classification job that is still running.
            first = claim_ready_control_job(conn, "control-a", 300)
            second = claim_ready_control_job(conn, "control-b", 300)
            self.assertEqual(first["id"], 3)
            self.assertEqual(second["id"], 2)

    def test_classifier_worker_can_claim_post_review_repair(self):
        with connect() as conn:
            conn.execute("CREATE TEMP TABLE taxonomy_versions(id text PRIMARY KEY,status text NOT NULL)")
            conn.execute("""
              CREATE TEMP TABLE jobs(
                id bigint PRIMARY KEY,version_id text,node_id text,type text,status text,
                available_at timestamptz,lease_until timestamptz,attempt integer,
                max_attempts integer,leased_by text,updated_at timestamptz
              )
            """)
            conn.execute("INSERT INTO taxonomy_versions VALUES('version','repairing')")
            conn.execute("""
              INSERT INTO jobs VALUES
                (1,'version','node','repair','queued',now(),NULL,0,5,NULL,now())
            """)
            conn.commit()

            claimed = claim_job(conn, "classifier", ["repair"], 300)
            self.assertEqual(claimed["id"], 1)


if __name__ == "__main__":
    unittest.main()
