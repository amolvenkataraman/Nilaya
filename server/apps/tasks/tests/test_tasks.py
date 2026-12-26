"""Tasks: quick-add parsing, recurring, kanban done-sync, WIP limits, sharing roles, Inbox."""

import datetime
from datetime import datetime as _dt
from zoneinfo import ZoneInfo

dt_parse = _dt.fromisoformat

from django.test import TestCase

from apps.tasks.models import Task
from nilaya.users.models import User

from apps.tasks.service import parse_quick_add

TZ = ZoneInfo("America/Toronto")
NOW = datetime.datetime(2026, 11, 4, 21, 0).replace(tzinfo=TZ)  # a Wednesday evening


class QuickAddTests(TestCase):
    def test_tokens_dates_and_repeats(self):
        cases = {
            "Pay rent tomorrow 5pm *bills +Home !3 every month":
                ("Pay rent", "2026-11-05 17:00", ["bills"], "Home", 15, "monthly", None),
            'Buy milk *"grocery run" +"Side Projects"': ("Buy milk", None, ["grocery run"], "Side Projects", None, "", None),
            "Call mom fri": ("Call mom", "2026-11-06 23:59", [], None, None, "", None),
            "Dentist Nov 20 at 3:30pm": ("Dentist", "2026-11-20 15:30", [], None, None, "", None),
            "Ship at 8pm": ("Ship", "2026-11-05 20:00", [], None, None, "", None),  # past today -> tomorrow
            "Gym every 2 days": ("Gym", "2026-11-04 23:59", [], None, None, "after_due", 172800),
            "Just a title": ("Just a title", None, [], None, None, "", None),
            "Call grandma tonight": ("Call grandma", "2026-11-04 20:00", [], None, None, "", None),
        }
        for text, (title, due, labels, project, prio, mode, every) in cases.items():
            with self.subTest(text=text):
                r = parse_quick_add(text, TZ, NOW)
                self.assertEqual((r["title"], r["due"] and r["due"].strftime("%Y-%m-%d %H:%M"), r["labels"], r["project"],
                                  r["priority"], r["repeat"], r["repeat_every_s"]),
                                 (title, due, labels, project, prio, mode, every))


class TaskApiTests(TestCase):
    def setUp(self):
        self.owner = User.objects.create_user("own", password="pw")
        self.other = User.objects.create_user("oth", password="pw")
        self.client.force_login(self.owner)

    def post(self, path, body=None, user=None):
        if user:
            self.client.force_login(user)
        return self.client.post(f"/api/v3/tasks/{path}", body or {}, content_type="application/json")

    def test_creator_loses_edit_rights_when_made_read_only(self):
        from apps.tasks.models import Member
        p = self.post("projects", {"name": "Shared"}).json()
        Member.objects.create(project_id=p["id"], user=self.other, role="write")
        t = self.post("", {"title": "Mine", "project_id": p["id"]}, user=self.other).json()
        Member.objects.filter(project_id=p["id"], user=self.other).update(role="read")
        r = self.client.patch(f"/api/v3/tasks/{t['id']}", {"title": "Changed"}, content_type="application/json")
        self.assertIn(r.status_code, (403, 404))

    def test_import_keeps_completion_and_creation_dates(self):
        p = self.post("projects", {"name": "From Vikunja"}).json()
        t = self.post("", {"title": "Old done task", "project_id": p["id"], "done": True, "done_at": "2025-03-04T10:00:00Z",
                           "created_at": "2025-02-01T09:00:00Z", "end": "2025-03-05T10:00:00Z", "import_ref": "vikunja:#12"}).json()
        self.assertEqual((t["done"], t["done_at"][:10], t["created_at"][:10], t["import_ref"]), (True, "2025-03-04", "2025-02-01", "vikunja:#12"))
        self.assertEqual(self.client.get("/api/v3/tasks/overview").json()["done_today"], 0)  # history isn't "done today"
        r = self.client.patch(f"/api/v3/tasks/{t['id']}", {"done_at": "2025-03-06T10:00:00Z"}, content_type="application/json").json()
        self.assertEqual(r["done_at"][:10], "2025-03-06")
        bad = self.post("", {"title": "Future", "done": True, "done_at": "2999-01-01T00:00:00Z"})
        self.assertEqual(bad.status_code, 400)

    def test_orphan_tasks_land_in_the_inbox(self):
        Task.objects.create(owner=self.owner, title="From the calendar")
        inbox = self.client.get("/api/v3/tasks/overview").json()["inbox_id"]
        self.assertEqual(str(Task.objects.get().project_id), inbox)

    def test_reorder_and_quick_add_into_a_column(self):
        p = self.post("projects", {"name": "Board"}).json()
        task, doing, done = self.client.get(f"/api/v3/tasks/projects/{p['id']}/buckets").json()
        q = self.post("quick", {"text": "Fix bug tomorrow !3", "project_id": p["id"], "bucket_id": doing["id"]}).json()
        self.assertEqual((q["bucket_id"], q["priority"]), (doing["id"], 15))
        a, b = self.post("", {"title": "A", "project_id": p["id"]}).json(), self.post("", {"title": "B", "project_id": p["id"]}).json()
        self.post(f"projects/{p['id']}/reorder", {"ids": [b["id"], q["id"], a["id"]]})
        order = [t["title"] for t in self.client.get(f"/api/v3/tasks/?project={p['id']}&sort=position").json()["items"]]
        self.assertEqual(order, ["B", "Fix bug", "A"])

    def test_renaming_a_label_to_one_you_have_is_refused(self):
        self.post("labels", {"name": "home"})
        work = self.post("labels", {"name": "work"}).json()
        for name in ("home", "HOME"):
            r = self.client.patch(f"/api/v3/tasks/labels/{work['id']}", {"name": name}, content_type="application/json")
            self.assertEqual(r.status_code, 400)
        r = self.client.patch(f"/api/v3/tasks/labels/{work['id']}", {"name": "Work"}, content_type="application/json")
        self.assertEqual(r.json()["name"], "Work")  # its own name in other capitals is fine

    def test_a_label_name_with_an_ampersand_is_checked_as_saved(self):
        self.assertEqual(self.post("labels", {"name": "R&D"}).status_code, 201)
        self.assertEqual(self.post("labels", {"name": "r&d"}).status_code, 400)
        ops = self.post("labels", {"name": "ops"}).json()
        r = self.client.patch(f"/api/v3/tasks/labels/{ops['id']}", {"name": "R&D"}, content_type="application/json")
        self.assertEqual(r.status_code, 400)

    def test_overview_can_include_projects_labels_and_views(self):
        self.post("labels", {"name": "home"})
        r = self.client.get("/api/v3/tasks/overview?include=projects,labels,views").json()
        self.assertEqual((len(r["projects"]), [l["name"] for l in r["labels"]], r["views"]), (1, ["home"], []))
        self.assertNotIn("projects", self.client.get("/api/v3/tasks/overview").json())

    def test_done_after_filter(self):
        t = self.post("", {"title": "Ship it", "percent": 40, "time_spent_min": 30}).json()
        self.assertEqual((t["percent"], t["time_spent_min"]), (40, 30))
        self.post(f"{t['id']}/done")
        self.assertEqual(self.client.get("/api/v3/tasks/?done=true&done_after=2000-01-01T00:00:00Z").json()["total"], 1)
        self.assertEqual(self.client.get("/api/v3/tasks/?done=true&done_after=2999-01-01T00:00:00Z").json()["total"], 0)
        self.assertEqual(self.client.get("/api/v3/tasks/overview").json()["done_today"], 1)

    def test_repeating_task_moves_forward_and_stays_open(self):
        due = "2026-11-04T09:00:00+00:00"
        t = self.post("", {"title": "Water plants", "due": due, "repeat": "after_due", "repeat_every_s": 86400}).json()
        r = self.post(f"{t['id']}/done").json()
        self.assertTrue(r["repeated"])
        self.assertFalse(r["task"]["done"])
        self.assertGreater(r["task"]["due"], due)
        undone = self.client.post(f"/api/v3/tasks/{t['id']}/done?done=false").json()  # Undo puts the dates back
        self.assertEqual(dt_parse(undone["task"]["due"]), dt_parse(due))
        self.assertEqual(self.post("", {"title": "Someday", "priority": 0}).json()["priority_label"], "None")

    def test_done_column_sync_and_wip_limit(self):
        p = self.post("projects", {"name": "Reno"}).json()
        task, doing, done = self.client.get(f"/api/v3/tasks/projects/{p['id']}/buckets").json()
        a = self.post("", {"title": "A", "project_id": p["id"]}).json()
        b = self.post("", {"title": "B", "project_id": p["id"]}).json()
        self.assertTrue(self.post(f"{a['id']}/move", {"bucket_id": done["id"]}).json()["done"])
        self.assertEqual(self.post(f"{a['id']}/done?done=false").json()["task"]["bucket_id"], task["id"])
        self.client.patch(f"/api/v3/tasks/buckets/{doing['id']}", {"limit": 1}, content_type="application/json")
        self.assertEqual(self.post(f"{a['id']}/move", {"bucket_id": doing["id"]}).status_code, 200)
        self.assertEqual(self.post(f"{b['id']}/move", {"bucket_id": doing["id"]}).status_code, 400)
        self.post("", {"title": "sub", "project_id": p["id"], "parent_id": a["id"], "bucket_id": doing["id"]})
        self.client.patch(f"/api/v3/tasks/buckets/{doing['id']}", {"limit": 2}, content_type="application/json")
        self.assertEqual(self.post(f"{b['id']}/move", {"bucket_id": doing["id"]}).status_code, 200)  # subtasks don't count

    def test_sharing_roles(self):
        p = self.post("projects", {"name": "Family"}).json()
        self.assertEqual(p["owner"]["username"], "own")
        t = self.post("", {"title": "Groceries", "project_id": p["id"], "description": "<b>milk</b> & eggs"}).json()
        self.assertEqual(t["description"], "<b>milk</b> & eggs")  # stored as typed, never HTML-escaped
        self.client.force_login(self.other)
        self.assertEqual(self.client.get(f"/api/v3/tasks/{t['id']}").status_code, 404)
        self.post(f"projects/{p['id']}/members", {"username": "oth", "role": "read"}, user=self.owner)
        self.client.force_login(self.other)
        self.assertEqual(self.client.get(f"/api/v3/tasks/{t['id']}").status_code, 200)
        patch = lambda: self.client.patch(f"/api/v3/tasks/{t['id']}", {"title": "x"}, content_type="application/json")
        self.assertEqual(patch().status_code, 403)
        self.post(f"projects/{p['id']}/members", {"username": "oth", "role": "write"}, user=self.owner)
        self.client.force_login(self.other)
        self.assertEqual(patch().status_code, 200)
        self.assertEqual(self.client.delete(f"/api/v3/tasks/projects/{p['id']}").status_code, 403)

    def test_relations_are_stored_both_ways_and_cycles_are_refused(self):
        a = self.post("", {"title": "A"}).json()
        b = self.post("", {"title": "B", "parent_id": a["id"]}).json()
        self.post(f"{a['id']}/relations", {"other_id": b["id"], "kind": "blocks"})
        self.assertEqual(self.client.get(f"/api/v3/tasks/{b['id']}").json()["relations"][0]["kind"], "blocked_by")
        r = self.client.patch(f"/api/v3/tasks/{a['id']}", {"parent_id": b["id"]}, content_type="application/json")
        self.assertEqual(r.status_code, 400)
        listed = {t["id"]: t["relation_count"] for t in self.client.get("/api/v3/tasks/?done=false").json()["items"]}
        self.assertEqual((listed[a["id"]], listed[b["id"]]), (1, 1))


class NullPatchTests(TestCase):
    def test_null_for_a_required_field_is_ignored_not_a_500(self):
        user = User.objects.create_user("nul", password="pw")
        self.client.force_login(user)
        post = lambda path, body: self.client.post(path, body, content_type="application/json").json()
        task = post("/api/v3/tasks/", {"title": "T"})["id"]
        group = post("/api/v3/places/groups", {"name": "G"})["id"]
        place = post("/api/v3/places/", {"group_id": group, "name": "P", "latitude": 1, "longitude": 2})["id"]
        cal = post("/api/v3/calendar/calendars", {"name": "C"})["id"]
        event = post("/api/v3/calendar/events", {"calendar_id": cal, "name": "E", "start_at": "2026-11-05T15:00:00Z"})["id"]
        for path, field in ((f"/api/v3/tasks/{task}", "title"), (f"/api/v3/tasks/{task}", "priority"),
                            (f"/api/v3/places/groups/{group}", "name"), (f"/api/v3/places/{place}", "latitude"),
                            (f"/api/v3/calendar/events/{event}", "name"), ("/api/v3/me", "first_name")):
            with self.subTest(path=path, field=field):
                self.assertEqual(self.client.patch(path, {field: None}, content_type="application/json").status_code, 200)
        self.assertEqual(Task.objects.get(id=task).title, "T")
        self.assertEqual(self.client.post(f"/api/v3/calendar/events/{event}/duplicate?days=99999999").status_code, 400)


class SharingFixTests(TestCase):
    """Review fixes: project nesting, per-user labels, assignees, view-only writes, removed members."""

    def setUp(self):
        self.owner = User.objects.create_user("own", password="pw")
        self.other = User.objects.create_user("oth", password="pw")
        self.client.force_login(self.owner)
        self.project = self.api("post", "projects", {"name": "Shared"}).json()

    def api(self, method, path, body=None, user=None):
        self.client.force_login(user or self.owner)
        return getattr(self.client, method)(f"/api/v3/tasks/{path}", body or {}, content_type="application/json")

    def share(self, role):
        from apps.tasks.models import Member
        Member.objects.update_or_create(project_id=self.project["id"], user=self.other, defaults={"role": role})

    def test_listing_shared_projects_costs_no_query_per_project(self):
        from apps.tasks.models import Project, Member
        self.share("read")
        self.api("get", "projects", user=self.other)  # makes the sharee's Inbox
        from django.db import connection
        from django.test.utils import CaptureQueriesContext
        with CaptureQueriesContext(connection) as one:
            r = self.api("get", "projects", user=self.other).json()
        for i in range(3):
            p = Project.objects.create(owner=self.owner, name=f"More {i}")
            Member.objects.create(project=p, user=self.other, role="write")
        with CaptureQueriesContext(connection) as four:
            more = self.api("get", "projects", user=self.other).json()
        self.assertEqual(len(four), len(one))
        self.assertEqual(sorted((x["name"], x["role"], x["shared"]) for x in more if x["name"] != "Inbox"),
                         [("More 0", "write", True), ("More 1", "write", True), ("More 2", "write", True),
                          ("Shared", "read", True)])
        self.assertEqual([x["role"] for x in r if x["name"] == "Shared"], ["read"])

    def test_admin_cannot_nest_the_owners_project_and_deleting_a_parent_keeps_others_subprojects(self):
        from apps.tasks.models import Project
        self.share("admin")
        mine = self.api("post", "projects", {"name": "Admin's"}, user=self.other).json()
        r = self.api("patch", f"projects/{self.project['id']}", {"parent_id": mine["id"]}, user=self.other)
        self.assertEqual(r.status_code, 403)
        self.assertEqual(self.api("patch", f"projects/{self.project['id']}", {"parent_id": mine["id"]}).status_code, 404)
        legacy = Project.objects.create(owner=self.other, name="Inside", parent_id=self.project["id"])  # made before the fix
        self.api("delete", f"projects/{self.project['id']}")
        self.assertIsNone(Project.objects.get(id=legacy.id).parent_id)

    def test_a_sharee_setting_labels_keeps_the_owners_labels(self):
        self.share("write")
        mine = self.api("post", "labels", {"name": "urgent"}).json()
        theirs = self.api("post", "labels", {"name": "later"}, user=self.other).json()
        t = self.api("post", "", {"title": "T", "project_id": self.project["id"], "labels": [mine["id"]]}).json()
        r = self.api("patch", t["id"], {"labels": [theirs["id"]]}, user=self.other).json()
        self.assertEqual(sorted(r["labels"]), sorted([mine["id"], theirs["id"]]))

    def test_assignees_must_be_project_members_and_can_unassign_themselves(self):
        t = self.api("post", "", {"title": "T", "project_id": self.project["id"]}).json()
        self.assertEqual(self.api("patch", t["id"], {"assignees": ["oth"]}).status_code, 400)
        loose = self.api("post", "", {"title": "Mine", "assignees": ["oth"]})
        self.assertEqual(loose.status_code, 400)
        self.share("read")
        self.assertEqual(self.api("patch", t["id"], {"assignees": ["oth"]}).status_code, 200)
        self.assertEqual(self.api("post", f"{t['id']}/unassign", user=self.other).status_code, 204)
        self.assertEqual(self.api("get", t["id"]).json()["assignees"], [])

    def test_view_only_cannot_add_relations_subtasks_or_comments_and_hidden_titles_stay_hidden(self):
        t = self.api("post", "", {"title": "Owner's", "project_id": self.project["id"]}).json()
        secret = self.api("post", "", {"title": "Secret"}).json()
        self.api("post", f"{t['id']}/relations", {"other_id": secret["id"], "kind": "related"})
        self.share("read")
        own = self.api("post", "", {"title": "Theirs"}, user=self.other).json()
        self.assertEqual(self.api("post", f"{own['id']}/relations", {"other_id": t["id"], "kind": "blocks"},
                                  user=self.other).status_code, 403)
        self.assertEqual(self.api("post", "", {"title": "Sub", "parent_id": t["id"]}, user=self.other).status_code, 403)
        self.assertEqual(self.api("post", f"{t['id']}/comments", {"body": "hi"}, user=self.other).status_code, 403)
        rel = self.api("get", t["id"], user=self.other).json()["relations"][0]
        self.assertEqual((rel["other_title"], rel["other_visible"]), ("Private task", False))
        self.assertEqual(self.api("get", t["id"]).json()["relations"][0]["other_title"], "Secret")

    def test_a_removed_member_stops_seeing_tasks_they_created(self):
        from apps.tasks.models import Member
        self.share("write")
        t = self.api("post", "", {"title": "Theirs", "project_id": self.project["id"]}, user=self.other).json()
        Member.objects.filter(user=self.other).delete()
        self.assertEqual(self.api("get", t["id"], user=self.other).status_code, 404)
        self.assertNotIn(t["id"], [x["id"] for x in self.api("get", "?done=false", user=self.other).json()["items"]])


class RepeatAndInputTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_user("rep", password="pw", time_zone="America/Toronto")
        self.client.force_login(self.user)

    def test_repeats_keep_the_day_of_month_and_the_wall_clock_time(self):
        from unittest import mock

        from apps.tasks import service as svc
        local = lambda *a: datetime.datetime(*a).replace(tzinfo=TZ)

        def done_at(task, now):
            with mock.patch.object(svc.timezone, "now", return_value=now):
                svc.set_done(task, True)
            return task.due_at.astimezone(TZ).strftime("%Y-%m-%d %H:%M")

        monthly = Task.objects.create(owner=self.user, title="Rent", repeat="monthly", due_at=local(2026, 1, 31, 9))
        self.assertEqual(done_at(monthly, local(2026, 1, 31, 10)), "2026-02-28 09:00")
        self.assertEqual(done_at(monthly, local(2026, 2, 28, 10)), "2026-03-31 09:00")  # not Mar 28; EDT by now
        daily = Task.objects.create(owner=self.user, title="Walk", repeat="after_due", repeat_every_s=86400,
                                    due_at=local(2026, 3, 7, 9))
        self.assertEqual(done_at(daily, local(2026, 3, 7, 10)), "2026-03-08 09:00")  # DST starts Mar 8

    def test_a_repeating_task_dropped_in_done_moves_on_and_stays_open(self):
        post = lambda path, body=None: self.client.post(f"/api/v3/tasks/{path}", body or {}, content_type="application/json")
        p = post("projects", {"name": "Chores"}).json()
        task, _, done = self.client.get(f"/api/v3/tasks/projects/{p['id']}/buckets").json()
        t = post("", {"title": "Bins", "project_id": p["id"], "due": "2026-11-04T09:00:00+00:00",
                      "repeat": "after_due", "repeat_every_s": 604800}).json()
        moved = post(f"{t['id']}/move", {"bucket_id": done["id"]}).json()
        self.assertEqual((moved["done"], moved["bucket_id"]), (False, task["id"]))
        self.assertGreater(moved["due"], t["due"])

    def test_out_of_range_numbers_are_refused_and_unknown_zones_fall_back(self):
        r = self.client.post("/api/v3/tasks/", {"title": "T", "time_spent_min": 40000}, content_type="application/json")
        self.assertEqual(r.status_code, 422)  # smallint column on Postgres
        User.objects.filter(id=self.user.id).update(time_zone="Mars/Olympus")
        r = self.client.post("/api/v3/tasks/quick", {"text": "Stretch every day"}, content_type="application/json")
        self.assertEqual(r.status_code, 201)


class PagingBoardBulkTests(TestCase):
    """Keyset paging, the one-request board, placing next to a neighbour, bulk changes."""

    def setUp(self):
        self.owner = User.objects.create_user("own", password="pw")
        self.other = User.objects.create_user("oth", password="pw")
        self.client.force_login(self.owner)
        self.p = self.api("post", "projects", {"name": "Big"}).json()
        self.task, self.doing, self.done = self.api("get", f"projects/{self.p['id']}/buckets").json()

    def api(self, method, path, body=None, user=None):
        self.client.force_login(user or self.owner)
        if method == "get":
            return self.client.get(f"/api/v3/tasks/{path}", body or {})
        return getattr(self.client, method)(f"/api/v3/tasks/{path}", body or {}, content_type="application/json")

    def add(self, title, **kw):
        return self.api("post", "", {"title": title, "project_id": self.p["id"], **kw}).json()

    def test_keyset_pages_match_one_big_page_for_every_sort(self):
        due = "2026-11-10T10:00:00Z"
        for i, (d, prio) in enumerate([(due, 10), (due, 10), (None, 20), ("2026-11-09T10:00:00Z", 5), (None, 10), (due, 15), (None, 0)]):
            self.add(f"T{i}", due=d, priority=prio, position=i % 3)  # ties on every key; the id settles them
        self.add("Old", done=True, done_at="2025-01-01T00:00:00Z")
        for sort in ["position", "due", "priority", "created", "updated", "title", "done"]:
            with self.subTest(sort=sort):
                params = {"project": self.p["id"], "sort": sort}
                whole = [t["id"] for t in self.api("get", "", {**params, "limit": 50}).json()["items"]]
                got, cursor = [], None
                while True:
                    r = self.api("get", "", {**params, "limit": 2, **({"cursor": cursor, "count": "false"} if cursor else {})}).json()
                    self.assertEqual(r["total"], len(whole) if cursor is None else None)
                    got += [t["id"] for t in r["items"]]
                    cursor = r["next"]
                    if not cursor:
                        break
                self.assertEqual(got, whole)
        self.assertEqual(self.api("get", "", {"sort": "due", "cursor": "nonsense"}).status_code, 400)

    def test_board_counts_and_first_pages_in_one_request_then_a_column_pages_on(self):
        for i in range(3):
            self.add(f"Todo {i}")
        loose = self.add("No column")
        Task.objects.filter(id=loose["id"]).update(bucket=None)  # shown in the first open column
        self.add("Finished", done=True)
        cols = self.api("get", f"projects/{self.p['id']}/board", {"per": 2}).json()["columns"]
        first, _, done = cols
        self.assertEqual((first["total"], first["open"], len(first["items"]), done["total"], done["open"]), (4, 4, 2, 1, 0))
        rest = self.api("get", "", {"project": self.p["id"], "bucket": first["id"], "top_level": True, "sort": "position",
                                    "limit": 2, "cursor": first["next"]}).json()
        self.assertEqual([t["title"] for t in first["items"] + rest["items"]], ["Todo 0", "Todo 1", "Todo 2", "No column"])
        self.assertIsNone(self.api("get", f"projects/{self.p['id']}/board", {"items": "false"}).json()["columns"][0]["items"])

    def test_place_and_move_next_to_a_neighbour(self):
        a, b, c = self.add("A"), self.add("B"), self.add("C")
        order = lambda: [t["title"] for t in self.api("get", "", {"project": self.p["id"], "sort": "position"}).json()["items"]]
        r = self.api("post", f"projects/{self.p['id']}/place", {"ids": [c["id"]], "after": a["id"]}).json()
        self.assertEqual((order(), r["renumbered"]), (["A", "C", "B"], False))
        Task.objects.update(position=5)  # all tied: placing needs a renumber
        r = self.api("post", f"projects/{self.p['id']}/place", {"ids": [a["id"]], "before": c["id"]}).json()
        self.assertTrue(r["renumbered"])
        self.assertEqual(order().index("A") + 1, order().index("C"))
        moved = self.api("post", f"{b['id']}/move", {"bucket_id": self.done["id"], "before": a["id"]}).json()
        self.assertEqual((moved["done"], order().index("B") + 1 == order().index("A")), (True, True))

    def test_bulk_by_ids_or_filter_skips_what_you_cannot_edit(self):
        from apps.tasks.models import Label, Member
        tasks = [self.add(f"Bulk {i}", due="2026-11-10T15:30:00Z") for i in range(3)]
        ids = [t["id"] for t in tasks]
        Member.objects.create(project_id=self.p["id"], user=self.other, role="read")
        r = self.api("post", "bulk", {"ids": ids, "action": "done"}, user=self.other).json()
        self.assertEqual((r["count"], r["failed"]), (0, 3))
        r = self.api("post", "bulk", {"filter": {"project": self.p["id"], "q": "bulk"}, "action": "done"}).json()
        self.assertEqual((r["count"], r["tasks"]), (3, None))
        self.assertEqual({str(b) for b in Task.objects.filter(done=True).values_list("bucket_id", flat=True)},
                         {self.done["id"]})
        r = self.api("post", "bulk", {"ids": ids, "action": "reopen"}).json()
        self.assertEqual({(t["done"], t["bucket_id"]) for t in r["tasks"]}, {(False, self.task["id"])})
        label = Label.objects.create(owner=self.owner, name="x")
        r = self.api("post", "bulk", {"ids": ids[:2], "action": "update", "due_day": "2026-12-01", "add_label": str(label.id), "priority": 20}).json()
        self.assertEqual({(t["due"], tuple(t["labels"]), t["priority"]) for t in r["tasks"]},
                         {("2026-12-01T15:30:00Z", (str(label.id),), 20)})
        other = self.api("post", "projects", {"name": "Elsewhere"}).json()
        self.api("post", "bulk", {"ids": ids[:1], "action": "move", "project_id": other["id"]})
        self.assertEqual(str(Task.objects.get(id=ids[0]).project_id), other["id"])
        self.api("post", "bulk", {"ids": ids, "action": "delete"})
        self.assertFalse(Task.objects.filter(id__in=ids).exists())


class ReminderTests(TestCase):
    """Task reminders: who gets them, the list's settings, sending each one once."""

    def setUp(self):
        from django.utils import timezone

        from apps.tasks.models import Member, Reminder
        from apps.tasks.service import create_project
        self.owner = User.objects.create_user("rex", password="pw", time_zone="America/Toronto")
        self.helper = User.objects.create_user("sid", password="pw", time_zone="America/Toronto")
        self.p = create_project(self.owner, "Chores")
        Member.objects.create(project=self.p, user=self.helper, role="write")
        self.now = timezone.now()
        self.t = Task.objects.create(owner=self.owner, title="Bins", project=self.p,
                                     due_at=self.now + datetime.timedelta(hours=1))
        self.t.assignees.add(self.helper)
        self.r = Reminder.objects.create(task=self.t, at=self.now - datetime.timedelta(minutes=1),
                                         fire_at=self.now - datetime.timedelta(minutes=1))

    def sent_to(self):
        from nilaya.notifications.models import Notification
        return sorted(Notification.objects.filter(title="Reminder: Bins").values_list("user__username", flat=True))

    def test_creator_and_assignees_are_reminded_once_each_while_they_can_open_the_task(self):
        from nilaya.notifications.models import Notification

        from apps.tasks.models import Member
        from apps.tasks.tasks import send_due_reminders
        self.t.assignees.add(self.owner)  # the creator assigned too: still one reminder
        self.assertEqual(send_due_reminders(), 2)
        self.assertEqual(self.sent_to(), ["rex", "sid"])
        self.assertTrue(all(Notification.objects.values_list("expires_at", flat=True)))  # stale once it's due
        self.assertEqual(send_due_reminders(), 0)  # claimed: never twice
        self.r.sent_at = None
        self.r.save()
        self.client.force_login(self.owner)  # removed from the list (and so unassigned): no more reminders
        m = Member.objects.get(user=self.helper)
        self.client.delete(f"/api/v3/tasks/projects/{self.p.id}/members/{m.id}")
        send_due_reminders()
        self.assertEqual(self.sent_to(), ["rex", "rex", "sid"])

    def test_the_lists_setting_picks_who_and_archived_lists_stay_quiet(self):
        from apps.tasks.service import reminder_recipients
        names = lambda: [u.username for u in reminder_recipients(Task.objects.get(id=self.t.id))]
        self.assertEqual(names(), ["rex", "sid"])
        for who, expected in (("creator", ["rex"]), ("assignees", ["sid"])):
            self.p.remind = who
            self.p.save()
            self.assertEqual(names(), expected)
        self.t.assignees.clear()
        self.assertEqual(names(), ["rex"])  # nobody assigned: the creator rather than nobody
        theirs = Task.objects.create(owner=self.helper, title="Theirs", project=self.p)
        self.p.members.all().delete()  # its creator left the list
        self.assertEqual(reminder_recipients(theirs), [])
        self.p.archived = True
        self.p.save()
        self.assertEqual(names(), [])

    def test_a_failing_reminder_does_not_stop_the_others(self):
        from unittest import mock

        from apps.tasks import tasks as jobs
        from apps.tasks.models import Reminder
        other = Task.objects.create(owner=self.owner, title="Bins", project=self.p)
        Reminder.objects.create(task=other, at=self.r.at, fire_at=self.r.fire_at)
        real, calls = jobs.send_reminder, []

        def flaky(t):
            calls.append(t.id)
            if len(calls) == 1:
                raise RuntimeError("boom")
            return real(t)
        with mock.patch.object(jobs, "send_reminder", flaky), self.assertLogs("apps.tasks.tasks", "ERROR"):
            jobs.send_due_reminders()
        self.assertEqual(len(calls), 2)
        self.assertFalse(Reminder.objects.filter(sent_at__isnull=True).exists())

    def test_list_reminder_settings_api(self):
        url = f"/api/v3/tasks/projects/{self.p.id}/reminders"
        self.client.force_login(self.helper)
        self.assertEqual(self.client.get(url).json(), {"remind": "both", "reminder_minutes": []})
        r = self.client.patch(url, {"remind": "creator"}, content_type="application/json")
        self.assertEqual(r.status_code, 403)  # admins only
        self.client.force_login(self.owner)
        r = self.client.patch(url, {"remind": "assignees", "reminder_minutes": [60, 1440, 60, 0, 99999]},
                              content_type="application/json")
        self.assertEqual(r.json(), {"remind": "assignees", "reminder_minutes": [60, 1440]})
        self.assertEqual(self.client.patch(url, {"remind": "everyone"}, content_type="application/json").status_code, 422)
        self.client.force_login(User.objects.create_user("zed", password="pw"))
        self.assertEqual(self.client.get(url).status_code, 404)

    def test_reminder_setting(self):
        self.client.force_login(self.owner)
        self.assertEqual(self.client.get("/api/v3/tasks/settings").json(), {"reminder_minutes": 60})
        r = self.client.patch("/api/v3/tasks/settings", {"reminder_minutes": 0}, content_type="application/json")
        self.assertEqual(r.json(), {"reminder_minutes": 0})

    def test_today_and_upcoming_end_at_local_midnight_across_dst(self):
        from unittest import mock

        from django.utils import timezone
        self.client.force_login(self.owner)
        now = datetime.datetime(2026, 11, 1, 0, 30).replace(tzinfo=TZ)  # EDT; clocks go back at 2 am
        late = Task.objects.create(owner=self.owner, title="Late", project=self.p,
                                   due_at=datetime.datetime(2026, 11, 1, 23, 30).replace(tzinfo=TZ))
        nextday = Task.objects.create(owner=self.owner, title="Next", project=self.p,
                                      due_at=datetime.datetime(2026, 11, 2, 0, 15).replace(tzinfo=TZ))
        with mock.patch.object(timezone, "now", return_value=now):
            ids = {t["id"] for t in self.client.get("/api/v3/tasks/?view=today").json()["items"]}
        self.assertIn(str(late.id), ids)
        self.assertNotIn(str(nextday.id), ids)
