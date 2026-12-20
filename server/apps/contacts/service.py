"""Contacts domain logic shared by the API, importers and reminders.

- clean(data): strict validation of API input (raises ValueError with a readable message)
- apply(contact, cleaned): write cleaned fields, tags and groups
- plan_import / commit_import: preview counts and the actual import, with dedupe (rules in matching.py)
- duplicates(owner) / merge(keep, other, choices) / delete(owner, qs); merge and delete send nilaya.sdk.signals
- export_vcf / export_csv, sanitize_photo
- ContactsService: what other apps may call (services.get("contacts"), registered in app.py)
Every function takes an owner or an owner-scoped object; nothing crosses users.
"""

import copy
import csv
import datetime
import io
import re
import uuid

from django.db import IntegrityError, transaction
from django.db.models import Q

from nilaya.sdk.signals import contact_deleted, contacts_merged
from nilaya.users.models import User

from . import matching as M
from . import profiles
from . import records as R
from .models import Contact, DismissedDuplicate, Interaction, Relationship, Tag
from .vcard import to_vcard

SCALARS = ["prefix", "first_name", "middle_name", "last_name", "suffix", "nickname", "display_name",
           "company", "title", "department"]
LONG_TEXT = ["how_met", "notes"]
LISTS = {"emails": "value", "phones": "phone", "addresses": None, "links": "url", "custom_fields": None}
MERGE_FIELDS = SCALARS + LONG_TEXT + ["birthday", "anniversary_on", "keep_in_touch_days", "account", "avatar"]
# What Person.name reads: load these (with .only()) wherever a list shows names, so no row loads a deferred field.
NAME_FIELDS = ("id", "first_name", "middle_name", "last_name", "display_name", "nickname", "company", "emails")
BIRTHDAY_FIELDS = ("birthday_year", "birthday_month", "birthday_day")  # with NAME_FIELDS where birthdays and ages show


# ------------------------------------------------------------------ validation (API)

def _birthday(v):
    v = (v or "").strip()
    if not v:
        return None, None, None
    m = re.fullmatch(r"(\d{4}|-)-(\d{2})-(\d{2})", v)
    if not m:
        raise ValueError("Birthday must look like 1990-05-17, or --05-17 without a year")
    y = None if m.group(1) == "-" else int(m.group(1))
    mo, d = int(m.group(2)), int(m.group(3))
    try:
        datetime.date(y or 2000, mo, d)
    except ValueError:
        raise ValueError("That birthday isn't a real date") from None
    return y, mo, d


def clean(data):
    """Validate and normalise ContactIn fields that are present in `data`."""
    out = {}
    for k in SCALARS:
        if k in data:
            out[k] = R.text(data[k], 32 if k in ("prefix", "suffix") else R.TEXT_MAX)
    for k in LONG_TEXT:
        if k in data:
            out[k] = R.text(data[k], R.NOTES_MAX)
    if "emails" in data:
        out["emails"] = []
        for e in data["emails"] or []:
            if not (e.get("value") or "").strip():
                continue
            v = R.clean_email(e["value"])
            if not v:
                raise ValueError(f"“{e['value'][:60]}” isn't a valid email address")
            out["emails"].append({"label": R.label(e.get("label")), "value": v})
    if "phones" in data:
        out["phones"] = []
        for p in data["phones"] or []:
            if not (p.get("value") or "").strip():
                continue
            v = R.clean_phone(p["value"])
            if not v:
                raise ValueError(f"“{p['value'][:60]}” isn't a valid phone number")
            out["phones"].append({"label": R.label(p.get("label")), "value": v})
    if "addresses" in data:
        rec = R.new()
        for a in data["addresses"] or []:
            R.add_address(rec, a.get("label", ""), a.get("street", ""), a.get("city", ""), a.get("region", ""),
                          a.get("postcode", ""), a.get("country", ""))
        out["addresses"] = rec["addresses"]
    if "profiles" in data:
        out["profiles"] = {}
        for net, raw in (data["profiles"] or {}).items():
            if net not in profiles.NETWORKS:
                raise ValueError(f"Unknown profile type: {net[:40]}")
            if (raw or "").strip():
                out["profiles"][net] = profiles.normalize(net, raw)
    if "links" in data:
        out["links"] = []
        for link in data["links"] or []:
            if (link.get("url") or "").strip():
                out["links"].append({"label": R.text(link.get("label"), 40) or "Link", "url": profiles.clean_url(link["url"])})
    if "custom_fields" in data:
        out["custom_fields"] = [{"key": R.text(c.get("key"), 64), "value": R.text(c.get("value"), 1000)}
                                for c in data["custom_fields"] or [] if (c.get("key") or "").strip()]
    for k in ("emails", "phones", "addresses", "links", "custom_fields"):
        if len(out.get(k, ())) > _cap(k):
            raise ValueError(f"At most {_cap(k)} {k.replace('_', ' ')} per contact")
    if "birthday" in data:
        out["birthday_year"], out["birthday_month"], out["birthday_day"] = _birthday(data["birthday"])
    if "anniversary_on" in data:
        out["anniversary_on"] = data["anniversary_on"]
    for k in ("favorite", "keep_in_touch_days"):
        if k in data:
            out[k] = data[k]
    if "tags" in data:
        out["tags"] = _names(data["tags"])
    if "groups" in data:
        out["groups"] = _names(data["groups"])
    if "username" in data:
        name = (data["username"] or "").strip()
        out["account"] = None
        if name:
            out["account"] = User.objects.filter(username=name).first()
            if out["account"] is None:
                raise ValueError("No account with that username")
    return out


def _names(values):
    seen, out = set(), []
    for v in values or []:
        v = R.text(v, 64)
        if v and v.lower() not in seen:
            seen.add(v.lower())
            out.append(v)
    return out[:50]


def apply(contact, cleaned, *, source=None):
    tags, groups = cleaned.pop("tags", None), cleaned.pop("groups", None)
    for k, v in cleaned.items():
        setattr(contact, k, v)
    if source and source not in contact.sources:
        contact.sources = [*contact.sources, source]
    contact.save()
    if tags is not None:
        set_tags(contact, Tag.TAG, tags)
    if groups is not None:
        set_tags(contact, Tag.GROUP, groups)
    return contact


def _tag_objs(owner, kind, names, cache=None):
    cache = cache if cache is not None else {}
    want = {n.lower(): n for n in names}
    missing = [k for k in want if (kind, k) not in cache]
    if missing:
        for t in Tag.objects.filter(owner=owner, kind=kind):
            cache[(kind, t.name.lower())] = t
        for k in missing:
            if (kind, k) not in cache:
                cache[(kind, k)] = Tag.objects.create(owner=owner, kind=kind, name=want[k])
    return [cache[(kind, k)] for k in want]


def set_tags(contact, kind, names):
    keep = contact.tags.exclude(kind=kind)
    contact.tags.set([*keep, *_tag_objs(contact.owner, kind, names)])


def tag_names(contact):
    tags = list(contact.tags.all())
    return ([t.name for t in tags if t.kind == Tag.TAG], [t.name for t in tags if t.kind == Tag.GROUP])


def has_identity(contact):
    return any(getattr(contact, k) for k in ("first_name", "last_name", "display_name", "nickname", "company")) \
        or contact.emails or contact.phones


# ------------------------------------------------------------------ matching / merging records

def _cap(field):
    return R.CUSTOM_MAX if field == "custom_fields" else R.LIST_MAX


def _union(a, b, key, cap=R.LIST_MAX):
    out = [dict(x) for x in a]
    if key is None:
        seen = {tuple(sorted(x.items())) for x in a}
        out += [dict(x) for x in b if tuple(sorted(x.items())) not in seen]
    else:
        if key == "phone":  # same number written differently counts as the same
            seen = {R.phone_key(x["value"]) or x["value"] for x in a}
            out += [dict(x) for x in b if (R.phone_key(x["value"]) or x["value"]) not in seen]
        else:
            seen = {str(x.get(key, "")).lower() for x in a}
            out += [dict(x) for x in b if str(x.get(key, "")).lower() not in seen]
    return out[:max(cap, len(a))]  # never drops what `a` already has


def merge_record(into, rec):
    """Fold one import record into another (same file)."""
    for k, v in rec.items():
        if k in LISTS:
            into[k] = _union(into.get(k, []), v, LISTS[k], _cap(k))
        elif k == "profiles":
            into[k] = {**v, **into.get(k, {})}
        elif k in ("tags", "groups"):
            into.setdefault(k, [])
            R.add_tags(into, v, k)  # capped at 50 like a single record
        elif k == "related":
            into[k] = into.get(k, []) + v
        elif not into.get(k):
            into[k] = v


def fill_from_record(contact, rec, tagset=frozenset()):
    """Fill blanks and union multi-values from an import record. Returns (changed, tags_to_add, groups_to_add)."""
    changed = False
    for k in SCALARS + LONG_TEXT:
        v = rec.get(k)
        if not v:
            continue
        cur = getattr(contact, k)
        if not cur:
            setattr(contact, k, v[:R.TEXT_MAX] if k in SCALARS else v)
            changed = True
        elif k in LONG_TEXT and v not in cur:
            setattr(contact, k, f"{cur}\n\n{v}"[:R.NOTES_MAX])
            changed = True
    for k, key in LISTS.items():
        merged = _union(getattr(contact, k), rec.get(k, []), key, _cap(k))
        if len(merged) != len(getattr(contact, k)):
            setattr(contact, k, merged)
            changed = True
    profs = {**rec.get("profiles", {}), **contact.profiles}
    if profs != contact.profiles:
        contact.profiles = profs
        changed = True
    b = rec.get("birthday")
    if b and not contact.birthday_month:
        contact.birthday_year, contact.birthday_month, contact.birthday_day = _birthday(b)
        changed = True
    if rec.get("anniversary") and not contact.anniversary_on:
        contact.anniversary_on = datetime.date.fromisoformat(rec["anniversary"])
        changed = True
    if rec.get("favorite") and not contact.favorite:
        contact.favorite = changed = True
    if rec.get("keep_in_touch_days") and not contact.keep_in_touch_days:
        contact.keep_in_touch_days = rec["keep_in_touch_days"]
        changed = True
    if rec.get("photo") and not contact.avatar:
        photo = sanitize_photo(rec["photo"])
        if photo:
            contact.avatar = photo
            changed = True
    tags = [t for t in rec.get("tags", []) if (Tag.TAG, t.lower()) not in tagset]
    groups = [g for g in rec.get("groups", []) if (Tag.GROUP, g.lower()) not in tagset]
    return changed or bool(tags or groups), tags, groups


def _record_name(rec):
    full = " ".join(x for x in (rec.get("first_name"), rec.get("last_name")) if x)
    return rec.get("display_name") or full or rec.get("nickname") or rec.get("company") or \
        (rec["emails"][0]["value"] if rec.get("emails") else "") or "Unnamed"


def _record_detail(rec):
    bits = [rec.get("title"), rec.get("company")]
    detail = " · ".join(x for x in bits if x)
    return detail or (rec["emails"][0]["value"] if rec.get("emails") else "") or \
        (rec["phones"][0]["value"] if rec.get("phones") else "")


# ------------------------------------------------------------------ import

def _holders(keysets):
    """key -> indexes of the key sets holding it, in order."""
    out = {}
    for i, ks in enumerate(keysets):
        for k in ks:
            out.setdefault(k, []).append(i)
    return out


def _fills(contact, rec, tagset):
    """Whether merging `rec` into `person` would change anything (on copies: nothing is written)."""
    p = copy.copy(contact)
    for k in list(LISTS) + ["profiles"]:
        setattr(p, k, copy.deepcopy(getattr(p, k)))
    return fill_from_record(p, {k: v for k, v in rec.items() if k != "photo"}, tagset)[0]


def plan_import(owner, parsed, mode="merge", accept=frozenset()):
    """Group the file's records into entries and decide new / update / duplicate / possible for each, without
    writing (matching rules in contacts.matching). An entry's row id is the file index of its first record: the
    grouping depends on the address book too, so an index into the entries could name another row by the time
    the import is committed. A possible duplicate imports as a new contact unless its row id is in `accept`, which
    merges it like a sure match."""
    people = list(Contact.objects.filter(owner=owner).defer("avatar", "search").order_by("id"))
    pkeys = [M.keys(p.emails, p.phones, p.profiles) for p in people]
    pnames = [M.name_of(p) for p in people]
    tagsets = {}
    for pid, kind, name in Contact.tags.through.objects.filter(contact__owner=owner).values_list(
            "contact_id", "tag__kind", "tag__name"):
        tagsets.setdefault(pid, set()).add((kind, name.lower()))
    rnames = [M.name_of(r) for r in parsed.records]
    raw = [M.keys(r["emails"], r["phones"], r["profiles"]) for r in parsed.records]
    shared = M.shared(zip(raw, rnames)) | M.shared(zip(pkeys, pnames))
    pkeys = [M.links(ks, nm, shared) for ks, nm in zip(pkeys, pnames)]
    # Within the file only sure matches count, so a phone joins rows only with the same name.
    same_name = shared | {k for ks in raw for k in ks if k.startswith("p:")}

    entries, names, holders, in_file = [], [], {}, []
    for row, (rec, ks, nm) in enumerate(zip(parsed.records, raw, rnames)):
        fkeys = M.links(ks, nm, same_name)
        m = M.best(fkeys, nm, holders, names)
        if m and m[1]:
            j = m[0]
            merge_record(entries[j]["rec"], rec)
            entries[j]["keys"] |= M.links(ks, nm, shared)
            names[j] = M.name_of(entries[j]["rec"])
            in_file.append(rec)
        else:
            j = len(entries)
            entries.append({"row": row, "rec": rec, "keys": M.links(ks, nm, shared)})
            names.append(nm)
        for k in fkeys:
            holders.setdefault(k, {})[j] = None  # a dict: ordered, no repeats

    pholders = _holders(pkeys)
    counts = {"new": 0, "updated": 0, "duplicates": len(in_file), "possible": 0}
    for i, e in enumerate(entries):
        m = M.best(e["keys"], names[i], pholders, pnames)
        e["person"], e["reason"] = (people[m[0]], m[2]) if m else (None, "")
        if m is None:
            e["status"] = "new"
        else:
            merged = ("update" if mode != "skip" and _fills(e["person"], e["rec"], tagsets.get(e["person"].id, set()))
                      else "duplicate")
            sure = m[1] or e["row"] in accept
            e["status"], e["if_accepted"] = (merged, None) if sure else ("possible", merged)
        counts[{"new": "new", "update": "updated", "duplicate": "duplicates", "possible": "possible"}[e["status"]]] += 1
    # Every possible duplicate is listed, so each can be ticked.
    sample = [{"id": e["row"], "name": _record_name(e["rec"]), "detail": _record_detail(e["rec"]), "status": e["status"],
               "match": e["person"].name if e["person"] else "", "reason": e["reason"], "if_accepted": e.get("if_accepted")}
              for i, e in enumerate(entries) if i < 200 or e["status"] == "possible"]
    sample += [{"id": None, "name": _record_name(r), "detail": _record_detail(r), "status": "duplicate",
                "match": "earlier in this file", "reason": ""} for r in in_file[:max(0, 200 - len(sample))]]
    return {"entries": entries, "tagsets": tagsets, "total": len(parsed.records), "sample": sample, **counts}


def _new_contact(owner, rec, source):
    p = Contact(owner=owner, sources=[source])
    for k in SCALARS + LONG_TEXT:
        if rec.get(k):
            setattr(p, k, rec[k])
    for k in list(LISTS) + ["profiles"]:
        setattr(p, k, rec.get(k) or ({} if k == "profiles" else []))
    if rec.get("birthday"):
        p.birthday_year, p.birthday_month, p.birthday_day = _birthday(rec["birthday"])
    if rec.get("anniversary"):
        p.anniversary_on = datetime.date.fromisoformat(rec["anniversary"])
    p.favorite = bool(rec.get("favorite"))
    p.keep_in_touch_days = rec.get("keep_in_touch_days")
    if rec.get("photo"):
        p.avatar = sanitize_photo(rec["photo"])
    p.refresh_derived()
    return p


@transaction.atomic
def commit_import(owner, parsed, mode="merge", accept=frozenset()):
    plan = plan_import(owner, parsed, mode, accept)
    source = parsed.format
    cache, through = {}, Contact.tags.through
    links, uid_map, created, updated = [], {}, [], 0
    for e in plan["entries"]:
        rec = e["rec"]
        if e["status"] in ("new", "possible"):
            p = _new_contact(owner, rec, source)
            created.append(p)
            tags, groups = rec.get("tags", []), rec.get("groups", [])
        elif e["status"] == "update":
            p = e["person"]
            _, tags, groups = fill_from_record(p, rec, plan["tagsets"].get(p.id, set()))
            if source not in p.sources:
                p.sources = [*p.sources, source]
            p.save()
            updated += 1
        else:
            p = e["person"]
            tags = groups = []
        if rec.get("uid"):
            uid_map[rec["uid"].lower()] = p.id
        for t in _tag_objs(owner, Tag.TAG, tags, cache) + _tag_objs(owner, Tag.GROUP, groups, cache):
            links.append(through(contact_id=p.id, tag_id=t.id))
        for kind, ref in rec.get("related", []):
            e.setdefault("rel", []).append((kind, ref))
        e["person_id"] = p.id
    Contact.objects.bulk_create(created, batch_size=500)
    through.objects.bulk_create(links, batch_size=1000, ignore_conflicts=True)
    _link_related(owner, plan["entries"], uid_map)
    return {"format": source, "total": plan["total"], "created": len(created), "updated": updated,
            "duplicates": plan["duplicates"]}


def _link_related(owner, entries, uid_map):
    """vCard RELATED;TYPE=kind:urn:uuid:<id> -> relationships, resolved within the file or the owner's contacts."""
    for e in entries:
        for kind, ref in e.get("rel", []):
            if kind not in Relationship.INVERSE:
                continue
            ref = ref.lower()
            other = uid_map.get(ref)
            if other is None:
                m = re.fullmatch(r"urn:uuid:([0-9a-f-]{36})", ref)
                if m and Contact.objects.filter(owner=owner, id=m.group(1)).exists():
                    other = uuid.UUID(m.group(1))
            if other and other != e["person_id"]:
                relate(Contact(id=e["person_id"]), Contact(id=other), kind)


# ------------------------------------------------------------------ relationships

def relate(contact, other, kind):
    inverse = Relationship.INVERSE[kind]
    try:
        with transaction.atomic():
            fwd, _ = Relationship.objects.get_or_create(contact_id=contact.id, other_id=other.id, kind=kind)
            Relationship.objects.get_or_create(contact_id=other.id, other_id=contact.id, kind=inverse)
    except IntegrityError:
        fwd = Relationship.objects.get(contact_id=contact.id, other_id=other.id, kind=kind)
    return fwd


def unrelate(rel):
    Relationship.objects.filter(
        Q(id=rel.id) | Q(contact_id=rel.other_id, other_id=rel.contact_id, kind=Relationship.INVERSE.get(rel.kind, rel.kind))
    ).delete()


# ------------------------------------------------------------------ duplicates & merge

def duplicates(owner, limit=100):
    groups = {}
    people = {}
    for p in Contact.objects.filter(owner=owner).only(*NAME_FIELDS, "phones", "profiles"):
        people[p.id] = p
        keys = M.keys(p.emails, p.phones, p.profiles)
        if p.first_name and p.last_name:
            keys.add(f"n:{p.first_name.lower()} {p.last_name.lower()}")
        for k in keys:
            groups.setdefault(k, []).append(p.id)
    dismissed = set(DismissedDuplicate.objects.filter(a__owner=owner).values_list("a_id", "b_id"))
    pairs = {}
    for k, ids in groups.items():
        if len(ids) < 2 or len(ids) > 10:
            continue
        for i, a in enumerate(ids):
            for b in ids[i + 1:]:
                pair = tuple(sorted((a, b), key=str))
                if pair in dismissed:
                    continue
                reason = M.REASONS[k.split(":", 1)[0]]
                pairs.setdefault(pair, [])
                if reason not in pairs[pair]:
                    pairs[pair].append(reason)
    ranked = sorted(pairs.items(), key=lambda x: (-len(x[1]), people[x[0][0]].name.lower()))[:limit]
    return [(a, b, reasons) for (a, b), reasons in ranked]


def dismiss(a, b):
    """a and b: two of one owner's contacts."""
    a, b = sorted((a, b), key=lambda p: str(p.id))
    DismissedDuplicate.objects.get_or_create(a=a, b=b)


@transaction.atomic
def merge(keep, other, choices):
    """Merge `other` into `keep`. choices maps a field (see MERGE_FIELDS, or 'profile:<network>') to 'keep'|'other';
    unlisted scalars keep `keep`'s value unless it's empty. Multi-values, tags and history are combined."""
    for f in MERGE_FIELDS:
        pick_other = choices.get(f) == "other"
        if f == "notes":
            # Both contacts' notes are kept; the picked side's come first.
            first, second = (other.notes, keep.notes) if pick_other else (keep.notes, other.notes)
            first, second = first.strip(), second.strip()
            keep.notes = (f"{first}\n\n{second}" if first and second and second not in first else first or second)[:R.NOTES_MAX]
            continue
        if f == "birthday":
            if pick_other or not keep.birthday_month:
                if other.birthday_month or pick_other:
                    keep.birthday_year, keep.birthday_month, keep.birthday_day = \
                        other.birthday_year, other.birthday_month, other.birthday_day
            continue
        mine, theirs = getattr(keep, f), getattr(other, f)
        if (pick_other or not mine) and (theirs or pick_other):
            setattr(keep, f, theirs)
    for k, key in LISTS.items():
        setattr(keep, k, _union(getattr(keep, k), getattr(other, k), key, _cap(k)))
    profs = {**other.profiles, **keep.profiles}
    for net, h in other.profiles.items():
        if choices.get(f"profile:{net}") == "other":
            profs[net] = h
    keep.profiles = profs
    keep.favorite = keep.favorite or other.favorite
    keep.sources = keep.sources + [s for s in other.sources if s not in keep.sources]
    keep.save()
    keep.tags.add(*other.tags.all())
    Interaction.objects.filter(contact=other).update(contact=keep)
    for r in Relationship.objects.filter(contact=other).exclude(other=keep):
        relate(keep, r.other, r.kind)
    other_id = other.id
    other.delete()
    contacts_merged.send(sender=Contact, owner=keep.owner, ids=[other_id], into=keep.id)
    keep.refresh_last_contacted()
    return keep


@transaction.atomic
def delete(owner, qs):
    """Delete the owner's contacts in `qs`; apps that point at them hear contact_deleted."""
    ids = list(qs.filter(owner=owner).values_list("id", flat=True))
    if ids:
        Contact.objects.filter(id__in=ids).delete()
        contact_deleted.send(sender=Contact, owner=owner, ids=ids)


# ------------------------------------------------------------------ export

def _people_for_export(owner, ids=None):
    qs = Contact.objects.filter(owner=owner).prefetch_related("tags")
    if ids:
        qs = qs.filter(id__in=ids)
    return list(qs)


def export_vcf(owner, ids=None):
    people = _people_for_export(owner, ids)
    rels = {}
    for pid, oid, kind in Relationship.objects.filter(contact__in=people).values_list("contact_id", "other_id", "kind"):
        rels.setdefault(pid, []).append((kind, oid))
    out = []
    for p in people:
        tags, groups = tag_names(p)
        out.append(to_vcard(p, tags, groups, rels.get(p.id, [])))
    return "".join(out)


def _safe_cell(v):
    v = "" if v is None else str(v)
    if v[:1] in ("=", "@", "\t", "\r") or (v[:1] in ("+", "-") and not re.fullmatch(r"[+-][\d\s().-]*", v)):
        return "'" + v
    return v


def export_csv(owner, ids=None):
    """Google Contacts CSV layout (so Google, Outlook and this importer read it back), plus a Tags column."""
    people = _people_for_export(owner, ids)
    rows = []
    n = {"E-mail": 1, "Phone": 1, "Address": 0, "Website": 0, "Custom Field": 0}
    for p in people:
        tags, groups = tag_names(p)
        sites, custom = [], [(c["key"], c["value"]) for c in p.custom_fields]
        for link in p.profile_links():
            if link["url"]:
                sites.append((link["label"], link["url"]))
            else:
                custom.append((link["label"], link["handle"]))
        sites += [(x["label"], x["url"]) for x in p.links]
        if p.how_met:
            custom.append(("How we met", p.how_met))
        labels = ["* myContacts"] + (["* starred"] if p.favorite else []) + groups
        rows.append((p, tags, labels, sites, custom))
        n["E-mail"] = max(n["E-mail"], len(p.emails))
        n["Phone"] = max(n["Phone"], len(p.phones))
        n["Address"] = max(n["Address"], len(p.addresses))
        n["Website"] = max(n["Website"], len(sites))
        n["Custom Field"] = max(n["Custom Field"], len(custom))
    head = ["First Name", "Middle Name", "Last Name", "Name Prefix", "Name Suffix", "Nickname", "File As", "Birthday",
            "Notes", "Labels", "Tags", "Organization Name", "Organization Title", "Organization Department",
            "Event 1 - Label", "Event 1 - Value"]
    for kind in ("E-mail", "Phone", "Website", "Custom Field"):
        for i in range(1, n[kind] + 1):
            head += [f"{kind} {i} - Label", f"{kind} {i} - Value"]
    for i in range(1, n["Address"] + 1):
        head += [f"Address {i} - {x}" for x in ("Label", "Street", "City", "Region", "Postal Code", "Country")]
    buf = io.StringIO()
    w = csv.writer(buf)
    w.writerow(head)
    for p, tags, labels, sites, custom in rows:
        row = [p.first_name, p.middle_name, p.last_name, p.prefix, p.suffix, p.nickname,
               p.display_name, p.birthday, p.notes, " ::: ".join(labels), " ::: ".join(tags), p.company, p.title,
               p.department, "Anniversary" if p.anniversary_on else "", p.anniversary_on.isoformat() if p.anniversary_on else ""]
        for kind, items in (("E-mail", [(e["label"].title(), e["value"]) for e in p.emails]),
                            ("Phone", [(x["label"].title(), x["value"]) for x in p.phones]),
                            ("Website", sites), ("Custom Field", custom)):
            items = items + [("", "")] * (n[kind] - len(items))
            for lb, v in items:
                row += [lb, v]
        addrs = p.addresses + [{}] * (n["Address"] - len(p.addresses))
        for a in addrs:
            row += [a.get("label", "").title(), a.get("street", ""), a.get("city", ""), a.get("region", ""),
                    a.get("postcode", ""), a.get("country", "")]
        w.writerow([_safe_cell(c) for c in row])
    return buf.getvalue()


# ------------------------------------------------------------------ photos

def sanitize_photo(data):
    """Re-encode an uploaded/imported image as a 256px square JPEG (drops metadata and anything odd)."""
    if not data or len(data) > 2_000_000:
        return None
    try:
        from PIL import Image, ImageOps

        with Image.open(io.BytesIO(data), formats=["JPEG", "PNG", "GIF", "WEBP"]) as im:
            if im.width * im.height > 40_000_000:
                return None
            im.draft("RGB", (512, 512))
            im = ImageOps.exif_transpose(im).convert("RGB")
            im = ImageOps.fit(im, (256, 256))
            out = io.BytesIO()
            im.save(out, "JPEG", quality=85, optimize=True)
            return out.getvalue()
    except Exception:  # any decoder error: just no photo
        return None


# ------------------------------------------------------------------ for other apps

class ContactsService:
    """What Contacts offers other apps (services.get("contacts"): None while Contacts is off)."""

    def named(self, owner_id, ids):
        """{id: contact} of the owner's contacts among `ids`, with only their name fields loaded (NAME_FIELDS, which
        include emails): for other apps that show a linked contact's name by its ref."""
        return {c.id: c for c in Contact.objects.filter(owner_id=owner_id, id__in=ids).only(*NAME_FIELDS)}

    def met(self, owner_id, contact_id, day):
        """The owner met the contact on `day` (a date): its last-contacted date moves forward to it."""
        contact = Contact.objects.filter(owner_id=owner_id, id=contact_id).first()
        if contact is not None and (contact.last_contacted is None or contact.last_contacted < day):
            contact.last_contacted = day
            contact.save(update_fields=["last_contacted"])
