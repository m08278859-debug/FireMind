import unittest
from unittest.mock import patch

from fastapi import HTTPException

import main


class P2PAdminAuthTests(unittest.TestCase):
    def test_worker_enrollment_secret_does_not_authorize_admin(self):
        enrollment_secret = "worker-enrollment-secret-32-characters"
        admin_secret = "different-admin-secret-at-least-32-chars"
        with (
            patch.object(main, "FIREMIND_P2P_ENROLLMENT_TOKEN", enrollment_secret),
            patch.object(main, "FIREMIND_P2P_ADMIN_TOKEN", admin_secret),
        ):
            with self.assertRaises(HTTPException) as raised:
                main._require_p2p_admin("Bearer " + enrollment_secret)
            self.assertEqual(raised.exception.status_code, 401)

            main._require_p2p_admin("Bearer " + admin_secret)

    def test_placeholder_admin_secret_fails_closed(self):
        with patch.object(main, "FIREMIND_P2P_ADMIN_TOKEN", "replace_with_a_different_random_admin_secret"):
            with self.assertRaises(HTTPException) as raised:
                main._require_p2p_admin("Bearer replace_with_a_different_random_admin_secret")
            self.assertEqual(raised.exception.status_code, 503)

    def test_missing_admin_secret_fails_closed(self):
        with patch.object(main, "FIREMIND_P2P_ADMIN_TOKEN", ""):
            with self.assertRaises(HTTPException) as raised:
                main._require_p2p_admin("Bearer anything")
            self.assertEqual(raised.exception.status_code, 503)


if __name__ == "__main__":
    unittest.main()
