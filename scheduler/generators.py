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
from dataclasses import dataclass
from typing import Optional, Union

from django.core.cache import cache

from . import recurrence as rec
from .models import KINDS_CONFIG, Event, valid_colour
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
    e = Event(calendar=cal, name=(o.name or "Untitled")[:256], description=o.description or None,
              colour=o.colour.lower() if valid_colour(o.colour) else None, icon=o.icon or None, tags=list(o.tags),
              transparency="busy" if o.busy else "free")
    tz = cal.tz
    if isinstance(o.start, dt.datetime):
        e.kind = "event" if o.end else "deadline"
        e.startdate, e.enddate = o.start.astimezone(rec.UTC), o.end.astimezone(rec.UTC) if o.end else None
    else:
        end = o.end if o.end and o.end > o.start else o.start + dt.timedelta(days=1)
        e.kind, e.allday, e.start_date, e.end_date = "all_day", True, o.start, end
        e.startdate, e.enddate = rec.local_midnight(o.start, tz), rec.local_midnight(end, tz)
    e.created_on = e.updated_on = e.startdate  # stable, so an unchanged list keeps its ETag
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
    return (int(cal_id), uid) if cal_id.isdigit() and uid else None


def find(cal, uid):
    """One occurrence by uid (uids start with their date), as an Event, or None."""
    try:
        day = dt.date.fromisoformat(uid[:10])
    except ValueError:
        return None
    return next((e for e in _made(cal, day, day) if e.occurrence_id == f"{PREFIX}{cal.id}:{uid}"), None)


# ---------------------------------------------------------------- built-in providers

def _date(v, what):
    try:
        return dt.date.fromisoformat(str(v))
    except ValueError:
        raise ValueError(f"{what} must be a date (YYYY-MM-DD)")


class Rotation:
    """School-day rotation: the weekdays from `first` to `last` (inclusive) take `labels` in turn, all day; dates in
    `skip` ("YYYY-MM-DD", or "YYYY-MM-DD/YYYY-MM-DD" for a range) are days off and don't advance the cycle.
    spec: {"first", "last", "labels": ["Day 1", "Day 2"], "weekdays": [1..7] (ISO, default Mon–Fri), "skip": [...]}"""

    MAX_DAYS = 3660

    def clean(self, spec):
        first, last = _date(spec.get("first"), "first"), _date(spec.get("last"), "last")
        if last < first or (last - first).days > self.MAX_DAYS:
            raise ValueError("last must be on or after first, at most ten years later")
        labels = [str(x).strip()[:64] for x in spec.get("labels") or [] if str(x).strip()]
        if not 1 <= len(labels) <= 20:
            raise ValueError("Give 1 to 20 labels")
        weekdays = sorted({int(d) for d in spec.get("weekdays") or [1, 2, 3, 4, 5] if str(d).isdigit() and 1 <= int(d) <= 7})
        if not weekdays:
            raise ValueError("weekdays are 1 (Monday) to 7 (Sunday)")
        skip = []
        for s in list(spec.get("skip") or [])[:400]:
            a, _, b = str(s).partition("/")
            a, b = _date(a, "skip"), _date(b, "skip") if b else None
            skip.append(f"{a}/{b}" if b and b > a else str(a))
        return {"first": str(first), "last": str(last), "labels": labels, "weekdays": weekdays, "skip": skip}

    def generate(self, spec, first, last, tz):
        off = set()
        for s in spec["skip"]:
            a, _, b = s.partition("/")
            a = dt.date.fromisoformat(a)
            b = dt.date.fromisoformat(b) if b else a
            off.update(a + dt.timedelta(days=i) for i in range((b - a).days + 1))
        weekdays, labels = set(spec["weekdays"]), spec["labels"]
        day, end, n = dt.date.fromisoformat(spec["first"]), min(last, dt.date.fromisoformat(spec["last"])), 0
        while day <= end:
            if day.isoweekday() in weekdays and day not in off:
                if day >= first:
                    yield Occurrence(uid=str(day), name=labels[n % len(labels)], start=day)
                n += 1
            day += dt.timedelta(days=1)
