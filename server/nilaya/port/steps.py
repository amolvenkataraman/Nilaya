"""The copy, one step per group of v2 tables, in dependency order (docs/v3/DATA_MODEL.md has the field list).

Each step reads v2 rows (dicts of stored values), builds 3.0 instances and saves them with port.save, which counts
both sides for the report. v2 ids that became UUIDs are recorded in port.ids["<v2 table>"] for later steps.
"""

from django.contrib.auth.models import Group, Permission
from django.utils import timezone

from apps.contacts.models import Contact, ContactSettings, DismissedDuplicate, Interaction, Relationship, Tag
from apps.habits.models import Entry, Habit, HabitSettings
from apps.places.models import Group as PlaceGroup, GroupPreference, Place
from nilaya.analytics.models import Usage
from nilaya.apikeys.models import ApiKey, Device
from nilaya.feeds.models import Feed
from nilaya.maintenance.models import Run
from nilaya.notifications.models import Notification, NotificationChannel, SentReminder
from nilaya.users.models import TwoFactor, User, UserGroup

from .source import text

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


def _on(*names):
    """{"x_at": "x_on", ...} for the datetime renames."""
    return {n: n[:-3] + "_on" for n in names}


def users(p):
    """Accounts, groups and Django permissions."""
    plain = lambda r: "" if r["description"] == NO_DESCRIPTION else text(r["description"])
    p.copy(UserGroup, "users_usergroup", set={"description": plain})
    p.copy(User, "users_comptechuser", rename={"time_zone": "timezone"},
           set={"description": plain, "kind": User.Kind.MEMBER, "home": ""})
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
    p.copy(Group.permissions.through, "auth_group_permissions", set=to_new, where=grant,
           expected=sum(1 for r in p.rows("auth_group_permissions") if grant(r)))
    p.copy(User.groups.through, "users_comptechuser_groups", rename={"user_id": "comptechuser_id"})
    p.copy(User.user_permissions.through, "users_comptechuser_user_permissions", rename={"user_id": "comptechuser_id"},
           set=to_new, where=grant, expected=sum(1 for r in p.rows("users_comptechuser_user_permissions") if grant(r)))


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
                                          **_on("created_at", "updated_at")})
    p.copy(Entry, "habits_entry", rename=_on("updated_at"))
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
    now = timezone.now()
    p.copy(PlaceGroup, "map_locationgroup", new_ids=True, rename={"public": "is_public"},
           set={"created_at": now, "updated_at": now}, note="no v2 times: created/updated set to the copy's time")
    p.copy(Place, "map_location", maps={"group_id": "map_locationgroup"},
           rename={"created_at": "updated_on", "updated_at": "updated_on"}, note="created_at: v2's last update")
    p.copy(GroupPreference, "map_grouppreference", maps={"group_id": "map_locationgroup"})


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


STEPS = [users, platform, habits, contacts, places]
