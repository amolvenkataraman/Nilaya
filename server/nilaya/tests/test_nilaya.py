"""The app is served at / (nilaya/spa.py): public and private routes, old-URL redirects, headers."""

import json
import re

from django.test import TestCase

from nilaya.users.models import User

from nilaya.testing import built_app


class SpaTests(TestCase):
    def setUp(self):
        self.enterContext(built_app())

    def test_private_routes_need_sign_in_and_public_ones_do_not(self):
        r = self.client.get("/tasks/", {"task": "x"})
        self.assertRedirects(r, "/login?next=/tasks/%3Ftask%3Dx", fetch_redirect_response=False)
        for path in ("/login", "/register", "/calendar/public/3/", "/calendar/countdown/x/start/",
                     "/calendar/availability/ann/", "/shared/albums/0b7e9d3c-1b5e-4c55-9a0e-6a1e2b3c4d5e"):
            r = self.client.get(path)
            self.assertEqual(r.status_code, 200, path)
            self.assertContains(r, '<meta name="nilaya-session" content="0">')
        self.assertIn("csrftoken", r.cookies)  # the sign-in form posts with it
        self.assertEqual(r["Cache-Control"], "no-cache")
        self.assertIn("script-src 'self'", r["Content-Security-Policy"])
        self.assertEqual(self.client.get("/photos/upload/").status_code, 404)  # removed upload portal
        self.client.force_login(User.objects.create_user("amy", password="pw"))
        self.assertContains(self.client.get("/places"), '<meta name="nilaya-session" content="1">')
        # What's on: a JSON block (data, never run, so the CSP needs nothing more), each app with its menu entry.
        page = self.client.get("/places").content.decode()
        block = re.search(r'<script id="nilaya-apps" type="application/json">(.*?)</script>', page)
        on = json.loads(block[1])
        places = next(a for a in on["apps"] if a["id"] == "places")
        self.assertEqual(places["name"], "Places")
        self.assertEqual(places["routes"], ["places"])
        self.assertEqual(places["nav"]["label"], "Places")
        self.assertIn("integrations", on)
        self.assertIn("shared", on)
        self.assertEqual(self.client.get("/photos/upload").status_code, 404)

    def test_old_urls_redirect_to_their_routes_with_the_query(self):
        album = "0b7e9d3c-1b5e-4c55-9a0e-6a1e2b3c4d5e"
        for old, new in (("/app/", "/"), ("/app/tasks?view=today", "/tasks?view=today"),
                         ("/accounts/login/?next=/habits/", "/login?next=%2Fhabits%2F"), ("/map/", "/places"),
                         ("/settings/api-keys/", "/settings#set-api"), ("/photos/day/2024/3/9/", "/photos/day/2024-03-09"),
                         (f"/photos/?album={album}&date=2024-01-01", f"/shared/albums/{album}?date=2024-01-01"),
                         ("/photos/superlatives/biggest-raw/", "/photos/superlatives?cat=biggest-raw"),
                         ("/photos/geoguessr_ent/", "/photos/locate"), ("/accounts/profile/dan/", "/users/dan")):
            self.assertRedirects(self.client.get(old), new, status_code=301, fetch_redirect_response=False)

    def test_redirects_never_leave_the_site(self):
        from nilaya.utils import local_path
        for path in ("/app//evil.com", "/app/%2F%2Fevil.com", "/app/\\evil.com", "/app/%5Cevil.com",
                     "/app/%2F%5Cevil.com", "/app//%09/evil.com", "/app/%09//evil.com"):
            r = self.client.get(path)
            self.assertEqual(r.status_code, 301, path)
            self.assertIn(r["Location"], ("/evil.com", "/"), path)
        for url, expected in (("/tasks?a=//b", "/tasks?a=//b"), ("//evil.com", "/evil.com"), ("/\\evil.com", "/evil.com"),
                              ("\\/evil.com", "/evil.com"), ("/\t/evil.com", "/evil.com"), ("/a\nb", "/"),
                              ("https://evil.com", "/"), ("javascript:alert(1)", "/"), ("", "/")):
            self.assertEqual(local_path(url), expected, repr(url))

    def test_reserved_prefixes_are_never_the_app(self):
        for path in ("/api/v3/nope", "/feeds/nope.ics", "/static/nope.js", "/.well-known/x", "/.well-known/ocm",
                     "/.well-known/nilaya", "/ocm", "/ocm/shares", "/ocm-provider", "/ocm-provider/"):  # federation's
            self.assertEqual(self.client.get(path).status_code, 404, path)
        self.assertEqual(self.client.get("/admin/").status_code, 302)  # to the sign-in page

    def test_production_cookies_are_https_only(self):
        from django.conf import settings

        from nilaya.config import REPO_DIR, Config
        example = Config(REPO_DIR / "deploy" / "nilaya.example.toml")  # the local test instance runs on plain http
        self.assertIs(example.get("site", "secure_cookies", True), True)
        with self.settings(CSRF_COOKIE_SECURE=True):
            self.assertEqual(settings.SECURE_PROXY_SSL_HEADER, ("HTTP_X_FORWARDED_PROTO", "https"))
            r = self.client.get("/login", HTTP_X_FORWARDED_PROTO="https")  # what nginx sends
            self.assertTrue(r.wsgi_request.is_secure())
            self.assertTrue(r.cookies["csrftoken"]["secure"])

    def test_the_admin_signs_in_through_the_app_and_still_needs_staff(self):
        r = self.client.get("/admin/", follow=True)
        self.assertEqual(r.redirect_chain[-1], ("/login?next=/admin/", 302))
        for nxt in ("//evil.com", "https://evil.com/", "/tasks"):  # only somewhere in the admin
            r = self.client.get("/admin/login/", {"next": nxt})
            self.assertRedirects(r, "/login?next=/admin/", fetch_redirect_response=False)
        self.assertRedirects(self.client.get("/admin/password_change/"), "/settings#set-password",
                             fetch_redirect_response=False)

        self.client.force_login(User.objects.create_user("amy", password="pw"))
        r = self.client.get("/admin/", follow=True)  # signed in, not staff: refused, not sent round again
        self.assertEqual(r.status_code, 403)

        self.client.force_login(User.objects.create_user("root", password="pw", is_staff=True, is_superuser=True))
        self.assertEqual(self.client.get("/admin/").status_code, 200)
        self.assertRedirects(self.client.get("/admin/login/", {"next": "/admin/users/"}), "/admin/users/",
                             fetch_redirect_response=False)
        self.assertEqual(self.client.post("/admin/logout/").status_code, 200)
        self.assertEqual(self.client.get("/api/v3/me").status_code, 401)
