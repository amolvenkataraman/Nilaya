"""V2 profile parity: other people's profiles, profile picture upload, password change."""

import base64
import io

from django.test import TestCase
from PIL import Image

from nilaya.users.models import ComptechUser


def png_bytes():
    buf = io.BytesIO()
    Image.new("RGB", (8, 8), "teal").save(buf, "PNG")
    return buf.getvalue()


class ProfileApiTests(TestCase):
    def setUp(self):
        self.me = ComptechUser.objects.create_user("cat", password="old-pass-123", first_name="Cat")
        ComptechUser.objects.create_user("dan", password="pw", first_name="Dan", description="Hi")
        self.client.force_login(self.me)

    def test_profile_picture_upload_and_others_profiles(self):
        url = "data:image/png;base64," + base64.b64encode(png_bytes()).decode()
        r = self.client.post("/api/v2/me/picture", {"data_url": url}, content_type="application/json")
        self.assertEqual(r.status_code, 200, r.content)
        self.assertTrue(r.json()["profile_picture"].endswith(".jpg"))
        bad = self.client.post("/api/v2/me/picture", {"data_url": "data:image/png;base64,bm90IGFuIGltYWdl"},
                               content_type="application/json")
        self.assertEqual(bad.status_code, 400)
        dan = self.client.get("/api/v2/users/dan").json()
        self.assertEqual((dan["username"], dan["name"], dan["description"]), ("dan", "Dan", "Hi"))
        self.assertNotIn("email", dan)
        self.assertEqual(self.client.get("/api/v2/users/nobody").status_code, 404)

    def test_password_change_checks_the_old_one_and_keeps_you_signed_in(self):
        r = self.client.post("/api/v2/me/password", {"old": "wrong", "new": "N3w-strong-pass!"}, content_type="application/json")
        self.assertEqual(r.status_code, 400)
        r = self.client.post("/api/v2/me/password", {"old": "old-pass-123", "new": "N3w-strong-pass!"}, content_type="application/json")
        self.assertEqual(r.status_code, 204)
        self.assertEqual(self.client.get("/api/v2/me").status_code, 200)  # session kept
        self.me.refresh_from_db()
        self.assertTrue(self.me.check_password("N3w-strong-pass!"))

    def test_a_new_password_signs_out_phones_and_other_browsers_but_keeps_hand_made_keys(self):
        from django.test import Client

        from nilaya.apikeys.models import ApiKey, Device
        device, device_token = Device.issue(self.me, "Pixel 8")
        _, phone_key = device.app_key("tasks")
        _, script_key = ApiKey.issue(self.me, "script", ["tasks:read"])
        laptop = Client()
        laptop.force_login(self.me)
        tasks = lambda key: Client().get("/api/v2/tasks/", HTTP_AUTHORIZATION=f"Bearer {key}").status_code
        self.assertEqual((tasks(phone_key), tasks(script_key), laptop.get("/api/v2/me").status_code), (200, 200, 200))

        r = self.client.post("/api/v2/me/password", {"old": "old-pass-123", "new": "N3w-strong-pass!"}, content_type="application/json")
        self.assertEqual(r.status_code, 204)
        self.assertIsNone(Device.from_token(device_token))
        self.assertEqual(tasks(phone_key), 401)
        self.assertEqual(tasks(script_key), 200)
        self.assertEqual(laptop.get("/api/v2/me").status_code, 401)
        self.assertEqual(self.client.get("/api/v2/me").status_code, 200)  # this browser stays signed in

        device, _ = Device.issue(self.me, "Pixel 8")
        self.me.check_password("N3w-strong-pass!")  # a hash upgrade isn't a new password
        self.assertTrue(Device.objects.filter(pk=device.pk).exists())

    def test_username_change_checks_format_and_clashes(self):
        patch = lambda name: self.client.patch("/api/v2/me", {"username": name}, content_type="application/json")
        self.assertEqual(patch("DAN").status_code, 400)  # taken (folded to dan)
        for bad in ("no spaces", "cat.2", "cat_2", "cat-2", "cat@home", "cat+1", "çat"):
            r = patch(bad)
            self.assertEqual(r.status_code, 400, bad)
            self.assertIn("lowercase letters and digits", r.json()["detail"])
        self.assertEqual(patch(" Cat2 ").json()["username"], "cat2")  # capitals are folded, not refused
        me = self.client.get(f"/api/v2/users/{self.me.id}").json()  # by id too
        self.assertEqual((me["username"], me["is_staff"]), ("cat2", False))


class UsernameRuleTests(TestCase):
    """Usernames are a-z and 0-9, stored lowercase: they become username@domain addresses once servers federate."""

    def test_new_users_are_stored_lowercase_and_sign_in_with_any_case(self):
        eve = ComptechUser.objects.create_user("Eve", password="pw-123456")
        self.assertEqual(eve.username, "eve")
        for typed in ("eve", "EVE", " Eve "):
            r = self.client.post("/api/v2/auth/login", {"username": typed, "password": "pw-123456"},
                                 content_type="application/json")
            self.assertEqual(r.status_code, 200, typed)
            self.client.logout()

    def test_the_field_and_admin_forms_refuse_other_characters(self):
        from django.core.exceptions import ValidationError

        for bad in ("a.b", "a_b", "a-b", "a@b", "a+b", "é", "ａ", "A"):
            with self.assertRaises(ValidationError, msg=bad):
                ComptechUser.username_validator(bad)
        ComptechUser.username_validator("amol2")

        from nilaya.users.admin import CTUAdmin

        Form = CTUAdmin.add_form
        data = {"password1": "a-long-pass-123", "password2": "a-long-pass-123"}
        self.assertFalse(Form({**data, "username": "amol.v"}).is_valid())
        form = Form({**data, "username": "Zed"})
        self.assertTrue(form.is_valid(), form.errors)
        self.assertEqual(form.save().username, "zed")

    def test_migration_lowercases_what_it_safely_can(self):
        import contextlib
        import importlib
        import io

        from django.apps import apps

        migration = importlib.import_module("nilaya.users.migrations.0007_username_rules")
        for name in ("Fay", "GUS", "gus", "hal.9", "ok1"):
            ComptechUser.objects.create(username=name)  # as old rows are: create() doesn't normalise
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            migration.lowercase_usernames(apps, None)
        names = set(ComptechUser.objects.values_list("username", flat=True))
        self.assertEqual(names, {"fay", "GUS", "gus", "hal.9", "ok1"})  # GUS would clash with gus: left
        self.assertIn("GUS, hal.9", out.getvalue())


class SignInTests(TestCase):
    """POST /api/v2/auth/login and /logout: CSRF, safe next, failure limit."""

    def setUp(self):
        from django.core.cache import cache
        from django.test import Client

        from unittest import mock

        from nilaya.testing import built_app
        cache.clear()
        self.enterContext(built_app())
        # Mid-window and still: a 15-minute window ending during a test would reset the address counts.
        self.enterContext(mock.patch("nilaya.users.auth_api.time.time", return_value=1_800_000_450.0))
        ComptechUser.objects.create_user("eve", password="right-pass-1")
        self.client = Client(enforce_csrf_checks=True)
        self.client.get("/login")  # sets the CSRF cookie

    def post(self, path, body=None, csrf=True):
        headers = {"HTTP_X_CSRFTOKEN": self.client.cookies["csrftoken"].value} if csrf else {}
        return self.client.post(path, body or {}, content_type="application/json", **headers)

    def test_sign_in_needs_csrf_and_only_goes_to_paths_on_this_site(self):
        creds = {"username": "eve", "password": "right-pass-1"}
        self.assertEqual(self.post("/api/v2/auth/login", creds, csrf=False).status_code, 403)
        for nxt, expected in (("/tasks?view=today", "/tasks?view=today"), ("//evil.example/x", "/evil.example/x"),
                              ("/\\evil.example", "/evil.example"), ("/\t/evil.example", "/evil.example"),
                              ("https://evil.example/", "/"), ("javascript:alert(1)", "/")):
            r = self.post("/api/v2/auth/login", {**creds, "next": nxt})
            self.assertEqual((r.status_code, r.json()["next"]), (200, expected), nxt)
        self.assertEqual(self.client.get("/api/v2/me").status_code, 200)
        self.assertEqual(self.post("/api/v2/auth/logout").status_code, 204)
        self.assertEqual(self.client.get("/api/v2/me").status_code, 401)

    def login(self, username, password, ip, **extra):  # signing in rotates the CSRF token, so read it each time
        return self.client.post("/api/v2/auth/login", {"username": username, "password": password},
                                content_type="application/json",
                                HTTP_X_CSRFTOKEN=self.client.cookies["csrftoken"].value, HTTP_X_REAL_IP=ip, **extra)

    def test_remote_failures_lock_the_account_remotely_but_never_at_home(self):
        from django.core.cache import cache

        from nilaya.users.auth_api import USER_FAIL_LIMIT
        botnet = [f"203.0.113.{i}" for i in range(USER_FAIL_LIMIT)]  # one guess each: no address limit trips
        for ip in botnet:
            self.assertEqual(self.login("eve", "x", ip).status_code, 400)
        r = self.login("EVE", "right-pass-1", "198.51.100.2")  # any remote address, even with the password
        self.assertEqual(r.status_code, 429)
        self.assertIn("this account", r.json()["detail"])
        self.assertEqual(int(r["Retry-After"]), 60)
        for home in ("192.168.1.20", "10.0.0.5", "100.101.102.103", "fd00::5"):  # LAN and Tailscale
            self.assertEqual(self.login("eve", "right-pass-1", home).status_code, 200, home)

        cache.delete("login-fail-user:remote:eve:until")  # the wait passes ...
        self.assertEqual(self.login("eve", "x", botnet[0]).status_code, 400)  # ... and the next failure waits twice as long
        self.assertEqual(int(self.login("eve", "x", botnet[0])["Retry-After"]), 120)

    def test_local_addresses_skip_the_address_limit_but_not_the_account_limit(self):
        from nilaya.users.auth_api import IP_FAIL_LIMIT, USER_FAIL_LIMIT
        self.assertGreater(USER_FAIL_LIMIT - 1, IP_FAIL_LIMIT)
        for _ in range(USER_FAIL_LIMIT - 1):
            self.assertEqual(self.login("eve", "x", "192.168.1.20").status_code, 400)
        self.assertEqual(self.login("eve", "right-pass-1", "192.168.1.20").status_code, 200)  # clears the count
        for _ in range(USER_FAIL_LIMIT):
            self.assertEqual(self.login("eve", "x", "192.168.1.20").status_code, 400)
        self.assertEqual(self.login("eve", "right-pass-1", "192.168.1.21").status_code, 429)
        self.assertEqual(self.login("eve", "right-pass-1", "198.51.100.2").status_code, 200)  # remote count is apart

    def test_the_client_address_comes_only_from_trusted_proxies(self):
        from django.test import RequestFactory, override_settings

        from nilaya.users.auth_api import IP_FAIL_LIMIT, client_ip, is_local
        get = lambda peer, real=None: RequestFactory().get("/", REMOTE_ADDR=peer, **({"HTTP_X_REAL_IP": real} if real else {}))
        self.assertEqual(client_ip(get("127.0.0.1", "203.0.113.5")), "203.0.113.5")  # nginx on this machine
        self.assertEqual(client_ip(get("198.51.100.2", "192.168.1.20")), "198.51.100.2")  # anyone else's header
        self.assertFalse(is_local("127.0.0.1"))  # the proxy itself, without naming the client: could be anyone
        with override_settings(TRUSTED_PROXIES=["172.18.0.0/16"]):  # nginx in Docker
            self.assertTrue(is_local(client_ip(get("172.18.0.2", "192.168.1.20"))))
            self.assertFalse(is_local(client_ip(get("172.18.0.2"))))  # the proxy's private address isn't exempt
            docker = {"REMOTE_ADDR": "172.18.0.2"}
            for _ in range(IP_FAIL_LIMIT):
                self.assertEqual(self.login("x", "x", "203.0.113.5", **docker).status_code, 400)
            self.assertEqual(self.login("eve", "right-pass-1", "203.0.113.5", **docker).status_code, 429)  # that visitor waits,
            self.assertEqual(self.login("eve", "right-pass-1", "198.51.100.7", **docker).status_code, 200)  # not everyone

    def test_failures_are_also_limited_per_address_across_usernames(self):
        from nilaya.users.auth_api import IP_FAIL_LIMIT
        sprayer, other, login = "203.0.113.7", "198.51.100.2", self.login
        for i in range(IP_FAIL_LIMIT - 1):  # one guess per name: the per-account limit never trips
            self.assertEqual(login(f"user{i}", "x", sprayer).status_code, 400)
        self.assertEqual(login("eve", "right-pass-1", sprayer).status_code, 200)  # a success doesn't count
        self.assertEqual(login("last", "x", sprayer).status_code, 400)
        r = login("eve", "right-pass-1", sprayer)
        self.assertEqual(r.status_code, 429)
        self.assertGreater(int(r["Retry-After"]), 0)
        self.assertIn("your network", r.json()["detail"])
        self.assertEqual(login("eve", "right-pass-1", other).status_code, 200)  # another address is unaffected


class PreferencesTests(TestCase):
    """Defaults until changed; only changes are stored; the day start moves late-night moments to the day before."""

    def setUp(self):
        self.user = ComptechUser.objects.create_user("pat", password="pw")
        self.client.force_login(self.user)

    def patch(self, **body):
        return self.client.patch("/api/v2/me/preferences", body, content_type="application/json")

    def test_defaults_changes_and_reset(self):
        p = self.client.get("/api/v2/me").json()["preferences"]
        self.assertEqual((p["week_start"], p["day_starts_at"], p["quiet_hours"]["enabled"]), (0, "05:00:00", False))
        self.assertEqual(self.patch(week_start=1, quiet_hours={"enabled": True, "start": "23:00", "end": "07:00"}).status_code, 200)
        self.user.refresh_from_db()
        self.assertEqual(self.user.preferences, {"week_start": 1, "quiet_hours": {"enabled": True, "start": "23:00:00", "end": "07:00:00"}})
        self.patch(week_start=None)  # back to the default: no longer stored
        self.user.refresh_from_db()
        self.assertNotIn("week_start", self.user.preferences)

    def test_invalid_values_are_rejected(self):
        self.assertEqual(self.patch(day_starts_at="13:00").status_code, 400)
        self.assertEqual(self.patch(work_start="18:00", work_end="09:00").status_code, 400)
        self.assertEqual(self.patch(units="furlongs").status_code, 422)

    def test_day_start(self):
        import datetime

        import pytz

        from nilaya.users import preferences
        tz = pytz.timezone("America/Toronto")
        late = tz.localize(datetime.datetime(2026, 7, 5, 1, 30))
        self.assertEqual(preferences.local_day(self.user, late, tz), datetime.date(2026, 7, 4))
        start, end = preferences.day_bounds(self.user, datetime.date(2026, 7, 4), tz)
        self.assertEqual((start.hour, end - start), (5, datetime.timedelta(days=1)))
