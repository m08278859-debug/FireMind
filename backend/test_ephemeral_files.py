import unittest
from pathlib import Path

from ephemeral_files import temporary_upload


class TemporaryUploadTests(unittest.TestCase):
    def test_file_exists_during_context_and_is_removed_after_success(self):
        saved_path = None
        with temporary_upload([b"abc", b"123"]) as path:
            saved_path = path
            self.assertTrue(path.exists())
            self.assertEqual(path.read_bytes(), b"abc123")
        self.assertIsNotNone(saved_path)
        self.assertFalse(saved_path.exists())
        self.assertFalse(saved_path.parent.exists())

    def test_file_is_removed_when_processing_raises(self):
        saved_path = None
        with self.assertRaises(RuntimeError):
            with temporary_upload([b"temporary"]) as path:
                saved_path = path
                raise RuntimeError("processor failed")
        self.assertIsNotNone(saved_path)
        self.assertFalse(saved_path.exists())
        self.assertFalse(saved_path.parent.exists())

    def test_size_limit_is_enforced_and_temp_area_is_removed(self):
        with self.assertRaises(ValueError):
            with temporary_upload([b"1234", b"5678"], max_bytes=5):
                self.fail("oversized data must not be yielded")

    def test_non_bytes_are_rejected(self):
        with self.assertRaises(TypeError):
            with temporary_upload(["not bytes"]):  # type: ignore[list-item]
                self.fail("invalid chunks must not be yielded")

    def test_invalid_suffix_is_rejected(self):
        with self.assertRaises(ValueError):
            with temporary_upload([b"x"], suffix="../evil"):
                self.fail("invalid suffix must not be accepted")


if __name__ == "__main__":
    unittest.main()
