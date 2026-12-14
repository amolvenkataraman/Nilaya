"""Two-step sign-in (users/two_factor.py): turning it on and off, the code step of both sign-ins, recovery codes,
replays, remembered browsers, the wrong-code limit and an admin's reset."""

import base64
from unittest import mock

from django.conf import settings
from django.core.cache import cache
from django.test import Client, TestCase, override_settings

from nilaya.notifications.models import Notification

from nilaya.users import two_factor
from nilaya.users.models import ComptechUser, TwoFactor

NOW = 1_800_000_015.0  # mid-step, mid-window: a step or a limit window ending during a test would move the codes
PASSWORD = "right-pass-1"
REMOTE, HOME = {"HTTP_X_REAL_IP": "203.0.113.9"}, {"HTTP_X_REAL_IP": "192.168.1.20"}


@override_settings(TWO_FACTOR_KEY="test-only-key")
class TwoFactorTests(TestCase):
    def setUp(self):
        cache.clear()
        self.now = NOW
        self.enterContext(mock.patch("time.time", side_effect=lambda: self.now))  # codes, limits and signed cookies
        self.eve = ComptechUser.objects.create_user("eve", password=PASSWORD)

    # ------------------------------------------------------------ helpers

    def code(self, key, steps_on=0):
        return two_factor.code_at(key, int(self.now // 30) + steps_on)

    def next_step(self):
        self.now += 30

    def enrol(self, client=None):
        """Turns it on for eve through the API; returns the authenticator's key and the recovery codes."""
        client = client or self.browser()
        setup = client.post("/api/v2/me/2fa/setup").json()
        key = base64.b32decode(setup["key"].replace(" ", ""))
        r = client.post("/api/v2/me/2fa/enable", {"code": self.code(key), "password": PASSWORD}, content_type="application/json")
        self.assertEqual(r.status_code, 201, r.content)
        self.next_step()  # the code that turned it on is used up
        return key, r.json()["codes"]

    def browser(self):
        client = Client()
        client.force_login(self.eve)
        return client

    def login(self, client, code="", remember=False, ip=REMOTE):
        return client.post("/api/v2/auth/login", {"username": "eve", "password": PASSWORD, "code": code, "remember": remember},
                           content_type="application/json", **ip)

    def phone(self, code=""):
        return Client().post("/api/v2/devices/sign-in", {"username": "eve", "password": PASSWORD, "device_name": "Pixel",
                                                         "app": "tasks", "code": code}, content_type="application/json", **REMOTE)

    def titles(self):
        return list(Notification.objects.filter(user=self.eve).values_list("title", flat=True))

    # ------------------------------------------------------------ tests

    @override_settings(TWO_FACTOR={**settings.TWO_FACTOR, "digits": 8})
    def test_codes_match_rfc_6238(self):
        key = b"12345678901234567890"
        for t, code in ((59, "94287082"), (1111111109, "07081804"), (1234567890, "89005924"), (2000000000, "69279037")):
            self.assertEqual(two_factor.code_at(key, t // 30), code)

    def test_turning_it_on_needs_a_code_from_the_new_key_and_the_password(self):
        client = self.browser()
        self.assertEqual(client.get("/api/v2/me/2fa").json(),
                         {"available": True, "enabled": False, "enabled_on": None, "recovery_codes_left": 0, "trust_days": 30})
        setup = client.post("/api/v2/me/2fa/setup").json()
        self.assertTrue(setup["qr"].startswith("data:image/svg+xml"))
        self.assertTrue(setup["uri"].startswith("otpauth://totp/Nilaya:eve@"))
        key = base64.b32decode(setup["key"].replace(" ", ""))
        enable = lambda code, password=PASSWORD: client.post("/api/v2/me/2fa/enable", {"code": code, "password": password},
                                                             content_type="application/json")
        self.assertEqual(enable(self.code(key), "wrong").status_code, 400)
        self.assertEqual(enable(self.code(key, 5)).status_code, 400)  # too far from now
        self.assertFalse(TwoFactor.objects.exists())
        r = enable(" " + self.code(key)[:3] + " " + self.code(key)[3:])  # pasted with a space
        self.assertEqual(r.status_code, 201)
        codes = r.json()["codes"]
        self.assertEqual(len(codes), 10)
        self.assertRegex(codes[0], r"^[2-9a-hjkmnp-z]{5}-[2-9a-hjkmnp-z]{5}$")
        row = TwoFactor.objects.get()
        self.assertNotIn(setup["key"].replace(" ", ""), row.secret)  # stored encrypted
        self.assertNotIn(codes[0].replace("-", ""), str(row.recovery_codes))  # and hashed
        self.assertEqual(client.post("/api/v2/me/2fa/setup").status_code, 400)  # already on
        self.assertEqual(client.get("/api/v2/me/2fa").json()["recovery_codes_left"], 10)
        self.assertIn("Two-step sign-in turned on", self.titles())

    def test_browser_sign_in_asks_for_a_code_and_each_code_works_once(self):
        key, _ = self.enrol()
        client = Client()
        r = self.login(client)
        self.assertEqual(r.status_code, 403)
        self.assertEqual((r.json()["code_required"], r.json()["trust_days"]), (True, 30))
        self.assertEqual(client.get("/api/v2/me").status_code, 401)  # the password alone signs no one in
        self.assertEqual(self.login(client, "000000").status_code, 403)
        code = self.code(key)
        self.assertEqual(self.login(client, code).status_code, 200)
        self.assertEqual(client.get("/api/v2/me").status_code, 200)
        self.assertEqual(self.login(Client(), code).status_code, 403)  # seen over a shoulder: already used
        self.assertEqual(self.login(Client(), self.code(key, -1)).status_code, 403)  # and so is anything older
        self.next_step()
        self.assertEqual(self.login(Client(), self.code(key)).status_code, 200)

    def test_recovery_codes_work_once_and_new_ones_replace_them(self):
        _, codes = self.enrol()
        self.assertEqual(self.login(Client(), codes[0].upper()).status_code, 200)  # any case
        self.assertEqual(self.login(Client(), codes[0]).status_code, 403)
        self.assertEqual(self.browser().get("/api/v2/me/2fa").json()["recovery_codes_left"], 9)
        self.assertIn("A recovery code was used to sign in", self.titles())

        client = self.browser()
        r = client.post("/api/v2/me/2fa/recovery-codes", {"password": "wrong"}, content_type="application/json")
        self.assertEqual(r.status_code, 400)
        fresh = client.post("/api/v2/me/2fa/recovery-codes", {"password": PASSWORD}, content_type="application/json").json()["codes"]
        self.assertEqual(self.login(Client(), codes[1]).status_code, 403)
        self.assertEqual(self.login(Client(), fresh[0].replace("-", "")).status_code, 200)

    def test_remembered_browsers_skip_the_code_until_the_password_changes_or_it_is_turned_off(self):
        key, _ = self.enrol()
        laptop = Client()
        r = self.login(laptop, self.code(key), remember=True)
        cookie = next(c for c in r.cookies.values() if c.key.startswith("nilaya_trust_"))
        self.assertEqual((cookie["path"], cookie["httponly"], cookie["max-age"]), ("/api/v2/auth/", True, 30 * 86400))
        laptop.post("/api/v2/auth/logout")
        self.assertEqual(self.login(laptop).status_code, 200)  # no code asked
        self.assertEqual(self.login(Client()).status_code, 403)  # another browser is still asked

        forged = Client()
        forged.cookies[cookie.key] = cookie.value[:-1] + ("A" if cookie.value[-1] != "A" else "B")
        self.assertEqual(self.login(forged).status_code, 403)

        self.now += 31 * 86400  # remembered for 30 days
        self.assertEqual(self.login(laptop).status_code, 403)
        self.now -= 31 * 86400

        self.eve.set_password("N3w-strong-pass!")
        self.eve.save()
        r = laptop.post("/api/v2/auth/login", {"username": "eve", "password": "N3w-strong-pass!"}, content_type="application/json")
        self.assertEqual(r.status_code, 403)  # a new password forgets every browser

        self.eve.set_password(PASSWORD)
        self.eve.save()
        self.next_step()
        self.assertEqual(self.login(laptop, self.code(key), remember=True).status_code, 200)
        two_factor.turn_off(self.eve)
        self.eve.refresh_from_db()
        self.enrol()
        self.assertEqual(self.login(laptop).status_code, 403)  # turned off and on again: forgotten

    def test_wrong_codes_are_limited_apart_from_passwords_and_from_home(self):
        key, _ = self.enrol()
        limit = settings.TWO_FACTOR["fail_limit"]
        for _ in range(limit):
            self.assertEqual(self.login(Client(), "111111").status_code, 403)
        r = self.login(Client(), self.code(key))
        self.assertEqual(r.status_code, 429)
        self.assertIn("wrong codes", r.json()["detail"])
        self.assertEqual(int(r["Retry-After"]), 60)
        self.assertIsNone(cache.get("login-fail-user:remote:eve"))  # wrong codes aren't wrong passwords
        self.assertEqual(self.login(Client(), self.code(key), ip=HOME).status_code, 200)  # an attacker can't lock eve out at home
        self.assertEqual(self.titles().count("A wrong sign-in code was entered"), 1)  # told once an hour, not per guess

        cache.delete("login-fail-code:remote:%s:until" % self.eve.pk)  # the wait passes ...
        self.assertEqual(self.login(Client(), "111111").status_code, 403)  # ... and the next wrong code waits twice as long
        self.assertEqual(int(self.login(Client(), "111111")["Retry-After"]), 120)

    def test_phones_are_asked_once_and_other_credentials_are_unaffected(self):
        from nilaya.apikeys.models import ApiKey, Device

        device, device_token = Device.issue(self.eve, "Old phone")  # signed in before two-step sign-in was on
        _, script_key = ApiKey.issue(self.eve, "script", ["tasks:read", "me:write"])
        key, _ = self.enrol()
        r = self.phone()
        self.assertEqual((r.status_code, r.json()["code_required"]), (403, True))
        self.assertEqual(self.phone("123").status_code, 403)
        self.assertEqual(self.phone(self.code(key)).status_code, 201)
        app_key = Client().post("/api/v2/devices/app-key", {"device_token": device_token, "app": "habits"},
                                content_type="application/json")
        self.assertEqual(app_key.status_code, 201)  # existing device tokens keep working, without a code
        bearer = {"HTTP_AUTHORIZATION": f"Bearer {script_key}"}
        self.assertEqual(Client().get("/api/v2/tasks/", **bearer).status_code, 200)
        r = Client().post("/api/v2/me/2fa/disable", {"password": PASSWORD}, content_type="application/json", **bearer)
        self.assertEqual(r.status_code, 401)  # never with an API key
        self.assertTrue(TwoFactor.objects.exists())

    def test_turning_it_off_needs_the_password(self):
        key, _ = self.enrol()
        client = self.browser()
        off = lambda password: client.post("/api/v2/me/2fa/disable", {"password": password}, content_type="application/json")
        self.assertEqual(off("wrong").status_code, 400)
        self.assertEqual(off(PASSWORD).status_code, 204)
        self.assertFalse(TwoFactor.objects.exists())
        self.assertEqual(self.login(Client()).status_code, 200)
        self.assertIn("Two-step sign-in turned off", self.titles())

    def test_staff_reset_it_in_the_admin_and_it_is_logged(self):
        from django.contrib.admin.models import LogEntry
        from django.core.management import call_command

        self.enrol()
        admin = ComptechUser.objects.create_superuser("root", password="admin-pass-1", first_name="Ro")
        staff = Client()
        staff.force_login(admin)
        with self.assertLogs("nilaya.users.two_factor", "WARNING") as logs:
            r = staff.post("/admin/users/comptechuser/", {"action": "reset_two_factor", "_selected_action": [self.eve.pk]})
        self.assertIn("eve reset by Ro", logs.output[0])
        self.assertEqual(r.status_code, 302)
        self.assertFalse(TwoFactor.objects.exists())
        self.assertTrue(LogEntry.objects.filter(user=admin, object_id=str(self.eve.pk), change_message="Reset two-step sign-in").exists())
        self.assertIn("Two-step sign-in was reset", self.titles())

        self.enrol()
        with self.assertLogs("nilaya.users.two_factor", "WARNING"):
            call_command("reset_2fa", "EVE", stdout=mock.Mock())  # from the shell, for a locked-out admin
        self.assertFalse(TwoFactor.objects.exists())

    @override_settings(TWO_FACTOR_KEY="")
    def test_without_a_key_file_it_cannot_be_turned_on(self):
        client = self.browser()
        self.assertFalse(client.get("/api/v2/me/2fa").json()["available"])
        self.assertEqual(client.post("/api/v2/me/2fa/setup").status_code, 503)
