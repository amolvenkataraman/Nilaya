"""The tasks feed (ctx.feed("tasks", build), apps/tasks/app.py): open tasks due from 30 days ago on, as ICS. A task
due "that day" (23:59) is an all-day entry; others are 15 minutes at their due time."""

import datetime

from django.utils import timezone

from nilaya.feeds import ics
from nilaya.users import preferences
from nilaya.utils import site_url

from .service import visible_tasks


def build(feed, request):
    now = timezone.now()
    site = site_url(request)
    tz = preferences.zone(feed.user)
    items = []
    for t in visible_tasks(feed.user).filter(done=False, due_at__isnull=False,
                                             due_at__gte=now - datetime.timedelta(days=30)).select_related("project"):
        local = timezone.localtime(t.due_at, tz)
        item = {"uid": f"task-{t.id}@nilaya", "summary": t.title, "url": f"{site}/tasks?task={t.id}",
                "description": t.description, "categories": t.project.name if t.project_id else "Tasks"}
        if (local.hour, local.minute) == (23, 59):  # "due that day": an all-day entry reads better on phones
            item.update(all_day=True, start=local.date())
        else:
            item.update(start=t.due_at, end=t.due_at + datetime.timedelta(minutes=15))
        items.append(item)
    return ics.calendar("Nilaya Tasks", items)
