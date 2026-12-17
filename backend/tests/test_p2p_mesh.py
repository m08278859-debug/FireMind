import base64
import os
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

    def test_worker_token_is_unique_and_auth_required(self):
        worker = self.register()
        self.assertTrue(p2p_mesh.authenticate_worker(worker["worker_id"], worker["worker_token"]))
        self.assertFalse(p2p_mesh.authenticate_worker(worker["worker_id"], "wrong-token"))
        self.assertFalse(p2p_mesh.authenticate_worker("not-a-worker", worker["worker_token"]))

    def test_enrollment_token_comparison(self):
        self.assertTrue(p2p_mesh.enrollment_token_matches("a" * 40, "a" * 40))
        self.assertFalse(p2p_mesh.enrollment_token_matches("a" * 40, "b" * 40))
        self.assertFalse(p2p_mesh.enrollment_token_matches("short", "short"))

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
        self.assertEqual(result["result_sha256"], completed["sha256"])
        self.assertEqual(base64.b64decode(result["result_b64"]), VALID_BVH)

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
