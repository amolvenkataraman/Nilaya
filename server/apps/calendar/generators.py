"""Generated calendars: events a provider computes when they're asked for. None are stored.

A generated calendar is a Calendar with kind "generated" and generator = {"provider": key, "spec": {...}}. The
providers are listed in calendar_kinds.json (generated.providers: key → dotted path, label, description, example
spec). A provider is a class with

    clean(spec) -> spec                     the calendar's spec checked and normalised (ValueError: a readable reason)
    generate(spec, first, last, tz) -> iterable of Occurrence
                                            what falls on the days first..last (dates in tz, the calendar's zone)

generate must be pure (the same spec, days and zone give the same occurrences): results are cached, keyed by
provider, spec, zone and days. A provider whose generation is measured slower than generated.slow_ms is "slow"
(GET /calendar/calendars?generated=true says so): the web app asks for each such calendar in a request of its own.
See docs/calendar/KINDS.md.
"""

import datetime as dt
import hashlib
import importlib
import json
import logging
import time
import uuid
from dataclasses import dataclass
from typing import Optional, Union

from django.core.cache import cache

from nilaya.colours import to_hex

from . import recurrence as rec
from .models import KINDS_CONFIG, Event
from .service import overlaps

log = logging.getLogger(__name__)
CONFIG = KINDS_CONFIG["generated"]
PREFIX = "gen:"  # occurrence ids: gen:<calendar id>:<uid>


@dataclass(frozen=True)
class Occurrence:
    """start/end: dates for an all-day occurrence (end exclusive, default the next day), aware datetimes for a timed
    one (no end: a deadline). uid: stable, unique within the calendar, and starting with the occurrence's local date
    (YYYY-MM-DD), which is how one occurrence is found again (GET /calendar/events/gen:…)."""
    uid: str
    name: str
    start: Union[dt.date, dt.datetime]
    end: Optional[Union[dt.date, dt.datetime]] = None
    description: str = ""
    colour: str = ""
    icon: str = ""
    tags: tuple = ()
    busy: bool = False


def providers():
    return CONFIG["providers"]


def provider(key):
    """The provider object for a key (KeyError when there's none)."""
    path = providers()[key]["path"]
    module, _, name = path.rpartition(".")
    return getattr(importlib.import_module(module), name)()


def clean(generator):
    """{"provider", "spec"} checked by its provider; ValueError otherwise."""
    if not isinstance(generator, dict) or generator.get("provider") not in providers():
        raise ValueError("Unknown provider")
    return {"provider": generator["provider"], "spec": provider(generator["provider"]).clean(generator.get("spec") or {})}


# ---------------------------------------------------------------- cost

def _cost_key(key):
    return f"calendar:gen:ms:{key}"


def slow(key):
    """Measured slower than slow_ms (a running average of uncached generations; unmeasured counts as fast)."""
    return (cache.get(_cost_key(key)) or 0) > CONFIG["slow_ms"]


def _measure(key, ms):
    old = cache.get(_cost_key(key))
    cache.set(_cost_key(key), ms if old is None else 0.7 * old + 0.3 * ms, None)


# ---------------------------------------------------------------- occurrences

def _days(start, end, tz):
    """The local dates [start, end) touches."""
    return start.astimezone(tz).date(), (end - dt.timedelta(microseconds=1)).astimezone(tz).date()


def generate(cal, first, last):
    """A calendar's occurrences on the days first..last, cached."""
    g = cal.generator or {}
    key, spec = g.get("provider"), g.get("spec") or {}
    p = provider(key)
    digest = hashlib.sha1(json.dumps([key, getattr(p, "version", 1), spec, str(cal.tz)], sort_keys=True).encode())
    ck = f"calendar:gen:{digest.hexdigest()}:{first}:{last}"
    out = cache.get(ck)
    if out is None:
        t = time.perf_counter()
        out = list(p.generate(spec, first, last, cal.tz))
        _measure(key, (time.perf_counter() - t) * 1000)
        cache.set(ck, out, CONFIG["cache_seconds"])
    return out


def _made(cal, first, last):
    """The calendar's events on the days first..last. A broken provider or spec leaves the calendar empty (logged),
    not the list it's shown in."""
    try:
        return [as_event(cal, o) for o in generate(cal, first, last)]
    except Exception:
        log.exception("Generated calendar %s failed", cal.id)
        return []


def as_event(cal, o):
    """An unsaved Event for one occurrence, so it's listed like any other (read-only)."""
    e = Event(calendar=cal, name=(o.name or "Untitled")[:256], description=o.description or "",
              colour=to_hex(o.colour, ""), icon=o.icon or "", tags=list(o.tags),
              transparency="busy" if o.busy else "free")
    tz = cal.tz
    if isinstance(o.start, dt.datetime):
        e.kind = "event" if o.end else "deadline"
        e.start_at, e.end_at = o.start.astimezone(rec.UTC), o.end.astimezone(rec.UTC) if o.end else None
    else:
        end = o.end if o.end and o.end > o.start else o.start + dt.timedelta(days=1)
        e.kind, e.start_on, e.end_on = "all_day", o.start, end
        e.start_at, e.end_at = rec.local_midnight(o.start, tz), rec.local_midnight(end, tz)
    e.created_at = e.updated_at = e.start_at  # stable, so an unchanged list keeps its ETag
    e.occurrence_id = f"{PREFIX}{cal.id}:{o.uid}"
    return e


def events(cal, start, end):
    """A generated calendar's events overlapping [start, end)."""
    first, last = _days(start, end, cal.tz)
    return [e for e in _made(cal, first, last) if overlaps(e, start, end)]


def parse_ident(ident):
    """'gen:<calendar id>:<uid>' → (calendar id, uid), else None."""
    s = str(ident)
    if not s.startswith(PREFIX):
        return None
    cal_id, _, uid = s[len(PREFIX):].partition(":")
    try:
        return (uuid.UUID(cal_id), uid) if uid else None
    except ValueError:
        return None


def find(cal, uid):
    """One occurrence by uid (uids start with their date), as an Event, or None."""
    try:
        day = dt.date.fromisoformat(uid[:10])
    except ValueError:
        return None
    return next((e for e in _made(cal, day, day) if e.occurrence_id == f"{PREFIX}{cal.id}:{uid}"), None)

