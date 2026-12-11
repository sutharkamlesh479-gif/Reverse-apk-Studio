"""Baseline smoke tests for the local application and shared path helper."""

import os
import tempfile
import unittest

from server.app import create_app
from server.util import ApiError, safe_join


class SafeJoinTests(unittest.TestCase):
    def setUp(self):
        self.root = tempfile.mkdtemp()

    def tearDown(self):
        os.rmdir(self.root)

    def test_accepts_project_relative_path(self):
        result = safe_join(self.root, "res/values/strings.xml")
        expected = os.path.join(self.root, "res", "values", "strings.xml")
        self.assertEqual(os.path.normpath(result), os.path.normpath(expected))

    def test_rejects_parent_directory_traversal(self):
        with self.assertRaises(ApiError):
            safe_join(self.root, "../outside.txt")

    def test_rejects_absolute_path(self):
        absolute = os.path.abspath(os.path.join(self.root, "outside.txt"))
        with self.assertRaises(ApiError):
            safe_join(self.root, absolute)


class ApplicationSmokeTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = create_app()
        cls.app.config.update(TESTING=True)
        cls.client = cls.app.test_client()

    def test_health_endpoint(self):
        response = self.client.get("/api/health")
        self.assertEqual(response.status_code, 200)
        payload = response.get_json()
        self.assertTrue(payload["ok"])
        self.assertEqual(payload["status"], "up")


if __name__ == "__main__":
    unittest.main()
