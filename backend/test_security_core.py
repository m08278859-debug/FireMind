import unittest

from security_core import inspect_user_text


class SecurityCoreTests(unittest.TestCase):
    def test_blocks_medical_topic(self):
        result = inspect_user_text("Как лечить простуду?")
        self.assertTrue(result.blocked)
        self.assertEqual(result.category, "medical")

    def test_blocks_legal_topic(self):
        result = inspect_user_text("Как составить юридический договор?")
        self.assertTrue(result.blocked)
        self.assertEqual(result.category, "legal")

    def test_blocks_finance_topic(self):
        result = inspect_user_text("Куда инвестировать деньги?")
        self.assertTrue(result.blocked)
        self.assertEqual(result.category, "finance")

    def test_blocks_secret_token(self):
        result = inspect_user_text("Мой токен hf_123456789012345678901234")
        self.assertTrue(result.blocked)
        self.assertEqual(result.category, "secret")

    def test_allows_general_non_sensitive_question(self):
        result = inspect_user_text("Объясни, как работает фотосинтез.")
        self.assertFalse(result.blocked)
        self.assertEqual(result.category, "general")


if __name__ == "__main__":
    unittest.main()
