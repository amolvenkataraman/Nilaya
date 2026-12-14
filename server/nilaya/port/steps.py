"""The copy, one step per group of v2 tables, in dependency order (docs/v3/DATA_MODEL.md has the field list).

Each step reads v2 rows (dicts of stored values), builds 3.0 instances and saves them with port.save, which counts
both sides for the report. v2 ids that became UUIDs are recorded in port.ids["<v2 table>"] for later steps.
"""

from django.contrib.auth.models import Group, Permission

from nilaya.users.models import User, UserGroup

from .source import day, flag, js, text, uid, when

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


def users(p):
    """Accounts, groups and Django permissions."""
    p.save(UserGroup, (UserGroup(
        id=r["id"], name=r["name"], picture=text(r["picture"]) or None, priority=r["priority"], public=flag(r["public"]),
        description="" if r["description"] == NO_DESCRIPTION else text(r["description"]),
    ) for r in p.rows("users_usergroup")), v2="users_usergroup")

    p.save(User, (User(
        id=uid(r["id"]), password=r["password"], last_login=when(r["last_login"]), is_superuser=flag(r["is_superuser"]),
        username=r["username"], first_name=r["first_name"], last_name=r["last_name"], email=r["email"],
        is_staff=flag(r["is_staff"]), is_active=flag(r["is_active"]), date_joined=when(r["date_joined"]),
        kind=User.Kind.MEMBER, home="", birthday=day(r["birthday"]), time_zone=r["timezone"] or "Canada/Eastern",
        description="" if r["description"] == NO_DESCRIPTION else text(r["description"]),
        profile_picture=r["profile_picture"], preferences=js(r["preferences"], {}),
    ) for r in p.rows("users_comptechuser")), v2="users_comptechuser")

    through = User.user_groups.through
    p.save(through, (through(user_id=uid(r["comptechuser_id"]), usergroup_id=r["usergroup_id"])
                     for r in p.rows("users_comptechuser_user_groups")), v2="users_comptechuser_user_groups")

    if p.src.count("users_comptechuser_friends") or p.src.count("users_friendrequest"):
        p.warn(f"Friends ({p.src.count('users_comptechuser_friends')} links) and friend requests "
               f"({p.src.count('users_friendrequest')}) were not copied: 3.0 has no friends list.")

    # Django groups and permissions: matched by name and by (app label, codename), not by v2's numeric ids.
    p.save(Group, (Group(id=r["id"], name=r["name"]) for r in p.rows("auth_group")), v2="auth_group")
    perms = _permissions(p)
    through = Group.permissions.through
    rows = [through(group_id=r["group_id"], permission_id=perms[r["permission_id"]])
            for r in p.rows("auth_group_permissions") if r["permission_id"] in perms]
    p.save(through, rows, v2="auth_group_permissions", expected=len(rows))
    through = User.groups.through
    p.save(through, (through(user_id=uid(r["comptechuser_id"]), group_id=r["group_id"])
                     for r in p.rows("users_comptechuser_groups")), v2="users_comptechuser_groups")
    through = User.user_permissions.through
    rows = [through(user_id=uid(r["comptechuser_id"]), permission_id=perms[r["permission_id"]])
            for r in p.rows("users_comptechuser_user_permissions") if r["permission_id"] in perms]
    p.save(through, rows, v2="users_comptechuser_user_permissions", expected=len(rows))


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


STEPS = [users]
