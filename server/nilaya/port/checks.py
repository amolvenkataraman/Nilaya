"""After the copy: checks that what must not change didn't, value by value against the v2 database.

Each check compares a v2 query with the same thing in 3.0 and reports how many rows differ (with a few examples).
A failed check rolls the whole copy back, like a count that doesn't match.
"""

from dataclasses import dataclass, field

from django.db.models import Count


@dataclass
class Check:
    name: str
    compared: int = 0
    differ: list = field(default_factory=list)

    @property
    def ok(self):
        return not self.differ


def _compare(name, v2_rows, v3_rows):
    """Two {key: value} maps: every key in both, with equal values."""
    c = Check(name, compared=len(v2_rows))
    for k in v2_rows.keys() | v3_rows.keys():
        if v2_rows.get(k, "<missing>") != v3_rows.get(k, "<missing>"):
            c.differ.append(f"{k}: v2 {v2_rows.get(k, '<missing>')!r}, 3.0 {v3_rows.get(k, '<missing>')!r}")
    return c


def run(p):
    from apps.calendar.models import Attendee, Event
    from apps.contacts.models import Contact
    from apps.photos.models import FacePerson, Library, Photo
    from apps.places.models import Place
    from apps.tasks.models import Task
    from nilaya.apikeys.models import ApiKey, Device
    from nilaya.feeds.models import Feed
    from nilaya.users.models import TwoFactor, User

    from .source import js, uid, when

    src = p.src
    checks = []

    # Photos: the file, its hashes (they sign every photo link) and its time, byte for byte.
    cols = ("filepath", "raw_filepath", "orig_filepath", "photo_hash", "thumbnail_hash", "md5_hash", "thumb_version",
            "date_taken")
    v2 = {uid(r["id"]): tuple(when(r[c]) if c == "date_taken" else r[c] for c in cols) for r in src.rows("photos_photo")}
    v3 = {r[0]: tuple(r[1:]) for r in Photo._base_manager.values_list("id", *cols)}
    checks.append(_compare("Photo files, hashes and times", v2, v3))
    v2 = {r["id"]: r["location"] for r in src.rows("photos_album")}
    checks.append(_compare("Library folders", v2, dict(Library._base_manager.values_list("id", "path"))))

    # Secrets: passwords, two-step sign-in, keys, devices and feed links work exactly as before.
    checks.append(_compare("Password hashes", {uid(r["id"]): r["password"] for r in src.rows("users_comptechuser")},
                           {u: pw for u, pw in User.objects.values_list("id", "password")}))
    checks.append(_compare("Two-step sign-in secrets",
                           {uid(r["user_id"]): (r["secret"], r["last_step"]) for r in src.rows("users_twofactor")},
                           {u: (s, n) for u, s, n in TwoFactor.objects.values_list("user_id", "secret", "last_step")}))
    for table, model in (("apikeys_apikey", ApiKey), ("apikeys_device", Device), ("feeds_feed", Feed)):
        checks.append(_compare(f"{model._meta.verbose_name.capitalize()} tokens",
                               {uid(r["id"]): (r["prefix"], r["hashed"]) for r in src.rows(table)},
                               {i: (pre, h) for i, pre, h in model.objects.values_list("id", "prefix", "hashed")}))

    # References between apps resolve (they're UUIDs without a foreign key).
    places = set(Place.objects.values_list("id", flat=True))
    contacts = set(Contact.objects.values_list("id", flat=True))
    for name, refs, known in (
        ("Event places", Event.objects.exclude(place_ref=None).values_list("id", "place_ref"), places),
        ("Attendee contacts", Attendee.objects.exclude(contact_ref=None).values_list("id", "contact_ref"), contacts),
        ("Face people's contacts", FacePerson.objects.exclude(contact_ref=None).values_list("id", "contact_ref"),
         contacts),
    ):
        c = Check(f"{name} resolve")
        for row_id, ref in refs:
            c.compared += 1
            if ref not in known:
                c.differ.append(f"{row_id} → {ref} (missing)")
        checks.append(c)
    events = {str(i) for i in Event.objects.values_list("id", flat=True)}
    c = Check("Tasks made from events point at events")
    for task_id, ref in Task.objects.exclude(event_ref="").values_list("id", "event_ref"):
        c.compared += 1
        if ref.split(":")[0] not in events:
            c.differ.append(f"{task_id} → {ref}")
    checks.append(c)

    # Recurring events repeat exactly as before: same rule, start, exceptions and end.
    rcols = ("rrule", "exdates", "rdates", "recurrence_end", "start_at", "time_zone")
    v2 = {uid(r["id"]): (r["rrule"], js(r["exdates"], []), js(r["rdates"], []), when(r["recurrence_end"]),
                         when(r["startdate"]), r["time_zone"])
          for r in src.rows("scheduler_event") if r["rrule"]}
    v3 = {r[0]: tuple(r[1:]) for r in Event.objects.exclude(rrule="").values_list("id", *rcols)}
    checks.append(_compare("Repeating events", v2, v3))

    # What people see: open tasks per project, and each person's totals.
    v2 = {}
    for r in src.rows("scheduler_todo"):
        if not r["completed"]:
            k = uid(r["project_id"])
            v2[k] = v2.get(k, 0) + 1
    v3 = dict(Task.objects.filter(done=False).values_list("project_id").annotate(n=Count("id")))
    checks.append(_compare("Open tasks per project", v2, v3))
    # One count per kind: three counts in one query join tasks x contacts x photos per person (billions of rows).
    per_kind = [dict(User.objects.annotate(n=Count(rel)).values_list("id", "n")) for rel in ("tasks", "contacts", "photos")]
    v3 = {u: tuple(kind.get(u, 0) for kind in per_kind) for u in per_kind[0]}
    counts = {}
    for table, col, i in (("scheduler_todo", "user_id", 0), ("contacts_person", "owner_id", 1),
                          ("photos_photo", "owner_id", 2)):
        for r in src.rows(table):
            k = uid(r[col])
            counts.setdefault(k, [0, 0, 0])[i] += 1
    v2 = {u: tuple(counts.get(u, [0, 0, 0])) for u in v3}
    checks.append(_compare("Tasks, contacts and photos per person", v2, v3))
    return checks


def table(checks, every=False):
    """The checks as a Markdown table, then the first few differences of each that failed (all of them: `every`)."""
    out = ["| check | compared | differ |", "|---|---:|---:|"]
    for c in checks:
        out.append(f"| {c.name} | {c.compared} | {len(c.differ) or ''}{'' if c.ok else ' **failed**'} |")
    for c in checks:
        if not c.ok:
            shown = c.differ if every else c.differ[:5]
            out += ["", f"{c.name}, {'all' if every else 'first'} differences:", ""] + [f"- {d}" for d in shown]
    return "\n".join(out)
