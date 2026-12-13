"""People: who is in an account's photos, worked out from the faces found in them (photos/AI/faces.py).

Faces are looked for whenever the server's AI install has the face models (PHOTOS_FACE_MODELS), in the photos and
videos of every library with face scanning on (Album.faces, on by default; switched by the library's owners and
editors). Switching a library off deletes its faces (forget). Who is who is private to each account: its Person
and FaceAssignment rows are never shown to anyone else, not through shared libraries, shared albums or public
links. A Face row is shared (one per face per photo).

Grouping, per account, over the faces in photos it can see (its libraries; hidden photos left out):
1. a face nobody has placed yet goes to the person whose centroid is the most similar, at cosine >=
   faces.json "assign_similarity" ("auto");
2. the faces still left are grouped (photos/AI/faces.clusters: mutual k-nearest neighbours at cosine >=
   "cluster.similarity", connected components); each group of "cluster.min_faces" or more becomes a new person.
A face the account confirmed stays where it was put; one it rejected is never placed with that person again; one
it hid is nobody and never placed at all, until it's shown again.

Grouping splits someone over two people more often than it mixes two (a phone in front of the face, profiles):
suggestions() offers pairs whose centroids are alike at cosine >= faces.json "same_person.similarity" ("Same
person?"); yes merges them (merge), no is remembered on both (Person.not_same, tell_apart).
"""

import numpy as np
from django.db import connection, transaction
from django.db.models import Count, Q

from users.models import ComptechUser

from .AI import faces as ai
from .models import Album, Album_Subscriber, Face, FaceAssignment, Person, Photo

ASSIGN = ai.DATA["assign_similarity"]
CLUSTER = ai.DATA["cluster"]
SAME = ai.DATA["same_person"]
PLACED = (FaceAssignment.AUTO, FaceAssignment.CONFIRMED)


def scanned_albums():
    """Libraries with face scanning on: the only photos faces are looked for in."""
    return set(Album.objects.filter(faces=True).values_list("id", flat=True))


def visible_faces(user):
    """The faces in photos this account sees through its libraries (hidden photos left out)."""
    subs = Album_Subscriber.objects.filter(user=user).values("album_id")
    return Face.objects.filter(photo__album_id__in=subs, photo__hidden=False)


def _rows(qs):
    """(ids, unit vectors) of a Face queryset."""
    rows = list(qs.values_list("id", "embedding"))
    return [i for i, _ in rows], ai.vectors([e for _, e in rows])


# ---------------------------------------------------------------- grouping

def update(user, face_ids=None):
    """Place this account's new faces (or only these): with the nearest person, else into new people. Returns
    the people changed."""
    qs = visible_faces(user).exclude(assignments__account=user)
    ids, vecs = _rows(qs if face_ids is None else qs.filter(id__in=face_ids))
    if not ids:
        return set()
    people = list(Person.objects.filter(owner=user).values_list("id", "centroid"))
    new = []
    touched = set()
    if people:
        centroids = np.stack([ai.from_direction(c) for _, c in people])
        sims = vecs @ centroids.T
        best = sims.argmax(1)
        near = sims[np.arange(len(ids)), best] >= ASSIGN
        for i in np.flatnonzero(near):
            person_id = people[best[i]][0]
            new.append(FaceAssignment(account=user, face_id=ids[i], person_id=person_id, source=FaceAssignment.AUTO))
            touched.add(person_id)
        keep = ~near
        ids, vecs = [i for i, k in zip(ids, keep) if k], vecs[keep]
    with transaction.atomic():
        for group in ai.clusters(vecs, CLUSTER["similarity"], CLUSTER["neighbours"]):
            if len(group) < CLUSTER["min_faces"]:
                break  # biggest first: the rest are smaller
            person = Person.objects.create(owner=user, centroid=ai.direction(vecs[group].mean(0)))
            new += [FaceAssignment(account=user, face_id=ids[i], person=person, source=FaceAssignment.AUTO) for i in group]
            touched.add(person.id)
        FaceAssignment.objects.bulk_create(new)
        refresh(touched)
    return touched


def update_for_albums(album_ids, recentre=False):
    """After new faces were found in these libraries: update every account that sees one of them.
    recentre: faces were looked at again and have new numbers, so its people's centroids are worked out anew first."""
    for user in ComptechUser.objects.filter(is_active=True, album_subscribed__album_id__in=album_ids).distinct():
        if recentre:
            refresh(Person.objects.filter(owner=user).values_list("id", flat=True))
        update(user)


def refresh(person_ids):
    """Centroids and covers of these people from their faces now; an empty person with no name or contact goes."""
    for person in Person.objects.filter(id__in=person_ids):
        placed = Face.objects.filter(assignments__person=person, assignments__source__in=PLACED)
        ids, vecs = _rows(placed)
        if not ids:
            if person.name or person.contact_id:
                person.cover = None
                person.save(update_fields=["cover"])
            else:
                person.delete()
            continue
        person.centroid = ai.direction(vecs.mean(0))
        if person.cover_id not in ids:
            # the biggest sharp face shows best in a tile cut from the thumbnail
            person.cover = placed.order_by("-w", "-quality").first()
        person.save(update_fields=["centroid", "cover"])


# ---------------------------------------------------------------- what the account does

def place(user, face_ids, person, source, name=""):
    """Confirm these faces as `person` (None: a new person called `name`), reject them from it, or hide them
    (source HIDDEN, no person). Only faces this account can see. -> (the person, how many faces), or (None, 0)
    when none of them were its to place."""
    faces = list(visible_faces(user).filter(id__in=face_ids).values_list("id", flat=True))
    if not faces:
        return None, 0
    with transaction.atomic():
        if person is None and source != FaceAssignment.HIDDEN:
            person = Person.objects.create(owner=user, name=name, centroid=ai.direction(_rows(
                Face.objects.filter(id__in=faces))[1].mean(0)))
        mine = FaceAssignment.objects.filter(account=user, face_id__in=faces)
        before = set(mine.exclude(person=None).values_list("person_id", flat=True))
        mine.delete()
        FaceAssignment.objects.bulk_create(
            [FaceAssignment(account=user, face_id=f, person=person, source=source) for f in faces])
        refresh(before | ({person.id} if person else set()))
    return person, len(faces)


def show(user, face_ids):
    """Hidden faces back: placed again at once, like new ones. -> how many."""
    with transaction.atomic():
        count, _ = FaceAssignment.objects.filter(account=user, face_id__in=face_ids,
                                                 source=FaceAssignment.HIDDEN).delete()
        update(user, face_ids)
    return count


def merge(user, target, sources):
    """`sources` become `target` (all this account's people): their faces move there, confirmed, suggested and
    rejected alike, and they go. The one kept keeps its name and contact; with no name it takes the first named
    one's, and a contact comes along while the names agree. Hidden only when all were. Anyone told apart from one
    of them is told apart from it. Undone by moving faces to someone else (place)."""
    gone = {s.id for s in sources}
    with transaction.atomic():
        FaceAssignment.objects.filter(account=user, person_id__in=gone).update(person=target)
        for s in sources:
            if not target.contact_id and s.label and target.label in ("", s.label):
                target.name, target.contact = target.name or s.name, s.contact
        target.hidden = target.hidden and all(s.hidden for s in sources)
        apart = set(target.not_same).union(*(s.not_same for s in sources)) - gone - {target.id}
        target.not_same = sorted(apart)
        Person.objects.filter(id__in=gone).delete()
        target.save(update_fields=["name", "contact", "hidden", "not_same"])
        for p in Person.objects.filter(owner=user, id__in=apart):
            p.not_same = sorted(set(p.not_same) - gone | {target.id})
            p.save(update_fields=["not_same"])
        refresh({target.id})


def tell_apart(a, b):
    """Two of an account's people aren't the same: never suggest merging them."""
    with transaction.atomic():
        for p, other in ((a, b), (b, a)):
            p.not_same = sorted(set(p.not_same) | {other.id})
            p.save(update_fields=["not_same"])


def suggestions(persons):
    """Pairs of one account's people (people()) who may be one person, most alike first: [(a, b, cosine)].
    Centroids alike at >= "same_person.similarity", over the "people" with most photos (n x n, numpy); people
    hidden or with no face, pairs told apart and two people named differently are left out."""
    shown = [p for p in persons if p.faces and not p.hidden][:SAME["people"]]
    if len(shown) < 2:
        return []
    c = ai.vectors([p.centroid for p in shown])
    sims = np.triu(c @ c.T, 1)
    rows, cols = np.nonzero(sims >= SAME["similarity"])
    out = []
    for k in np.argsort(-sims[rows, cols], kind="stable"):
        a, b = shown[rows[k]], shown[cols[k]]
        names = {a.label.casefold(), b.label.casefold()} - {""}
        if b.id in a.not_same or len(names) > 1:
            continue
        out.append((a, b, round(float(sims[rows[k], cols[k]]), 3)))
        if len(out) == SAME["pairs"]:
            break
    return out


def switch(album, on):
    """A library's face scanning on (its photos are looked at: a Celery task) or off: its faces are deleted, and
    with them every account's names for them; its photos lose their done marker, so switching on again looks
    afresh. People left with no face keep their name and contact, or go when they had neither."""
    album.faces = on
    album.save(update_fields=["faces"])
    if on:
        from .tasks import find_faces
        transaction.on_commit(lambda: find_faces.delay([album.id]))
        return
    touched = _delete(Face.objects.filter(photo__album=album))
    with connection.cursor() as c:  # one statement however big the library: drop the "faces" key
        c.execute(f"UPDATE {Photo._meta.db_table} SET ai_index_info = "
                  + ("ai_index_info - 'faces'" if connection.vendor == "postgresql"
                     else "json_remove(ai_index_info, '$.faces')") + " WHERE album_id = %s", [album.id])
    refresh(touched)


def leave(photo):
    """A photo moved into a screenshot library (photos.screenshots.moves): its faces go, as when its library's
    scanning is switched off. Faces reach their photo through a relation, past the photos-only manager, so a kept
    one would put the screenshot back in People. Moved back, it's looked at afresh."""
    touched = _delete(Face.objects.filter(photo=photo))
    info = {k: v for k, v in (photo.ai_index_info or {}).items() if k != "faces"}
    Photo.all_kinds.filter(pk=photo.pk).update(ai_index_info=info)
    refresh(touched)


def _delete(faces):
    """Delete these faces, and with them every account's names for them; the people that had them (to refresh)."""
    touched = set(FaceAssignment.objects.filter(face__in=faces).exclude(person=None).values_list("person_id", flat=True))
    faces.delete()
    return touched


def people(user):
    """This account's people with their face and photo counts, most photos first."""
    qs = Person.objects.filter(owner=user).select_related("contact", "cover__photo")
    placed = Q(assignments__source__in=PLACED, assignments__face__photo__hidden=False)
    return qs.annotate(faces=Count("assignments", filter=placed),
                       photos=Count("assignments__face__photo", filter=placed, distinct=True)).order_by("-photos", "id")
