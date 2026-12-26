"""People: who is in an account's photos, worked out from the faces found in them (photos/AI/faces.py).

Faces are looked for whenever the server's AI install has the face models (PHOTOS_FACE_MODELS), in the photos and
videos of every library with face scanning on (Library.faces, on by default; switched by the library's owners and
editors). Switching a library off deletes its faces (forget). Who is who is private to each account: its Person
and FaceAssignment rows are never shown to anyone else, not through shared libraries, shared albums or public
links. A Face row is shared (one per face per photo).

Grouping, per account, over the faces in photos it can see (its libraries; hidden photos left out):
1. a face nobody has placed yet goes to the person whose centroid is the most similar, at cosine >=
   faces.json "assign_similarity" ("auto");
2. the faces still left are grouped (photos/AI/faces.clusters: mutual k-nearest neighbours at cosine >=
   "cluster.similarity", connected components); each group of "cluster.min_faces" or more becomes a new person.
Someone is in a photo (or video) once: two faces in one never go to the same person. The surer face gets the
place, and the other goes to the next person it's like enough, or stays unplaced. Where an account already has
two faces of one photo with one person (grouped before this rule), untangle() keeps the confirmed or likelier one.
A face the account confirmed stays where it was put; one it rejected is never placed by grouping again; one
it hid is nobody and never placed at all, until it's shown again.

Grouping splits someone over two people more often than it mixes two (a phone in front of the face, profiles):
suggestions() offers pairs whose centroids are alike at cosine >= faces.json "same_person.similarity" ("Same
person?"); yes merges them (merge), no is remembered on both (Person.not_same, tell_apart).
"""

import numpy as np
from django.db import connection, transaction
from django.db.models import Count, Q
from PIL import Image

from nilaya.users.models import User

from .AI import faces as ai
from .models import Face, FaceAssignment, FacePerson, LibraryMember, Photo, with_contacts

ASSIGN = ai.DATA["assign_similarity"]
COVER = ai.DATA["cover"]
CLUSTER = ai.DATA["cluster"]
SAME = ai.DATA["same_person"]
PLACED = (FaceAssignment.AUTO, FaceAssignment.CONFIRMED)


def visible_faces(user):
    """The faces in photos this account sees through its libraries (hidden photos and Trash left out)."""
    subs = LibraryMember.objects.filter(user=user).values("library_id")
    return Face.objects.filter(photo__library_id__in=subs, photo__hidden=False, photo__trashed_at=None)


def _rows(qs):
    """(ids, unit vectors) of a Face queryset."""
    rows = list(qs.values_list("id", "embedding"))
    return [i for i, _ in rows], ai.vectors([e for _, e in rows])


def _taken(user, photo_ids):
    """{(person id, photo id)}: who this account already has in these photos."""
    return set(FaceAssignment.objects.filter(user=user, source__in=PLACED, face__photo_id__in=photo_ids)
               .values_list("person_id", "face__photo_id"))


# ---------------------------------------------------------------- grouping

def update(user, face_ids=None):
    """Place this account's new faces (or only these): with the nearest person, else into new people; never two
    faces of one photo with one person. Returns the people changed."""
    freed = untangle(user)
    qs = visible_faces(user).exclude(assignments__user=user)
    if face_ids is not None:
        qs = qs.filter(id__in=[*face_ids, *freed])
    ids, vecs = _rows(qs)
    touched = set()
    if not ids:
        return touched
    photo_of = dict(qs.values_list("id", "photo_id"))
    taken = _taken(user, set(photo_of.values()))
    people = list(FacePerson.objects.filter(owner=user).values_list("id", "centroid"))
    new = []
    if people:
        sims = vecs @ np.stack([ai.from_direction(c) for _, c in people]).T
        placed = np.zeros(len(ids), bool)
        for i in np.argsort(-sims.max(1), kind="stable"):  # the surest first: they get a photo's place
            for j in np.argsort(-sims[i], kind="stable"):
                if sims[i, j] < ASSIGN:
                    break
                slot = (people[j][0], photo_of[ids[i]])
                if slot not in taken:
                    taken.add(slot)
                    new.append(FaceAssignment(user=user, face_id=ids[i], person_id=slot[0],
                                              source=FaceAssignment.AUTO))
                    touched.add(slot[0])
                    placed[i] = True
                    break
        ids, vecs = [i for i, p in zip(ids, placed) if not p], vecs[~placed]
    with transaction.atomic():
        for group in ai.clusters(vecs, CLUSTER["similarity"], CLUSTER["neighbours"]):
            if len(group) < CLUSTER["min_faces"]:
                break  # biggest first: the rest are smaller
            group = _once_per_photo(group, vecs, [photo_of[ids[i]] for i in group])
            if len(group) < CLUSTER["min_faces"]:
                continue
            person = FacePerson.objects.create(owner=user, centroid=ai.direction(vecs[group].mean(0)))
            new += [FaceAssignment(user=user, face_id=ids[i], person=person, source=FaceAssignment.AUTO) for i in group]
            touched.add(person.id)
        # the account may have placed one of these faces meanwhile (people/faces): its choice stands
        FaceAssignment.objects.bulk_create(new, ignore_conflicts=True)
        refresh(touched)
    return touched


def _once_per_photo(group, vecs, photos):
    """A group's faces less any second face of one photo: of those, the one most like the group stays."""
    mean = vecs[group].mean(0)
    best = {}
    for i, photo in zip(group, photos):
        if photo not in best or vecs[i] @ mean > vecs[best[photo]] @ mean:
            best[photo] = i
    kept = set(best.values())
    return [i for i in group if i in kept]


def untangle(user):
    """Where this account has two faces of one photo with one person: the one it confirmed, else the one most like
    the person, stays; the others' automatic places go, to be placed again (update), elsewhere or nowhere.
    -> the faces freed."""
    twice = (FaceAssignment.objects.filter(user=user, source__in=PLACED)
             .values_list("person_id", "face__photo_id").annotate(n=Count("id")).filter(n__gt=1))
    touched, freed = set(), []
    for person_id, photo_id, _ in twice:
        rows = list(FaceAssignment.objects.filter(user=user, person_id=person_id, face__photo_id=photo_id,
                                                  source__in=PLACED)
                    .values_list("id", "source", "face__embedding", "person__centroid"))
        centre = ai.from_direction(rows[0][3])
        likeness = ai.vectors([r[2] for r in rows]) @ centre
        keep = max(range(len(rows)), key=lambda k: (rows[k][1] == FaceAssignment.CONFIRMED, likeness[k]))
        gone = FaceAssignment.objects.filter(id__in=[r[0] for k, r in enumerate(rows)
                                                     if k != keep and r[1] == FaceAssignment.AUTO])
        if ids := list(gone.values_list("face_id", flat=True)):  # two the account confirmed: its choice stands
            freed += ids
            gone.delete()
            touched.add(person_id)
    if touched:
        refresh(touched)
    return freed


def update_for_libraries(library_ids, recentre=False):
    """After new faces were found in these libraries: update every account that sees one of them.
    recentre: faces were looked at again and have new numbers, so its people's centroids are worked out anew first."""
    for user in User.objects.filter(is_active=True, photos_librarymember__library_id__in=library_ids).distinct():
        if recentre:
            refresh(FacePerson.objects.filter(owner=user).values_list("id", flat=True))
        update(user)


# ---------------------------------------------------------------- covers

def best_cover(faces):
    """The id of the face that shows best as a cover (cover_picture): a photo's before a video frame's, then the
    most pixels in the picture it's cut from, up to what the cover shows (bigger looks no better), then the
    sharpest."""
    enough = COVER["side"] / COVER["room"]

    def rank(row):
        face_id, frame, w, h, quality, width, height, tw, th = row
        aspect = (tw or 1) / (th or 1)
        short = min(width or 0, height or 0, ai.DATA["decode"]) or ai.DATA["decode"]  # decoded, never enlarged
        up_w, up_h = (short * aspect, short) if aspect >= 1 else (short, short / aspect)
        px = max(w * up_w, h * up_h) / 10000
        return frame is None, min(px, enough), quality, -face_id

    rows = faces.values_list("id", "frame", "w", "h", "quality", "photo__width", "photo__height",
                             "photo__thumbnail_width", "photo__thumbnail_height")
    return max(rows, key=rank, default=(None,))[0]


def cover_now(person):
    """The face to show as a person's cover when theirs can't be (its photo is in Trash, or was deleted): the best of
    the others. Not stored, so a restored photo's face is the cover again."""
    faces = Face.objects.filter(assignments__person=person, assignments__source__in=PLACED, photo__hidden=False,
                                photo__trashed_at=None)
    return Face.objects.select_related("photo").filter(id=best_cover(faces)).first()


def cover_square(box, aspect):
    """The square around a face (box: x, y, w, h in 1/10000ths of a picture `aspect` wide per 1 high) that its
    cover shows, kept inside the picture: (left, top, side) in picture heights."""
    x, y, w, h = (v / 10000 for v in box)
    fx, fw = x * aspect, w * aspect
    side = min(max(fw, h) * COVER["room"], aspect, 1)
    left = min(max(fx + fw / 2 - side / 2, 0), aspect - side)
    top = min(max(y + h / 2 - side / 2, 0), 1 - side)
    return left, top, side


def cover_box(box, aspect):
    """Where the face is in its cover picture: x, y, w, h in 1/10000ths of it."""
    left, top, side = cover_square(box, aspect)
    x, y, w, h = (v / 10000 for v in box)
    return [round(v / side * 10000) for v in (x * aspect - left, y - top, w * aspect, h)]


def cover_picture(face):
    """A face as a cover: the square around it, cut from the photo itself (decoded as for finding faces) or the
    video frame it was found in, at most "cover" "side" px. Made when asked, never stored. None when unreadable."""
    from .AI import pipeline
    path = face.photo.get_filepath()
    try:
        image = (pipeline.decode(path, ai.DATA["decode"]) if face.frame is None
                 else pipeline.video_frame(path, face.frame, ai.VIDEO_PICTURE))
    except OSError:
        return None
    if image is None:
        return None
    left, top, side = (round(v * image.height) for v in cover_square((face.x, face.y, face.w, face.h),
                                                                      image.width / image.height))
    left, top = min(left, image.width - side), min(top, image.height - side)  # rounding: still a square inside
    image = image.crop((left, top, left + side, top + side))
    image.thumbnail((COVER["side"], COVER["side"]), Image.LANCZOS)
    return image


def refresh(person_ids):
    """Centroids and covers of these people from their faces now (a cover the account chose stays while it's
    theirs); an empty person with no name or contact goes."""
    for person in FacePerson.objects.filter(id__in=person_ids):
        placed = Face.objects.filter(assignments__person=person, assignments__source__in=PLACED)
        ids, vecs = _rows(placed)
        if not ids:
            if person.name or person.contact_ref:
                person.cover, person.cover_chosen = None, False
                person.save(update_fields=["cover", "cover_chosen"])
            else:
                person.delete()
            continue
        person.centroid = ai.direction(vecs.mean(0))
        if not (person.cover_chosen and person.cover_id in ids):
            person.cover_id, person.cover_chosen = best_cover(placed.filter(photo__trashed_at=None)), False
        person.save(update_fields=["centroid", "cover", "cover_chosen"])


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
            person = FacePerson.objects.create(owner=user, name=name, centroid=b"")  # refresh() below sets it
        mine = FaceAssignment.objects.filter(user=user, face_id__in=faces)
        before = set(mine.exclude(person=None).values_list("person_id", flat=True))
        mine.delete()
        FaceAssignment.objects.bulk_create(
            [FaceAssignment(user=user, face_id=f, person=person, source=source) for f in faces])
        freed = []
        if source == FaceAssignment.CONFIRMED:
            # Someone is in a photo once: a face grouped with them in the same photos isn't them after all.
            others = FaceAssignment.objects.filter(user=user, person=person, source=FaceAssignment.AUTO,
                                                   face__photo__faces__id__in=faces).exclude(face_id__in=faces)
            freed = list(others.values_list("face_id", flat=True))
            others.delete()
        refresh(before | ({person.id} if person else set()))
        if freed:
            update(user, freed)  # placed again: with the next person they're like, or nobody
    return person, len(faces)


def show(user, face_ids):
    """Hidden faces back: placed again at once, like new ones. -> how many."""
    with transaction.atomic():
        count, _ = FaceAssignment.objects.filter(user=user, face_id__in=face_ids,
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
        FaceAssignment.objects.filter(user=user, person_id__in=gone).update(person=target)
        with_contacts([target, *sources])
        for s in sources:
            if not target.contact_ref and s.label and target.label in ("", s.label):
                target.name, target.contact_ref = target.name or s.name, s.contact_ref
        target.hidden = target.hidden and all(s.hidden for s in sources)
        apart = set(target.not_same).union(*(s.not_same for s in sources)) - gone - {target.id}
        target.not_same = sorted(apart)
        FacePerson.objects.filter(id__in=gone).delete()
        target.save(update_fields=["name", "contact_ref", "hidden", "not_same"])
        for p in FacePerson.objects.filter(owner=user, id__in=apart):
            p.not_same = sorted(set(p.not_same) - gone | {target.id})
            p.save(update_fields=["not_same"])
        refresh({target.id})
        update(user, [])  # two of the merged people in one photo were one person there twice: untangled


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


def switch(library, on):
    """A library's face scanning on (its photos are looked at: a Celery task) or off: its faces are deleted, and
    with them every account's names for them; its photos lose their done marker, so switching on again looks
    afresh. People left with no face keep their name and contact, or go when they had neither."""
    library.faces = on
    library.save(update_fields=["faces"])
    if on:
        from .tasks import find_faces
        transaction.on_commit(lambda: find_faces.delay([library.id]))
        return
    touched = _delete(Face.objects.filter(photo__library=library))
    with connection.cursor() as c:  # one statement however big the library: drop the "faces" key
        c.execute(f"UPDATE {Photo._meta.db_table} SET ai_index_info = "
                  + ("ai_index_info - 'faces'" if connection.vendor == "postgresql"
                     else "json_remove(ai_index_info, '$.faces')") + " WHERE library_id = %s", [library.id])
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
    qs = FacePerson.objects.filter(owner=user).select_related("cover__photo")
    placed = Q(assignments__source__in=PLACED, assignments__face__photo__hidden=False,
               assignments__face__photo__trashed_at=None)
    return qs.annotate(faces=Count("assignments", filter=placed),
                       photos=Count("assignments__face__photo", filter=placed, distinct=True)).order_by("-photos", "id")
