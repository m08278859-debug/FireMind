import tempfile
import unittest
from pathlib import Path

from usage_store import (
    QuotaExceeded,
    RateLimitExceeded,
    check_request_rate,
    derive_install_hash,
    get_usage_snapshot,
    reserve_feature,
    settle_reservation,
)

INSTALL_ID = "2d8be8a8-07a3-4f90-9477-9e4f2b8a5a01"
PEPPER = "unit-test-pepper-that-is-long-enough-123456"


class UsageStoreTests(unittest.TestCase):
    def setUp(self):
        self.temp_dir = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp_dir.cleanup)
        self.db = str(Path(self.temp_dir.name) / "usage.sqlite3")
        self.identity = derive_install_hash(INSTALL_ID, PEPPER)

    def test_pseudonym_is_stable_but_secret_dependent(self):
        self.assertEqual(self.identity, derive_install_hash(INSTALL_ID, PEPPER))
        self.assertNotEqual(self.identity, derive_install_hash(INSTALL_ID, PEPPER + "-rotated"))
        self.assertNotIn(INSTALL_ID, self.identity)

    def test_invalid_or_non_v4_installation_ids_are_rejected(self):
        with self.assertRaises(ValueError):
            derive_install_hash("not-a-uuid", PEPPER)
        with self.assertRaises(ValueError):
            derive_install_hash("00000000-0000-0000-0000-000000000000", PEPPER)
        with self.assertRaises(RuntimeError):
            derive_install_hash(INSTALL_ID, "short")
        with self.assertRaises(RuntimeError):
            derive_install_hash(INSTALL_ID, "replace_with_unique_random_64_char_secret_not_this_text")

    def test_reservations_persist_and_enforce_exact_deep_reasoning_limit(self):
        for _ in range(45):
            reservation = reserve_feature(self.identity, "deep_reasoning", self.db)
            self.assertEqual(
                settle_reservation(self.identity, reservation, success=True, db_path=self.db),
                "consumed",
            )
        snapshot = get_usage_snapshot(self.identity, self.db)
        self.assertEqual(snapshot["features"]["deep_reasoning"]["remaining"], 0)
        with self.assertRaises(QuotaExceeded):
            reserve_feature(self.identity, "deep_reasoning", self.db)

    def test_failed_generation_can_refund_reserved_slot(self):
        reservation = reserve_feature(self.identity, "image_generation", self.db)
        self.assertEqual(
            settle_reservation(self.identity, reservation, success=False, db_path=self.db),
            "refunded",
        )
        self.assertEqual(
            get_usage_snapshot(self.identity, self.db)["features"]["image_generation"]["remaining"],
            59,
        )

    def test_limits_are_isolated_between_installations(self):
        other = derive_install_hash("d905a2ef-5d91-4bc1-9af0-46b2ef110823", PEPPER)
        reservation = reserve_feature(self.identity, "video_generation", self.db)
        settle_reservation(self.identity, reservation, success=True, db_path=self.db)
        self.assertEqual(
            get_usage_snapshot(other, self.db)["features"]["video_generation"]["remaining"],
            59,
        )

    def test_chat_rate_limit_is_rolling_and_persistent(self):
        now = 1_800_000_000.0
        for offset in range(3):
            check_request_rate(self.identity, self.db, limit=3, window_seconds=60, now=now + offset)
        with self.assertRaises(RateLimitExceeded):
            check_request_rate(self.identity, self.db, limit=3, window_seconds=60, now=now + 4)
        check_request_rate(self.identity, self.db, limit=3, window_seconds=60, now=now + 61)


if __name__ == "__main__":
    unittest.main()
