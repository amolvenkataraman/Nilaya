"""The copy, one step per group of v2 tables, in dependency order (docs/v3/DATA_MODEL.md has the field list).

Each step reads v2 rows (dicts of stored values), builds 3.0 instances and saves them with port.save, which counts
both sides for the report. v2 ids that became UUIDs are recorded in port.ids["<v2 table>"] for later steps.
"""

import html

from django.contrib.auth.models import Group, Permission

from apps.calendar import models as cal
from apps.contacts.models import Contact, ContactSettings, DismissedDuplicate, Interaction, Relationship, Tag
from apps.habits.models import Entry, Habit, HabitSettings
from apps.photos import models as ph
from apps.photos.screenshots.models import ScreenshotCandidate
from apps.places.models import Group as PlaceGroup, GroupPreference, Place
from apps.tasks import models as tk
from nilaya.analytics.models import Usage
from nilaya.apikeys.models import ApiKey, Device
from nilaya.feeds.models import Feed
from nilaya.maintenance.models import Run
from nilaya.notifications.models import Notification, NotificationChannel, SentReminder
from nilaya.sdk.text import html_to_text
from nilaya.users.models import TwoFactor, User, UserGroup

from .source import colour, flag, js, text, uid, when

NO_DESCRIPTION = "No description"  # v2's default for user and group descriptions; 3.0's is ''

# v2 app labels and models that 3.0 renamed, for permissions (keyed by app label + "<action>_<model>").
APP_LABELS = {"scheduler": "calendar", "map": "places"}
MODELS = {
    ("users", "comptechuser"): ("users", "user"),
    ("scheduler", "todo"): ("tasks", "task"),
    ("scheduler", "subscriber"): ("calendar", "member"),
    ("scheduler", "eventcategory"): ("calendar", "category"),
    ("scheduler", "eventattendee"): ("calendar", "attendee"),
    ("tasks", "projectmember"): ("tasks", "member"),
    ("contacts", "person"): ("contacts", "contact"),
    ("map", "locationgroup"): ("places", "group"),
    ("map", "location"): ("places", "place"),
    ("photos", "album"): ("photos", "library"),
    ("photos", "album_subscriber"): ("photos", "librarymember"),
    ("photos", "sharealbum"): ("photos", "album"),
    ("photos", "sharealbum_photo"): ("photos", "albumphoto"),
    ("photos", "sharealbum_subscriber"): ("photos", "albummember"),
    ("photos", "person"): ("photos", "faceperson"),
}


def _typed(v2_columns):
    """values= entries for text v2 stored HTML-escaped (bleach on every edit: "Tom &amp; Jerry"): decoded once,
    which gives back exactly what was typed. {3.0 attname: v2 column}."""
    return {name: (lambda col: lambda r: html.unescape(r[col] or ""))(col) for name, col in v2_columns.items()}


def _on(*names):
    """{"x_at": "x_on", ...} for the datetime renames."""
    return {n: n[:-3] + "_on" for n in names}


def users(p):
    """Accounts, groups and Django permissions."""
    plain = lambda r: "" if r["description"] == NO_DESCRIPTION else text(r["description"])
    p.copy(UserGroup, "users_usergroup", values={"description": plain})
    p.copy(User, "users_comptechuser", rename={"time_zone": "timezone"},
           values={"description": plain, "kind": User.Kind.MEMBER, "home": ""})
    p.copy(User.user_groups.through, "users_comptechuser_user_groups", rename={"user_id": "comptechuser_id"})
    p.copy(TwoFactor, "users_twofactor", rename=_on("enabled_at"))

    if p.src.count("users_comptechuser_friends") or p.src.count("users_friendrequest"):
        p.warn(f"Friends ({p.src.count('users_comptechuser_friends')} links) and friend requests "
               f"({p.src.count('users_friendrequest')}) were not copied: 3.0 has no friends list.")

    # Django groups and permissions: matched by name and by (app label, codename), not by v2's numeric ids.
    p.copy(Group, "auth_group")
    perms = _permissions(p)
    grant = lambda r: r["permission_id"] in perms
    to_new = {"permission_id": lambda r: perms[r["permission_id"]]}
    p.copy(Group.permissions.through, "auth_group_permissions", values=to_new, where=grant,
           expected=sum(1 for r in p.rows("auth_group_permissions") if grant(r)))
    p.copy(User.groups.through, "users_comptechuser_groups", rename={"user_id": "comptechuser_id"})
    p.copy(User.user_permissions.through, "users_comptechuser_user_permissions", rename={"user_id": "comptechuser_id"},
           values=to_new, where=grant, expected=sum(1 for r in p.rows("users_comptechuser_user_permissions") if grant(r)))


def platform(p):
    """Keys, devices, feeds, notifications, maintenance runs, usage."""
    p.copy(Device, "apikeys_device", rename=_on("created_at", "last_used_at"))
    p.copy(ApiKey, "apikeys_apikey", rename=_on("created_at", "expires_at", "last_used_at"))
    p.copy(Feed, "feeds_feed", rename=_on("created_at", "last_fetched_at"))
    p.copy(Notification, "notifications_notification", rename=_on("created_at", "expires_at"))
    p.copy(NotificationChannel, "notifications_notificationchannel", rename=_on("created_at"))
    p.copy(SentReminder, "notifications_sentreminder", rename=_on("sent_at"))
    p.copy(Run, "maintenance_run", rename={**_on("created_at", "started_at", "finished_at"),
                                           "heartbeat_at": "heartbeat"})
    p.copy(Usage, "analytics_usage")


def habits(p):
    """Habits, their entries and settings."""
    p.copy(Habit, "habits_habit", rename={"owner_id": "user_id", "start_on": "start_date", "end_on": "end_date",
                                          **_on("created_at", "updated_at")},
           values=_typed({"name": "name", "description": "description", "unit": "unit"}))
    p.copy(Entry, "habits_entry", rename=_on("updated_at"), values=_typed({"note": "note"}))
    p.copy(HabitSettings, "habits_habitsettings")


def contacts(p):
    """Contacts (v2 people), tags, interactions, relationships, dismissed duplicates."""
    p.copy(Tag, "contacts_tag", new_ids=True)
    p.copy(Contact, "contacts_person", rename={"account_id": "user_id", "anniversary_on": "anniversary",
                                                **_on("created_at", "updated_at")})
    p.copy(Contact.tags.through, "contacts_person_tags", rename={"contact_id": "person_id"},
           maps={"tag_id": "contacts_tag"})
    p.copy(Interaction, "contacts_interaction", rename={"contact_id": "person_id", **_on("created_at")})
    p.copy(Relationship, "contacts_relationship", rename={"contact_id": "person_id", **_on("created_at")})
    p.copy(DismissedDuplicate, "contacts_dismissedduplicate")
    p.copy(ContactSettings, "contacts_contactsettings")


def places(p):
    """Place groups (new UUIDs), places and per-person group visibility."""
    p.copy(PlaceGroup, "map_locationgroup", new_ids=True, rename={"public": "is_public"})
    p.copy(Place, "map_location", maps={"group_id": "map_locationgroup"},
           rename={"created_at": "updated_on", "updated_at": "updated_on"}, note="created_at: v2's last update")
    p.copy(GroupPreference, "map_grouppreference", maps={"group_id": "map_locationgroup"})


# v2 calendar_type, subscribe_type/role numbers, category legacy ids, todo repeat_mode -> 3.0 text
SOURCES = {0: "", 1: "ics", 2: "google", 50: "wcms"}
BUSY = {0: "none", 1: "type", 2: "all"}
INVITE_ROLES = {1: "admin", 2: "viewer"}
CATEGORY_KEYS = {0: "uncategorized", 1: "meeting", 2: "focus", 3: "break", 4: "study", 5: "work", 6: "personal",
                 7: "tech_break", 8: "exam", 9: "lecture", 100: "other"}
REPEATS = {0: "", 1: "after_due", 2: "monthly", 3: "after_done"}
TASK_ROLES = {0: "read", 1: "write", 2: "admin"}
REPEAT_STATE = ("repeat_day", "last_shift_s", "last_done", "times_done")
CALENDAR_RANK = {"owner": 3, "admin": 2, "viewer": 1}


def calendar(p):
    """Calendars (new UUIDs, v2 ids kept as legacy_id), members, invites, categories, events, settings."""
    owners = {}

    def legacy(r):
        owners[r["id"]] = uid(r["owner_id"])
        return r["id"]

    p.copy(cal.Calendar, "scheduler_calendar", new_ids=True,
           values={"legacy_id": legacy, "source": lambda r: SOURCES.get(r["calendar_type"], ""),
                   **_typed({"name": "name", "description": "description"})})

    # Members: the owner keeps a row (owner), other v2 owner/admin rows are admins; one row per (calendar, user).
    best = {}
    for r in p.rows("scheduler_subscriber"):
        user = uid(r["user_id"])
        role = ("owner" if user == owners.get(r["calendar_id"]) else "admin") if r["subscribe_type"] in (0, 1) \
            else "viewer"
        key = (r["calendar_id"], user)
        if key not in best or CALENDAR_RANK[role] > CALENDAR_RANK[best[key][0]]:
            best[key] = (role, r)
    missing = [(c, o) for c, o in owners.items() if (c, o) not in best]
    rows = [cal.Member(calendar_id=p.ids["scheduler_calendar"][c], user_id=u, role=role, visible=flag(r["visible"]),
                       busy_detail=BUSY.get(r["display_busy"], "none"), colour=colour(r["colour"]),
                       notify=flag(r["notify"])) for (c, u), (role, r) in best.items()]
    rows += [cal.Member(calendar_id=p.ids["scheduler_calendar"][c], user_id=o, role="owner") for c, o in missing]
    p.save(cal.Member, rows, v2="scheduler_subscriber", expected=len(best) + len(missing),
           note=f"one row per person and calendar; {len(missing)} owner rows added")

    p.copy(cal.Invite, "scheduler_invite", maps={"calendar_id": "scheduler_calendar"}, rename=_on("expires_at"),
           values={"role": lambda r: INVITE_ROLES.get(r["role"], "viewer")})

    legacy_category = {}  # (owner, v2 number) -> 3.0 id, for events that only have v2's number

    def key(r):
        k = CATEGORY_KEYS.get(r["legacy_id"], "") if r["legacy_id"] is not None else ""
        if k:
            legacy_category[(uid(r["owner_id"]), r["legacy_id"])] = p.ids["scheduler_eventcategory"][r["id"]]
        return k

    p.copy(cal.Category, "scheduler_eventcategory", new_ids=True,
           values={"key": key, **_typed({"name": "name"})})

    def category(r):
        if r["event_category_id"] is not None:
            return p.ids["scheduler_eventcategory"].get(r["event_category_id"])
        return legacy_category.get((owners.get(r["calendar_id"]), r["category"] or 0))

    def info(r):
        return {k: v for k, v in (js(r["custom_info"], {}) or {}).items() if not k.startswith("legacy_")}

    def priority(r):
        v = (js(r["custom_info"], {}) or {}).get("legacy_priority", 10)
        try:
            return max(0, min(20, int(v)))
        except (TypeError, ValueError):
            return 10

    p.copy(cal.Event, "scheduler_event", maps={"calendar_id": "scheduler_calendar"},
           rename={"start_at": "startdate", "end_at": "enddate", "start_on": "start_date", "end_on": "end_date",
                   "place_ref": "place_id", **_on("created_at", "updated_at")},
           values={"category_id": category, "custom_info": info, "priority": priority,
                   "description": lambda r: html_to_text(r["description"]),  # typed (escaped) or a feed's HTML
                   "location": lambda r: html.unescape(r["location"]) if r["location"] is not None else None,
                   **_typed({"name": "name"})})
    p.copy(cal.EventReminder, "scheduler_eventreminder")
    p.copy(cal.Attendee, "scheduler_eventattendee", rename={"contact_ref": "contact_id"},
           values=_typed({"name": "name"}))
    p.copy(cal.Settings, "notifications_remindersettings", rename={"deadlines_to_tasks": "deadlines_to_todos"})


def tasks(p):
    """Projects, members, buckets and labels (new UUIDs), tasks (v2 todos), their links, comments, reminders."""
    p.copy(tk.Project, "tasks_project", rename=_on("created_at", "updated_at"),
           values=_typed({"name": "name", "description": "description"}))
    p.copy(tk.Member, "tasks_projectmember", values={"role": lambda r: TASK_ROLES.get(r["role"], "write")})
    p.copy(tk.Bucket, "tasks_bucket", new_ids=True, values=_typed({"name": "name"}))
    p.copy(tk.Label, "tasks_label", new_ids=True, values=_typed({"name": "name"}))

    def ci(r):
        return js(r["custom_info"], {}) or {}

    p.copy(tk.Task, "scheduler_todo", maps={"bucket_id": "tasks_bucket"},
           rename={"owner_id": "user_id", "title": "name", "due_at": "complete_by", "done": "completed",
                   "done_at": "completed_on", "repeat_every_s": "repeat_every", "time_spent_min": "time_spent",
                   "start_at": "start_on",
                   **_on("created_at", "updated_at")},
           values={"repeat": lambda r: REPEATS.get(r["repeat_mode"], ""),
                "event_ref": lambda r: str(ci(r).get("event_id") or "")[:80],
                "end_at": lambda r: when(ci(r).get("end")),
                "import_ref": lambda r: html.unescape(str(ci(r).get("ref") or ""))[:64],
                "repeat_state": lambda r: {k: ci(r)[k] for k in REPEAT_STATE if k in ci(r)},
                **_typed({"title": "name", "description": "description"})})
    done_mismatch = sum(1 for r in p.rows("scheduler_todo") if (r["status"] == 100) != flag(r["completed"]))
    if done_mismatch:
        p.warn(f"{done_mismatch} v2 todos had status 'Completed' and completed disagreeing: 3.0 keeps `completed`.")
    p.copy(tk.Task.labels.through, "scheduler_todo_labels", rename={"task_id": "todo_id"},
           maps={"label_id": "tasks_label"})
    p.copy(tk.Task.assignees.through, "scheduler_todo_assignees", rename={"task_id": "todo_id",
                                                                         "user_id": "comptechuser_id"})
    p.copy(tk.Reminder, "tasks_reminder", rename={"task_id": "todo_id", "offset_s": "offset"})
    p.copy(tk.Comment, "tasks_comment", rename={"task_id": "todo_id", **_on("created_at", "edited_at")},
           values=_typed({"body": "body"}))
    p.copy(tk.Relation, "tasks_relation", rename={"task_id": "todo_id"})
    p.copy(tk.SavedView, "tasks_savedview", values={"filters": lambda r: _view_filters(p, js(r["filters"], {}) or {}),
                                                    **_typed({"name": "name"})})
    p.copy(tk.Settings, "notifications_remindersettings", rename={"reminder_minutes": "todo_minutes"})


def _view_filters(p, filters):
    """A saved view's list filters with v2 label and bucket numbers turned into the new UUIDs."""
    labels, buckets = p.ids["tasks_label"], p.ids["tasks_bucket"]

    def label(v):
        try:
            return str(labels.get(int(v), v))
        except (TypeError, ValueError):
            return v

    out = dict(filters)
    if "label" in out:
        out["label"] = ",".join(label(v) for v in str(out["label"]).split(",") if v)
    if "labels" in out and isinstance(out["labels"], list):
        out["labels"] = [label(v) for v in out["labels"]]
    if out.get("bucket") is not None:
        out["bucket"] = str(buckets.get(_int(out["bucket"]), out["bucket"]))
    return out


def _int(v):
    try:
        return int(v)
    except (TypeError, ValueError):
        return v


LIBRARY_ROLES = {0: "owner", 1: "editor", 2: "viewer"}
PHOTO_KINDS = {0: "photo", 1: "screenshot"}
DEVICES = {0: "", 1: "phone", 2: "tablet", 3: "computer"}
FACE_SOURCES = {0: "auto", 1: "confirmed", 2: "rejected", 3: "hidden"}
ORIENTATIONS = {"Horizontal (normal)": 1, "Mirror horizontal": 2, "Rotate 180": 3, "Mirror vertical": 4,
                "Mirror horizontal and rotate 270 CW": 5, "Rotate 90 CW": 6, "Mirror horizontal and rotate 90 CW": 7,
                "Rotate 270 CW": 8}
ROLE_RANK = {"owner": 3, "editor": 2, "viewer": 1}


def _orientation(v):
    """v2 kept the EXIF orientation as text: "1"–"8", an EXIF name, or '' (videos)."""
    v = (v or "").strip()
    if not v:
        return None
    if v.isdigit() and 1 <= int(v) <= 8:
        return int(v)
    return ORIENTATIONS.get(v, 1)


def _first_of_each(p, table, key, rank=None):
    """where= for tables 3.0 makes unique: keep one row per key (the highest rank, else the first), and the count."""
    best = {}
    for r in p.rows(table):
        k = key(r)
        if k not in best or (rank and rank(r) > rank(best[k])):
            best[k] = r
    ids = {r["id"] for r in best.values()}
    return (lambda r: r["id"] in ids), len(best)


def photos(p):
    """Libraries, their members, photos, shared albums, faces and people, screenshot reviews; then the photo views.
    Paths, hashes, ids and photo times are copied exactly as they are."""
    p.copy(ph.Library, "photos_album", rename={"path": "location"})
    role = lambda r: LIBRARY_ROLES.get(r["subscribe_type"], "viewer")  # noqa: E731
    where, n = _first_of_each(p, "photos_album_subscriber", lambda r: (r["album_id"], r["user_id"]),
                              lambda r: ROLE_RANK[role(r)])
    p.copy(ph.LibraryMember, "photos_album_subscriber", rename={"library_id": "album_id"}, values={"role": role},
           where=where, expected=n, note="one row per person and library")
    p.copy(ph.Photo, "photos_photo",
           rename={"library_id": "album_id", "size_kb": "size", "size_total_kb": "size_total", "duration_s": "length",
                   "colour": "main_color", "exif": "photo_exif_tags"},
           values={"kind": lambda r: PHOTO_KINDS.get(r["kind"], "photo"), "device": lambda r: DEVICES.get(r["device"], ""),
                   "orientation": lambda r: _orientation(r["orientation"])})
    p.copy(ph.Album, "photos_sharealbum", values=_typed({"name": "name", "description": "description"}))
    where, n = _first_of_each(p, "photos_sharealbum_photo", lambda r: (r["sharealbum_id"], r["photo_id"]))
    p.copy(ph.AlbumPhoto, "photos_sharealbum_photo", rename={"album_id": "sharealbum_id"}, where=where, expected=n,
           note="one row per photo and album")
    where, n = _first_of_each(p, "photos_sharealbum_subscriber", lambda r: (r["album_id"], r["user_id"]),
                              lambda r: ROLE_RANK[role(r)])
    p.copy(ph.AlbumMember, "photos_sharealbum_subscriber", values={"role": role}, where=where, expected=n,
           note="one row per person and album")
    p.copy(ph.Face, "photos_face")
    p.copy(ph.FacePerson, "photos_person", rename={"contact_ref": "contact_id"})
    p.copy(ph.FaceAssignment, "photos_faceassignment", rename={"user_id": "account_id"},
           values={"source": lambda r: FACE_SOURCES.get(r["source"], "auto")})
    p.copy(ScreenshotCandidate, "photos_screenshotcandidate",
           values={"verdict": lambda r: None if r["verdict"] is None else PHOTO_KINDS.get(r["verdict"])})
    p.after.append(ph.refresh_photo_matviews)


def _permissions(p):
    """v2 permission id -> 3.0 permission id, for those that still exist."""
    if not p.src.has("auth_permission"):
        return {}
    types = {r["id"]: (r["app_label"], r["model"]) for r in p.rows("django_content_type")}
    here = {(pm.content_type.app_label, pm.codename): pm.id
            for pm in Permission.objects.select_related("content_type")}
    out = {}
    for r in p.rows("auth_permission"):
        app, model = types.get(r["content_type_id"], ("", ""))
        new_app, new_model = MODELS.get((app, model), (APP_LABELS.get(app, app), model))
        action = r["codename"].removesuffix("_" + model)
        key = (new_app, f"{action}_{new_model}" if action != r["codename"] else r["codename"])
        if key in here:
            out[r["id"]] = here[key]
    used = {r["permission_id"] for t in ("auth_group_permissions", "users_comptechuser_user_permissions")
            for r in p.rows(t)}
    if used - set(out):
        p.warn(f"{len(used - set(out))} granted permissions no longer exist in 3.0 and were dropped.")
    return out


STEPS = [users, platform, habits, contacts, places, calendar, tasks, photos]
