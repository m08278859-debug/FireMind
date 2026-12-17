import base64
import os
import sqlite3
import tempfile
import unittest
from unittest.mock import patch

import p2p_mesh


VALID_BVH = b"HIERARCHY\nROOT Hips {\n OFFSET 0 0 0\n CHANNELS 6 Xposition Yposition Zposition Zrotation Xrotation Yrotation\n End Site { OFFSET 0 1 0 }\n}\nMOTION\nFrames: 1\nFrame Time: 0.05\n0 0 0 0 0 0\n"


class P2PMeshTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.env = patch.dict(
            os.environ,
            {
                "FIREMIND_P2P_DB": os.path.join(self.temp.name, "p2p.sqlite3"),
                "FIREMIND_P2P_TOKEN_PEPPER": "test-token-pepper-that-is-at-least-32-chars",
            },
            clear=False,
        )
        self.env.start()

    def tearDown(self):
        self.env.stop()
        self.temp.cleanup()

    def register(self, name="GPU peer"):
        return p2p_mesh.register_worker(name, ["kimodo-soma-rp-v1.2-bvh"])

    def enqueue(self, requester="requester-1", reservation="reservation-1"):
        return p2p_mesh.enqueue_job(
            requester_hash=requester,
            reservation_id=reservation,
            model_id="kimodo-3d",
            capability="kimodo-soma-rp-v1.2-bvh",
            output_format="bvh",
            payload={"prompt": "A person walks forward.", "duration_seconds": 4.0},
        )

    def test_legacy_p2p_database_is_migrated_and_old_workers_are_revoked(self):
        db_path = os.environ["FIREMIND_P2P_DB"]
        with sqlite3.connect(db_path) as conn:
            conn.executescript(
                """
                CREATE TABLE p2p_workers (
                    worker_id TEXT PRIMARY KEY,
                    capabilities TEXT NOT NULL,
                    last_seen REAL NOT NULL,
                    status TEXT NOT NULL DEFAULT 'online',
                    auth_hash TEXT NOT NULL DEFAULT ''
                );
                CREATE TABLE p2p_jobs (
                    job_id TEXT PRIMARY KEY,
                    model_id TEXT NOT NULL,
                    output_format TEXT NOT NULL,
                    payload TEXT NOT NULL,
                    status TEXT NOT NULL,
                    worker_id TEXT,
                    result_b64 TEXT,
                    error TEXT,
                    created_at REAL NOT NULL,
                    updated_at REAL NOT NULL
                );
                INSERT INTO p2p_workers
                    (worker_id,capabilities,last_seen,status,auth_hash)
                VALUES ('legacy-worker','["kimodo-3d"]',0,'online','legacy-sha256-hash');
                INSERT INTO p2p_jobs
                    (job_id,model_id,output_format,payload,status,worker_id,created_at,updated_at)
                VALUES ('legacy-job','kimodo-3d','bvh','{}','running','legacy-worker',CAST(strftime('%s','now') AS REAL),CAST(strftime('%s','now') AS REAL));
                """
            )

        # Opening the mesh triggers the schema upgrader without running old-job cleanup.
        with p2p_mesh._connect() as conn:
            pass
        self.assertEqual(p2p_mesh.online_workers()["count"], 0)

        with p2p_mesh._connect() as conn:
            worker = conn.execute(
                "SELECT status,worker_name FROM p2p_workers WHERE worker_id='legacy-worker'"
            ).fetchone()
            job = conn.execute(
                "SELECT status,error,requester_hash,capability FROM p2p_jobs WHERE job_id='legacy-job'"
            ).fetchone()
        self.assertEqual(worker["status"], "revoked")
        self.assertEqual(worker["worker_name"], "")
        self.assertEqual(job["status"], "failed")
        self.assertEqual(job["requester_hash"], "")
        self.assertIn("Legacy P2P job", job["error"])

        fresh = self.register("fresh after migration")
        self.assertTrue(p2p_mesh.authenticate_worker(fresh["worker_id"], fresh["worker_token"]))

    def test_worker_token_is_unique_and_auth_required(self):
        worker = self.register()
        self.assertTrue(p2p_mesh.authenticate_worker(worker["worker_id"], worker["worker_token"]))
        self.assertFalse(p2p_mesh.authenticate_worker(worker["worker_id"], "wrong-token"))
        self.assertFalse(p2p_mesh.authenticate_worker("not-a-worker", worker["worker_token"]))

    def test_enrollment_token_comparison(self):
        self.assertTrue(p2p_mesh.enrollment_token_matches("a" * 40, "a" * 40))
        self.assertFalse(p2p_mesh.enrollment_token_matches("a" * 40, "b" * 40))
        self.assertFalse(p2p_mesh.enrollment_token_matches("short", "short"))
        placeholder = "replace_with_random_worker_enrollment_secret"
        self.assertFalse(p2p_mesh.enrollment_token_matches(placeholder, placeholder))

    def test_only_allowlisted_capabilities_can_register(self):
        with self.assertRaises(ValueError):
            p2p_mesh.register_worker("peer", ["arbitrary-shell"])

    def test_job_requires_an_online_compatible_peer(self):
        with self.assertRaises(LookupError):
            self.enqueue()
        worker = self.register()
        job_id = self.enqueue()
        self.assertTrue(job_id)
        self.assertEqual(p2p_mesh.queued_jobs(), 1)

    def test_worker_claims_only_compatible_jobs(self):
        worker = self.register()
        job_id = self.enqueue()
        job = p2p_mesh.claim_job(worker["worker_id"])
        self.assertEqual(job["job_id"], job_id)
        self.assertEqual(job["output_format"], "bvh")
        self.assertEqual(job["payload"]["prompt"], "A person walks forward.")
        self.assertIsNone(p2p_mesh.claim_job(worker["worker_id"]))

    def test_result_is_visible_only_to_requesting_installation(self):
        worker = self.register()
        job_id = self.enqueue(requester="private-owner")
        p2p_mesh.claim_job(worker["worker_id"])
        encoded = base64.b64encode(VALID_BVH).decode("ascii")
        completed = p2p_mesh.complete_job(worker["worker_id"], job_id, encoded)
        self.assertEqual(completed["status"], "completed")
        self.assertIsNone(p2p_mesh.get_job(job_id, "different-owner"))
        result = p2p_mesh.get_job(job_id, "private-owner")
        self.assertEqual(result["status"], "completed")
        self.assertEqual(result["sha256"], completed["sha256"])
        self.assertEqual(base64.b64decode(result["content_base64"]), VALID_BVH)
        pending = p2p_mesh.terminal_jobs_pending_quota_settlement()
        self.assertIn(job_id, [item["job_id"] for item in pending])
        self.assertTrue(p2p_mesh.mark_quota_settled(job_id))
        self.assertNotIn(
            job_id,
            [item["job_id"] for item in p2p_mesh.terminal_jobs_pending_quota_settlement()],
        )

    def test_invalid_result_format_is_rejected(self):
        worker = self.register()
        job_id = self.enqueue()
        p2p_mesh.claim_job(worker["worker_id"])
        encoded = base64.b64encode(b"this is not a BVH file").decode("ascii")
        with self.assertRaises(ValueError):
            p2p_mesh.complete_job(worker["worker_id"], job_id, encoded)

    def test_only_assigned_worker_can_complete_job(self):
        first = self.register("first")
        second = self.register("second")
        job_id = self.enqueue()
        p2p_mesh.claim_job(first["worker_id"])
        encoded = base64.b64encode(VALID_BVH).decode("ascii")
        with self.assertRaises(ValueError):
            p2p_mesh.complete_job(second["worker_id"], job_id, encoded)

    def test_worker_failure_requeues_task_and_stops_after_three_attempts(self):
        workers = [self.register("retry-peer-" + str(index)) for index in range(3)]
        job_id = self.enqueue()
        first_job = p2p_mesh.claim_job(workers[0]["worker_id"])
        self.assertEqual(first_job["job_id"], job_id)
        self.assertEqual(p2p_mesh.fail_job(workers[0]["worker_id"], job_id, "temporary local model failure"), "queued")
        # A worker that already failed this task is skipped while another peer is available.
        self.assertIsNone(p2p_mesh.claim_job(workers[0]["worker_id"]))
        states = ["queued"]
        for worker in workers[1:]:
            job = p2p_mesh.claim_job(worker["worker_id"])
            self.assertEqual(job["job_id"], job_id)
            state = p2p_mesh.fail_job(worker["worker_id"], job_id, "temporary local model failure")
            states.append(state)
        self.assertEqual(states, ["queued", "queued", "failed"])
        result = p2p_mesh.get_job(job_id, "requester-1")
        self.assertEqual(result["status"], "failed")

    def test_failed_or_unauthorized_claim_does_not_assign_job(self):
        worker = self.register()
        job_id = self.enqueue()
        with self.assertRaises(ValueError):
            p2p_mesh.fail_job("other-worker", job_id, "not assigned")
        self.assertEqual(p2p_mesh.get_job(job_id, "requester-1")["status"], "queued")

    def test_expired_job_is_failed_after_thirty_minutes(self):
        worker = self.register()
        job_id = self.enqueue()
        p2p_mesh.claim_job(worker["worker_id"])
        with patch("p2p_mesh.time.time", return_value=p2p_mesh.time.time() + 1801):
            result = p2p_mesh.get_job(job_id, "requester-1")
        self.assertEqual(result["status"], "failed")


if __name__ == "__main__":
    unittest.main()
