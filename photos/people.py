"""People: who is in an account's photos, worked out from the faces found in them (photos/AI/faces.py).

Faces are biometric data, so everything here is opt-in per account (users.preferences "faces", off by default) and
private to that account: its Person and FaceAssignment rows are never shown to anyone else, not through shared
libraries, shared albums or public links. A Face row is shared (one per face per photo), but only kept while some
account with faces on can see its photo (purge).

Grouping, per account, over the faces in photos it can see (its libraries; hidden photos left out):
1. a face nobody has placed yet goes to the person whose centroid is the most similar, at cosine >=
   faces.json "assign_similarity" ("auto");
2. the faces still left are grouped (photos/AI/faces.clusters: mutual k-nearest neighbours at cosine >=
   "cluster.similarity", connected components); each group of "cluster.min_faces" or more becomes a new person.
A face the account confirmed stays where it was put; one it rejected is never placed again.
"""

import numpy as np
from django.db import transaction
from django.db.models import Count, Q

from users import preferences
from users.models import ComptechUser

from .AI import faces as ai
from .models import Album_Subscriber, Face, FaceAssignment, Person, Photo

ASSIGN = ai.DATA["assign_similarity"]
CLUSTER = ai.DATA["cluster"]
PLACED = (FaceAssignment.AUTO, FaceAssignment.CONFIRMED)


def enabled(user):
    return preferences.of(user).faces


def accounts():
    return ComptechUser.objects.filter(is_active=True, preferences__faces=True)


def scanned_albums():
    """Library albums some account with faces on can see: the only photos faces are looked for in."""
    return set(Album_Subscriber.objects.filter(user__in=accounts()).values_list("album_id", flat=True))


def visible_faces(user):
    """The faces in photos this account sees through its libraries (hidden photos left out)."""
    subs = Album_Subscriber.objects.filter(user=user).values("album_id")
    return Face.objects.filter(photo__album_id__in=subs, photo__hidden=False)


def _rows(qs):
    """(ids, unit vectors) of a Face queryset."""
    rows = list(qs.values_list("id", "embedding"))
    return [i for i, _ in rows], ai.vectors([e for _, e in rows])


# ---------------------------------------------------------------- grouping

def update(user):
    """Place this account's new faces: with the nearest person, else into new people. Returns the people changed."""
    if not enabled(user):
        return set()
    ids, vecs = _rows(visible_faces(user).exclude(assignments__account=user))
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
    """After new faces were found in these libraries: update every account with faces on that sees one of them.
    recentre: faces were looked at again and have new numbers, so its people's centroids are worked out anew first."""
    for user in accounts().filter(album_subscribed__album_id__in=album_ids).distinct():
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
    """Confirm these faces as `person` (None: a new person called `name`), or reject them from it. Only faces this
    account can see. -> (the person, how many faces), or (None, 0) when none of them were its to place."""
    faces = list(visible_faces(user).filter(id__in=face_ids).values_list("id", flat=True))
    if not faces:
        return None, 0
    with transaction.atomic():
        if person is None:
            person = Person.objects.create(owner=user, name=name, centroid=ai.direction(_rows(
                Face.objects.filter(id__in=faces))[1].mean(0)))
        mine = FaceAssignment.objects.filter(account=user, face_id__in=faces)
        before = set(mine.values_list("person_id", flat=True))
        mine.delete()
        FaceAssignment.objects.bulk_create(
            [FaceAssignment(account=user, face_id=f, person=person, source=source) for f in faces])
        refresh(before | {person.id})
    return person, len(faces)


def merge(user, source, target):
    """Everything of `source` moves to `target` (both this account's); `source` goes."""
    with transaction.atomic():
        FaceAssignment.objects.filter(account=user, person=source).update(person=target)
        if not (target.name or target.contact_id) and (source.name or source.contact_id):
            target.name, target.contact_id = source.name, source.contact_id
            target.save(update_fields=["name", "contact"])
        source.delete()
        refresh({target.id})


def switch(user, on):
    """Faces on: look for faces in the photos this account sees (a Celery task). Off: delete all of its face data."""
    prefs = dict(user.preferences or {})
    if on:
        prefs["faces"] = True
    else:
        prefs.pop("faces", None)
    user.preferences = prefs
    user.save(update_fields=["preferences"])
    if on:
        from .tasks import faces_for_account
        transaction.on_commit(lambda: faces_for_account.delay(user.id))
    else:
        Person.objects.filter(owner=user).delete()  # and with them, this account's assignments
        FaceAssignment.objects.filter(account=user).delete()
        purge()


def purge():
    """Faces in photos no account with faces on can see are deleted, and those photos lose their done marker (so
    they're looked at again if someone switches faces on)."""
    gone = ~Q(album_id__in=scanned_albums())
    with transaction.atomic():
        Face.objects.filter(photo__in=Photo.objects.filter(gone)).delete()
        for photo_id, info in Photo.objects.select_for_update().filter(gone, ai_index_info__has_key="faces") \
                .values_list("id", "ai_index_info"):
            info.pop("faces", None)
            Photo.objects.filter(id=photo_id).update(ai_index_info=info)


def people(user, include_hidden=True):
    """This account's people with their face and photo counts, most photos first."""
    qs = Person.objects.filter(owner=user).select_related("contact", "cover__photo")
    if not include_hidden:
        qs = qs.filter(hidden=False)
    placed = Q(assignments__source__in=PLACED, assignments__face__photo__hidden=False)
    return qs.annotate(faces=Count("assignments", filter=placed),
                       photos=Count("assignments__face__photo", filter=placed, distinct=True)).order_by("-photos", "id")
