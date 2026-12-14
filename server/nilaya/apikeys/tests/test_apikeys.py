"""Per-app API keys: the key works only for its apps and access level, and can't manage keys."""

import datetime
import uuid

from django.test import TestCase
from django.utils import timezone

from nilaya.users.models import ComptechUser

from nilaya.apikeys.models import ApiKey, Device


class ApiKeyTests(TestCase):
    def setUp(self):
        self.user = ComptechUser.objects.create_user("kim", password="pw")
        self.client.force_login(self.user)
        r = self.client.post("/api/v2/keys/", {"name": "Phone shortcut", "scopes": ["tasks:write", "calendar:read"]},
                             content_type="application/json")
        self.assertEqual(r.status_code, 201)
        self.token = r.json()["token"]
        self.key_id = r.json()["key"]["id"]
        self.client.logout()

    def call(self, method, path, token=None, header="bearer", **body):
        headers = {}
        if token:
            headers = {"HTTP_AUTHORIZATION": f"Bearer {token}"} if header == "bearer" else {"HTTP_X_API_KEY": token}
        return getattr(self.client, method)(path, body or None, content_type="application/json", **headers)

    def test_cross_app_data_needs_that_apps_scope_too(self):
        self.client.force_login(self.user)
        r = self.client.post("/api/v2/keys/", {"name": "Map", "scopes": ["places:read"]}, content_type="application/json")
        self.client.logout()
        near = self.call("get", "/api/v2/places/photos-near?latitude=43.4&longitude=-80.5", r.json()["token"])
        self.assertEqual(near.status_code, 403)  # photo links need photos:read

    def test_allows_also_needs_a_signed_in_user_and_a_key_with_that_app(self):
        from django.contrib.auth.models import AnonymousUser
        from django.test import RequestFactory

        from nilaya.apikeys.auth import allows_also
        places_key, _ = ApiKey.issue(self.user, "Map", ["places:read"])
        both_key, _ = ApiKey.issue(self.user, "Map and photos", ["places:read", "photos:read"])
        for user, auth, allowed in ((AnonymousUser(), None, False), (self.user, self.user, True),
                                    (self.user, places_key, False), (self.user, both_key, True)):
            request = RequestFactory().get("/api/v2/places/stats")
            request.user, request.auth = user, auth
            self.assertEqual(allows_also(request, "photos"), allowed)
        self.assertFalse(allows_also(request, "photos", write=True))

    def test_token_is_shown_once_and_stored_hashed(self):
        key = ApiKey.objects.get()
        self.assertTrue(self.token.startswith("nly_"))
        self.assertNotIn(self.token, key.hashed)
        self.client.force_login(self.user)
        listed = self.client.get("/api/v2/keys/").json()
        self.assertNotIn("token", listed[0])
        self.assertEqual(listed[0]["prefix"], key.prefix)

    def test_scopes_are_enforced_per_app_and_access(self):
        self.assertEqual(self.call("get", "/api/v2/tasks/overview", self.token).status_code, 200)
        self.assertEqual(self.call("post", "/api/v2/tasks/quick", self.token, text="Buy milk").status_code, 201)
        self.assertEqual(self.call("get", "/api/v2/calendar/calendars", self.token, header="x-api-key").status_code, 200)
        self.assertEqual(self.call("post", "/api/v2/calendar/calendars", self.token, name="X").status_code, 403)
        self.assertEqual(self.call("get", "/api/v2/photos/summary", self.token).status_code, 403)

    def test_keys_made_before_the_rename_keep_working(self):
        from nilaya.apikeys.models import _digest
        key = ApiKey.objects.get()
        old = "old_" + self.token[4:]  # any earlier 3-letter prefix; the stored hash covers the whole token
        key.hashed = _digest(old)
        key.save(update_fields=["hashed"])
        self.assertEqual(self.call("get", "/api/v2/tasks/overview", old).status_code, 200)
        self.assertEqual(self.call("get", "/api/v2/tasks/overview", self.token).status_code, 401)

    def test_keys_cannot_manage_keys_and_bad_keys_are_rejected(self):
        self.assertEqual(self.call("get", "/api/v2/keys/", self.token).status_code, 401)
        self.assertEqual(self.call("get", "/api/v2/tasks/overview", self.token[:-2] + "xx").status_code, 401)
        self.assertEqual(self.call("get", "/api/v2/tasks/overview", "nonsense").status_code, 401)

    def test_revoked_expired_and_inactive_keys_stop_working(self):
        key = ApiKey.objects.get()
        key.expires_on = timezone.now() - datetime.timedelta(minutes=1)
        key.save()
        self.assertEqual(self.call("get", "/api/v2/tasks/overview", self.token).status_code, 401)
        key.expires_on = None
        key.save()
        self.client.force_login(self.user)
        self.assertEqual(self.client.delete(f"/api/v2/keys/{self.key_id}").status_code, 204)
        self.client.logout()
        self.assertEqual(self.call("get", "/api/v2/tasks/overview", self.token).status_code, 401)

    def test_creation_validates_scopes_and_records_use(self):
        self.client.force_login(self.user)
        bad = self.client.post("/api/v2/keys/", {"name": "x", "scopes": ["keys:write"]}, content_type="application/json")
        self.assertEqual(bad.status_code, 400)
        self.client.logout()
        self.call("get", "/api/v2/tasks/overview", self.token)
        self.assertIsNotNone(ApiKey.objects.get().last_used_on)

    def test_app_guides_follow_key_scopes(self):
        r = self.call("get", "/api/v2/tasks/guide.md", self.token)
        self.assertEqual(r.status_code, 200)
        self.assertIn("POST /api/v2/tasks/quick", r.content.decode())
        self.assertEqual(self.call("get", "/api/v2/photos/guide.md", self.token).status_code, 403)


class DeviceTests(TestCase):
    """Phone sign-in: one password entry per device, then a key per app, all revoked with the device."""

    def post(self, path, **body):
        return self.client.post(path, body, content_type="application/json")

    def test_sign_in_gives_app_keys_that_die_with_the_device(self):
        user = ComptechUser.objects.create_user("kim", password="pw")
        creds = {"username": "kim", "device_name": "Pixel 8", "app": "photos"}
        self.assertEqual(self.post("/api/v2/devices/sign-in", password="wrong", **creds).status_code, 400)
        signed = self.post("/api/v2/devices/sign-in", password="pw", **creds)
        self.assertEqual(signed.status_code, 201, signed.content)
        photos = {"HTTP_AUTHORIZATION": f"Bearer {signed.json()['token']}"}
        self.assertEqual(self.client.get("/api/v2/me", **photos).json()["username"], "kim")
        self.assertEqual(self.client.get("/api/v2/photos/summary", **photos).status_code, 200)
        self.assertEqual(self.client.get("/api/v2/tasks/overview", **photos).status_code, 403)  # its own app only

        # A second app trades the device token for its own key; asking again replaces that key.
        device_token = signed.json()["device_token"]
        first = self.post("/api/v2/devices/app-key", device_token=device_token, app="tasks").json()["token"]
        second = self.post("/api/v2/devices/app-key", device_token=device_token, app="tasks").json()["token"]
        self.assertEqual(self.client.get("/api/v2/tasks/overview", HTTP_AUTHORIZATION=f"Bearer {first}").status_code, 401)
        self.assertEqual(self.client.get("/api/v2/tasks/overview", HTTP_AUTHORIZATION=f"Bearer {second}").status_code, 200)
        # Neither credential can be used as the other, and an app key can't list devices.
        self.assertEqual(self.post("/api/v2/devices/app-key", device_token=second, app="photos").status_code, 401)
        self.assertEqual(self.client.get("/api/v2/me", HTTP_AUTHORIZATION=f"Bearer {device_token}").status_code, 401)
        self.assertEqual(self.client.get("/api/v2/devices/", **photos).status_code, 401)

        self.client.force_login(user)
        listed = self.client.get("/api/v2/devices/").json()
        self.assertEqual([(d["name"], d["apps"]) for d in listed], [("Pixel 8", ["photos", "tasks"])])
        self.assertEqual(self.client.get("/api/v2/keys/").json(), [])  # its keys are listed under the device only
        self.assertEqual(self.client.delete(f"/api/v2/devices/{listed[0]['id']}").status_code, 204)
        self.client.logout()
        self.assertEqual(self.client.get("/api/v2/photos/summary", **photos).status_code, 401)
        self.assertEqual(self.post("/api/v2/devices/app-key", device_token=device_token, app="photos").status_code, 401)

    def test_phone_photos_keys_are_read_only_and_signing_out_revokes_them(self):
        ComptechUser.objects.create_user("kim", password="pw")
        signed = self.post("/api/v2/devices/sign-in", username="kim", password="pw", device_name="Pixel 8", app="photos").json()
        photos = {"HTTP_AUTHORIZATION": f"Bearer {signed['token']}"}
        have = self.client.post("/api/v2/photos/have", {"md5": ["a" * 32]}, content_type="application/json", **photos)
        self.assertEqual(have.status_code, 200)  # a lookup, though sent as POST
        hide = self.client.post("/api/v2/photos/hide", {"ids": [str(uuid.uuid4())], "hidden": True},
                                content_type="application/json", **photos)
        self.assertEqual(hide.status_code, 403)

        for _ in range(2):  # signing out again (e.g. a retry) also answers 204
            self.assertEqual(self.post("/api/v2/devices/sign-out", device_token=signed["device_token"]).status_code, 204)
        self.assertEqual(self.client.get("/api/v2/photos/summary", **photos).status_code, 401)
        self.assertFalse(Device.objects.exists())

    def test_sign_in_failures_are_limited_per_address(self):
        from django.core.cache import cache

        from unittest import mock

        from nilaya.users.auth_api import IP_FAIL_LIMIT
        cache.clear()
        self.enterContext(mock.patch("nilaya.users.auth_api.time.time", return_value=1_800_000_450.0))  # mid-window
        ComptechUser.objects.create_user("kim", password="pw")
        ip = {"HTTP_X_REAL_IP": "203.0.113.9"}
        body = {"device_name": "Pixel 8", "app": "photos", "password": "x"}
        for i in range(IP_FAIL_LIMIT):
            r = self.client.post("/api/v2/devices/sign-in", {**body, "username": f"user{i}"}, content_type="application/json", **ip)
            self.assertEqual(r.status_code, 400)
        r = self.client.post("/api/v2/devices/sign-in", {**body, "username": "kim", "password": "pw"},
                             content_type="application/json", **ip)
        self.assertEqual(r.status_code, 429)
        self.assertIn("Retry-After", r)
