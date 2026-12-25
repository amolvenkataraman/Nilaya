"""The API rate limit counts a signed-out caller by its real address, never by X-Forwarded-For (which the client
writes), so changing that header on each request can't dodge the limit."""

from django.test import RequestFactory, SimpleTestCase

from nilaya.api import PerPrincipalThrottle


class ThrottleIdentityTests(SimpleTestCase):
    def ident(self, **meta):
        return PerPrincipalThrottle("600/m").get_ident(RequestFactory().get("/api/v3/x", **meta))

    def test_forwarded_for_is_ignored(self):
        a = self.ident(REMOTE_ADDR="203.0.113.7", HTTP_X_FORWARDED_FOR="1.1.1.1")
        b = self.ident(REMOTE_ADDR="203.0.113.7", HTTP_X_FORWARDED_FOR="2.2.2.2, 3.3.3.3")
        self.assertEqual(a, "203.0.113.7")
        self.assertEqual(b, "203.0.113.7")

    def test_real_ip_only_from_our_own_proxy(self):
        self.assertEqual(self.ident(REMOTE_ADDR="127.0.0.1", HTTP_X_REAL_IP="198.51.100.4"), "198.51.100.4")
        self.assertEqual(self.ident(REMOTE_ADDR="203.0.113.7", HTTP_X_REAL_IP="198.51.100.4"), "203.0.113.7")
