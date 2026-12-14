"""Shared parts of /api/v3/tasks/: access checks, applying edits, filters, sorting and paging."""

import base64
import binascii
import datetime
import json
import uuid

from django.db.models import Count, IntegerField, OuterRef, Q, Subquery
from django.db.models.functions import Coalesce
from django.shortcuts import get_object_or_404
from django.utils import timezone
from ninja.errors import HttpError

from nilaya.users import preferences
from nilaya.users.models import User

from . import service as svc
from .models import Bucket, Comment, Label, Project, Relation, Reminder, Task
from .schemas import _clean

# ================================================================ helpers

def _count(qs, fk):
    """COUNT(*) of qs rows pointing at the outer task, as a correlated subquery. Four of these cost a few
    index lookups per returned row; four COUNT(DISTINCT) over joins made Postgres expect millions of rows
    and spend about a second JIT-compiling even an empty list."""
    sub = qs.filter(**{fk: OuterRef("pk")}).order_by().values(fk).annotate(c=Count("*")).values("c")
    return Coalesce(Subquery(sub, output_field=IntegerField()), 0)


def _tasks_qs(user):
    return (svc.visible_tasks(user)
            .select_related("owner")
            .prefetch_related("labels", "assignees", "reminders")
            .annotate(n_sub=_count(Task.objects.all(), "parent"),
                      n_sub_done=_count(Task.objects.filter(done=True), "parent"),
                      n_comments=_count(Comment.objects.all(), "task"),
                      n_relations=_count(Relation.objects.all(), "task")))


def _task(user, task_id, edit=False):
    t = get_object_or_404(_tasks_qs(user), id=task_id)
    if edit and not svc.can_edit_task(user, t):
        raise HttpError(403, "You can only view this task")
    return t


def _project(user, project_id, role="read"):
    p = get_object_or_404(Project, id=project_id)
    r = svc.project_role(user, p)
    if r is None:
        raise HttpError(404, "Project not found")
    if not svc.has_role(r, role):
        raise HttpError(403, "Not allowed in this project")
    return p


def _project_out(p, user, counts):
    members = p.members.all()  # prefetched for lists
    return {**{f: getattr(p, f) for f in ("id", "parent_id", "name", "description", "colour", "is_inbox",
                                          "archived", "favorite", "position", "default_view")},
            "role": svc.project_role(user, p, members), "shared": p.owner_id != user.id or bool(members), "owner": p.owner,
            "open_count": counts.get(p.id, (0, 0))[0], "done_count": counts.get(p.id, (0, 0))[1]}


def _assignees(t, usernames):
    """Assignees must be able to see the task: the project's owner and members (just the owner for a
    loose task). People already assigned can stay."""
    users = list(User.objects.filter(username__in=usernames))
    if len(users) != len(set(usernames)):
        raise HttpError(400, "Unknown user in assignees")
    allowed = svc.assignable_user_ids(t) | set(t.assignees.values_list("id", flat=True))
    if any(u.id not in allowed for u in users):
        raise HttpError(400, "Assignees must be members of the task's project")
    return users


def _history_time(user, value, what):
    """Imported timestamps: real moments in the past (a day of clock skew allowed); zoneless ones in the user's zone."""
    if value is None:
        return None
    value = preferences.aware(value, preferences.zone(user))
    if value > timezone.now() + datetime.timedelta(days=1) or value.year < 1990:
        raise HttpError(400, f"{what} must be a past date")
    return value


def _apply_task(user, t, data):
    if data.get("created_at"):
        t.created_at = _history_time(user, data["created_at"], "created_at")
    if data.get("import_ref") is not None:
        t.import_ref = _clean(data["import_ref"])[:64]
    if data.get("done"):  # create, already completed (no repeat step: it's history)
        t.done = True
        t.done_at = _history_time(user, data.get("done_at"), "done_at") or timezone.now()
    elif data.get("done_at") and t.done:  # backfill on an existing completed task
        t.done_at = _history_time(user, data["done_at"], "done_at")
    simple = {"title": "title", "due": "due_at", "start": "start_at", "end": "end_at", "priority": "priority",
              "percent": "percent_complete", "time_spent_min": "time_spent_min", "repeat": "repeat",
              "repeat_every_s": "repeat_every_s", "favorite": "favorite", "colour": "colour"}
    tz = preferences.zone(user)
    for key, field in simple.items():
        if key in data:
            value = data[key]
            setattr(t, field, _clean(value) if key == "title" else preferences.aware(value, tz))
    if "description" in data:
        t.description = _clean(data["description"])  # plain text; the UIs render it as text
    if "parent_id" in data and data["parent_id"] != t.parent_id:  # re-checked only when it changes
        if data["parent_id"] is None:
            t.parent = None
        else:
            parent = _task(user, data["parent_id"], edit=True)  # adding a subtask edits the parent
            if parent.id == t.id or (t.id and _is_descendant(parent, t.id)):
                raise HttpError(400, "A task can't be its own subtask")
            t.parent = parent
    if t.repeat in ("after_due", "after_done") and not t.repeat_every_s:
        raise HttpError(400, "repeat_every_s is needed for this repeat")


def _is_descendant(task, ancestor_id):
    seen = 0
    while task.parent_id and seen < 50:
        if task.parent_id == ancestor_id:
            return True
        task = task.parent
        seen += 1
    return False


def _set_m2m(user, t, data):
    if data.get("labels") is not None:
        # Labels are per user: replace the editor's own, keep the ones other people put on the task.
        labels = list(Label.objects.filter(id__in=data["labels"], owner=user))
        others = list(t.labels.exclude(owner=user))
        t.labels.set(labels + others)
    if data.get("assignees") is not None:
        t.assignees.set(_assignees(t, data["assignees"]))
    if data.get("reminders") is not None:
        t.reminders.all().delete()
        for r in data["reminders"]:
            rem = Reminder(task=t, **r)
            if not rem.relative_to and not rem.at:
                raise HttpError(400, "A reminder needs a time or relative_to")
            rem.resolve()
            rem.save()


def _uuids(text):
    """The UUIDs in a comma-separated list (anything else is skipped)."""
    out = []
    for x in str(text).split(","):
        try:
            out.append(uuid.UUID(x.strip()))
        except ValueError:
            pass
    return out


def _filter(qs, user, *, view="", project=None, label="", priority_min=None, q="", done=None,
            due_before=None, due_after=None, parent=None, top_level=False, assignee="", done_after=None):
    now = timezone.now()
    tz = preferences.zone(user)
    # Local midnights: replace(hour=…) on today's time keeps today's UTC offset, an hour off across a DST change.
    start_today, end_today = preferences.midnight_bounds(timezone.localtime(now, tz).date(), tz)
    if view == "today":
        qs = qs.filter(due_at__lt=end_today)
    elif view == "upcoming":  # today and the 7 days after it
        qs = qs.filter(due_at__gte=start_today,
                       due_at__lt=preferences.midnight_bounds(start_today.date(), tz, 8)[1])
    elif view == "overdue":
        qs = qs.filter(due_at__lt=now)
    elif view == "nodate":
        qs = qs.filter(due_at__isnull=True)
    elif view == "favorites":
        qs = qs.filter(favorite=True)
    elif view == "assigned":
        qs = qs.filter(assignees=user)
    if view == "done":
        done = True
    if done is not None:
        qs = qs.filter(done=done)
    elif view in ("today", "upcoming", "overdue", "nodate", "favorites", "assigned", ""):
        qs = qs.filter(done=False) if view or project is None else qs
    if project:
        qs = qs.filter(project_id=project)
    else:
        qs = qs.exclude(project__archived=True)
    if label:
        for lid in _uuids(label):
            qs = qs.filter(labels__id=lid)
    if priority_min is not None:
        qs = qs.filter(priority__gte=priority_min)
    if q:
        qs = qs.filter(Q(title__icontains=q) | Q(description__icontains=q))
    if due_before:
        qs = qs.filter(due_at__lt=due_before)
    if due_after:
        qs = qs.filter(due_at__gte=due_after)
    if parent:
        qs = qs.filter(parent_id=parent)
    elif top_level:
        qs = qs.filter(parent__isnull=True)
    if assignee:
        qs = qs.filter(assignees__username=assignee)
    if done_after:
        qs = qs.filter(done_at__gte=done_after)
    return qs


# Sort keys as (field, descending, nullable); the id breaks ties, so keyset paging never skips or repeats a row.
SORTS = {"position": [("position", False, False), ("created_at", False, False)],
         "due": [("due_at", False, True), ("priority", True, False)],
         "priority": [("priority", True, False), ("due_at", False, True)],
         "created": [("created_at", True, False)], "updated": [("updated_at", True, False)],
         "title": [("title", False, False)], "done": [("done_at", True, True)]}
SORTS = {k: v + [("id", False, False)] for k, v in SORTS.items()}
_DATES = {"due_at", "created_at", "updated_at", "done_at"}
PAGE_MAX = 500


def _cursor(sort, t):
    vals = []
    for f, _d, _n in SORTS[sort]:
        v = getattr(t, f)
        vals.append(v.isoformat() if isinstance(v, datetime.datetime) else str(v) if isinstance(v, uuid.UUID) else v)
    return base64.urlsafe_b64encode(json.dumps([sort, vals], separators=(",", ":")).encode()).decode().rstrip("=")


def _uncursor(sort, cursor):
    try:
        if len(cursor) > 2000:
            raise ValueError
        got, vals = json.loads(base64.urlsafe_b64decode(cursor + "=" * (-len(cursor) % 4)))
        keys = SORTS[sort]
        if got != sort or len(vals) != len(keys):
            raise ValueError
        out = []
        for (f, _d, _n), v in zip(keys, vals):
            if v is None:
                out.append(None)
            elif f in _DATES:
                out.append(datetime.datetime.fromisoformat(v))
            elif f == "id":
                out.append(uuid.UUID(v))
            elif f == "position":
                out.append(float(v))
            elif f == "priority":
                out.append(int(v))
            else:
                out.append(str(v))
        return out
    except (ValueError, TypeError, KeyError, binascii.Error):
        raise HttpError(400, "Invalid cursor (it belongs to another sort, or is damaged)")


def _page(qs, sort, limit, cursor="", offset=0):
    """One page in `sort` order, keyset-paged after `cursor` (offset still works without one).
    Returns (items, next cursor or None)."""
    keys = SORTS[sort]
    if cursor:
        qs = qs.filter(svc.keyset_after(keys, _uncursor(sort, cursor)))
        offset = 0
    rows = list(qs.order_by(*svc.keyset_order(keys))[offset:offset + limit + 1])
    more = len(rows) > limit
    rows = rows[:limit]
    return rows, (_cursor(sort, rows[-1]) if more and rows else None)


def _bucket_filter(project_id, bucket_id):
    """A board column's tasks: the bucket's own, and in the first open column also tasks without a valid
    bucket (as the board shows them)."""
    buckets = list(Bucket.objects.filter(project_id=project_id).order_by("position", "id").values_list("id", "is_done"))
    ids = [b for b, _ in buckets]
    first = next((b for b, d in buckets if not d), ids[0] if ids else None)
    if bucket_id == first:
        return Q(bucket_id=bucket_id) | Q(bucket__isnull=True) | ~Q(bucket_id__in=ids)
    return Q(bucket_id=bucket_id)


def _anchor(project_id, task_id):
    if task_id is None:
        return None
    t = Task.objects.filter(project_id=project_id, id=task_id).first()
    if t is None:
        raise HttpError(400, "after/before must be a task in the same project")
    return t
