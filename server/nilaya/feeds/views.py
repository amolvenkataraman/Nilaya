"""/feeds/<token>.ics: a private feed. The platform keeps the tokens (models.Feed), the routing and the response's
headers; each app builds its own kind's text (ctx.feed in its register: apps/calendar/feed.py, apps/tasks/feed.py)."""

from django.db.models import F
from django.http import Http404, HttpResponse
from django.utils import timezone

from nilaya import registry
from nilaya.sdk import context

from .models import Feed


def feed(request, token):
    f = Feed.from_token(token)
    build = context.HOOKS.feeds.get(f.kind) if f is not None and f.kind in registry.active.feeds else None
    if build is None:  # a feed of an app that's off doesn't exist
        raise Http404
    Feed.objects.filter(pk=f.pk).update(fetches=F("fetches") + 1, last_fetched_at=timezone.now())
    resp = HttpResponse(build(f, request), content_type="text/calendar; charset=utf-8")
    resp["Cache-Control"] = "private, max-age=300"
    resp["X-Robots-Tag"] = "noindex"
    return resp
