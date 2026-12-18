import os
import tempfile
import unittest
from unittest.mock import patch
import time

import firemotion_jobs


class FireMotionJobStoreTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.env_patch = patch.dict(os.environ, {
            "FIREMIND_ANIMATION_STORAGE": self.temp.name,
        })
        self.env_patch.start()
        self.addCleanup(self.env_patch.stop)
        self.initialized_before = firemotion_jobs._store_initialized
        firemotion_jobs._store_initialized = False
        self.addCleanup(setattr, firemotion_jobs, "_store_initialized", self.initialized_before)
        firemotion_jobs.initialize_job_store()

    def tearDown(self):
        self.temp.cleanup()

    def test_persists_queued_job_and_limits_video_to_one_hour(self):
        job = firemotion_jobs.submit_job(
            "install-hash-1",
            "A friendly animated character waves.",
            3600,
            "mp4",
            "reservation-1",
        )
        self.assertEqual(job["status"], "queued")
        stored = firemotion_jobs.get_job(job["job_id"], "install-hash-1")
        self.assertEqual(stored["duration_seconds"], 3600)
        self.assertIsNone(firemotion_jobs.get_job(job["job_id"], "another-install"))
        with self.assertRaises(ValueError):
            firemotion_jobs.submit_job(
                "install-hash-1", "Too long", 3601, "mp4", "reservation-2"
            )

    def test_job_deadline_is_thirty_hours_from_queue_submission(self):
        before = time.time()
        job = firemotion_jobs.submit_job(
            "install-hash-deadline",
            "A friendly animated character waves.",
            3600,
            "mp4",
            "reservation-deadline",
        )
        after = time.time()
        stored = firemotion_jobs.get_job(job["job_id"], "install-hash-deadline")
        self.assertEqual(firemotion_jobs.MAX_JOB_SECONDS, 30 * 60 * 60)
        self.assertEqual(job["max_generation_seconds"], 30 * 60 * 60)
        self.assertGreaterEqual(stored["deadline_at"], before + 30 * 60 * 60)
        self.assertLessEqual(stored["deadline_at"], after + 30 * 60 * 60)

    def test_each_installation_can_have_only_two_active_jobs(self):
        for index in range(2):
            firemotion_jobs.submit_job(
                "install-hash-2",
                "A friendly animated character waves.",
                10,
                "mp4",
                f"reservation-{index}",
            )
        with self.assertRaises(RuntimeError):
            firemotion_jobs.submit_job(
                "install-hash-2",
                "A third project",
                10,
                "mp4",
                "reservation-3",
            )

    def test_queued_job_expires_after_its_thirty_hour_deadline(self):
        job = firemotion_jobs.submit_job(
            "install-hash-expiry",
            "A friendly animated character waves.",
            30,
            "mp4",
            "reservation-expiry",
        )
        with firemotion_jobs._db() as connection:
            connection.execute(
                "UPDATE firemotion_jobs SET deadline_at=? WHERE job_id=?",
                (time.time() - 1, job["job_id"]),
            )
        status = firemotion_jobs.get_job(job["job_id"], "install-hash-expiry")
        self.assertEqual(status["status"], "failed")
        self.assertIn("30 часов", status["error"])

    def test_job_identifiers_are_strictly_validated(self):
        self.assertIsNone(firemotion_jobs.get_job("../jobs.sqlite3", "install-hash-1"))
        self.assertIsNone(firemotion_jobs.get_job("0" * 31, "install-hash-1"))


if __name__ == "__main__":
    unittest.main()
