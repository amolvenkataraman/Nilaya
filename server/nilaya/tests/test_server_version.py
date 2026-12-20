from django.test import TestCase

from nilaya import registry
from nilaya.server_version import HEADER


class ServerVersionTests(TestCase):
    """Every /api/ answer names the platform's version, whatever its status; pages don't."""

    def test_api_answers_carry_the_version(self):
        for path, status in (("/api/v3/me", 401), ("/api/v4/me", 404), ("/api/v2/me", 404)):
            response = self.client.get(path)
            self.assertEqual(response.status_code, status, path)
            self.assertEqual(response[HEADER], registry.LOADED.version, path)
        self.assertRegex(registry.LOADED.version, r"^3\.\d+\.\d+$")

    def test_pages_do_not(self):
        self.assertNotIn(HEADER, self.client.get("/login"))
