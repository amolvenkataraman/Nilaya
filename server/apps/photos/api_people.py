"""/api/v3/photos/people: an account's own people (photos/people.py). Everything here reads and writes only the
signed-in account's FacePerson and FaceAssignment rows; faces come only from photos it sees through its libraries.
A face's picture is cut by the client from a picture plus the box (FaceOut): a photo's existing thumbnail, or for
a video the frame the face was found in (/photos/faces/{id}/picture, read from the video when asked for). A person's
cover is sharper: a square around the face cut from the photo itself (/photos/faces/{id}/cover), made when asked."""

import datetime
import io
import uuid
from typing import Literal, Optional

from django.http import HttpResponse
from django.shortcuts import get_object_or_404
from ninja import Field, Router, Schema
from ninja.errors import HttpError

from nilaya import registry
from nilaya.sdk import services

from . import people, signed
from .AI import faces as ai
from .api_common import PageOut, _page, library
from .models import Face, FaceAssignment, FacePerson, LibraryMember, with_contacts

router = Router()  # tags come from photos.api.router

HIDDEN = FaceAssignment.HIDDEN
MAX_FACES = 1000  # most faces in one list


class FaceOut(Schema):
    id: int
    photo_id: uuid.UUID
    thumb_url: str  # the picture to cut the face from: the photo's thumbnail, or a video face's frame
    aspect: float  # its width / height
    box: list[int]  # x, y, w, h in 1/10000ths of it


def picture_url(face):
    """A video face's picture (the frame it was found in, face_picture); None for a photo's."""
    return None if face.frame is None else f"/api/v3/photos/faces/{face.id}/picture?v={face.frame}"


def face_out(face, cover=False):
    """FaceOut of a face; as a person's cover (`cover`), its picture is the square around it (face_cover)."""
    p = face.photo
    box = [face.x, face.y, face.w, face.h]
    aspect = round((p.thumbnail_width or 200) / (p.thumbnail_height or 200), 4)
    if cover:
        return {"id": face.id, "photo_id": p.id, "aspect": 1, "box": people.cover_box(box, aspect),
                "thumb_url": f"/api/v3/photos/faces/{face.id}/cover?v={'.'.join(map(str, box))}"}
    return {"id": face.id, "photo_id": p.id, "thumb_url": picture_url(face) or signed.thumb_url(p), "box": box,
            "aspect": aspect}


class FacePersonOut(Schema):
    id: int
    name: str  # the linked contact's name, else its own; "" when unnamed
    contact_ref: Optional[uuid.UUID]  # the linked contact (none while the photos.contacts integration is off)
    hidden: bool
    faces: int
    photos: int
    cover: Optional[FaceOut]

    @staticmethod
    def resolve_name(o):
        return o.label

    @staticmethod
    def resolve_contact_ref(o):
        return o.linked

    @staticmethod
    def resolve_cover(o):
        cover = o.cover
        if (cover is None or cover.photo.trashed_at) and o.faces:
            cover = people.cover_now(o)
        return face_out(cover, cover=True) if cover and not cover.photo.trashed_at else None


class SamePersonOut(Schema):
    a: int
    b: int
    similarity: float  # how alike their faces are on average (cosine of the centroids)


class PhotoPeopleOut(Schema):
    unavailable: Optional[str] = None  # why faces can't run on this server
    people: list[FacePersonOut]
    hidden_faces: int  # faces you hid (people/hidden-faces)
    same: list[SamePersonOut]  # "Same person?": two of them who may be one, most alike first


def _mine(request, person_id):
    return get_object_or_404(FacePerson.objects.select_related("cover__photo"), id=person_id, owner=request.user)


def _hidden(user):
    return people.visible_faces(user).filter(assignments__user=user, assignments__source=HIDDEN)


def _counted(request, person_id):
    return get_object_or_404(people.people(request.user), id=person_id)


@router.get("/people", response=PhotoPeopleOut, summary="Your people (faces grouped in your photos), most photos first")
def list_people(request):
    # Someone unnamed whose photos are all in Trash (or hidden) isn't shown until one is back.
    persons = with_contacts([p for p in people.people(request.user) if p.faces or p.name or p.contact_ref])
    return {"unavailable": ai.missing(), "people": persons, "hidden_faces": _hidden(request.user).count(),
            "same": [{"a": a.id, "b": b.id, "similarity": sim} for a, b, sim in people.suggestions(persons)]}


@router.get("/people/hidden-faces", response=list[FaceOut], summary="Faces you hid (nobody: never grouped), newest photo first")
def hidden_faces(request, limit: int = 300):
    rows = (_hidden(request.user).select_related("photo").order_by("-photo__date_taken", "id")
            [:max(1, min(limit, MAX_FACES))])
    return [face_out(f) for f in rows]


@router.get("/faces/{int:face_id}/picture", summary="A video face's picture: the frame it was found in (JPEG)")
def face_picture(request, face_id: int):
    from .AI import pipeline
    face = get_object_or_404(people.visible_faces(request.user).select_related("photo__library"), id=face_id,
                             frame__isnull=False)
    frame = pipeline.video_frame(face.photo.get_filepath(), face.frame, ai.VIDEO_PICTURE)
    if frame is None:
        raise HttpError(404, "That frame can't be read")
    out = io.BytesIO()
    frame.save(out, "JPEG", quality=85)
    response = HttpResponse(out.getvalue(), content_type="image/jpeg")
    response["Cache-Control"] = "private, max-age=31536000, immutable"  # the URL carries the frame (?v=)
    return response


@router.get("/faces/{int:face_id}/cover", summary="A face as a person's cover: the square around it, cut from the "
                                                 "photo itself or a video's frame (JPEG)")
def face_cover(request, face_id: int):
    face = get_object_or_404(people.visible_faces(request.user).select_related("photo__library"), id=face_id)
    picture = people.cover_picture(face)
    if picture is None:
        raise HttpError(404, "That picture can't be read")
    out = io.BytesIO()
    picture.save(out, "JPEG", quality=88)
    response = HttpResponse(out.getvalue(), content_type="image/jpeg")
    response["Cache-Control"] = "private, max-age=31536000, immutable"  # the URL carries the box (?v=)
    return response


@router.get("/people/{int:person_id}/photos", response=PageOut, summary="Photos of one of your people, newest first")
def person_photos(request, person_id: int, before: Optional[datetime.datetime] = None,
                  before_id: Optional[uuid.UUID] = None, limit: int = 120):
    person = _mine(request, person_id)
    faces = Face.objects.filter(assignments__person=person, assignments__source__in=people.PLACED)
    return _page(library(request.user, request).filter(id__in=faces.values("photo_id")), before, limit, before_id,
                 user=request.user)


class PersonFaceOut(FaceOut):
    source: Literal["auto", "confirmed", "rejected"]
    date_taken: Optional[datetime.datetime]


@router.get("/people/{int:person_id}/faces", response=list[PersonFaceOut],
            summary="One person's faces (to confirm or reject), newest photo first")
def person_faces(request, person_id: int, limit: int = 300):
    person = _mine(request, person_id)
    rows = (FaceAssignment.objects.filter(person=person, user=request.user, face__photo__hidden=False,
                                          face__photo__trashed_at=None)
            .select_related("face__photo").order_by("source", "-face__photo__date_taken")
            [:max(1, min(limit, MAX_FACES))])
    return [{**face_out(a.face), "source": a.source, "date_taken": a.face.photo.date_taken}
            for a in rows]


class FacePersonPatch(Schema):
    name: Optional[str] = Field(None, max_length=128)
    contact_ref: Optional[uuid.UUID] = None  # one of your contacts; null unlinks (send it to unlink)
    hidden: Optional[bool] = None
    cover_id: Optional[int] = None  # one of its faces


@router.patch("/people/{int:person_id}", response=FacePersonOut, summary="Name, link to a contact, hide or pick the cover")
def update_person(request, person_id: int, payload: FacePersonPatch):
    person = _mine(request, person_id)
    sent = payload.model_dump(exclude_unset=True)
    fields = []
    if "name" in sent:
        person.name = (sent["name"] or "").strip()
        fields.append("name")
    if "contact_ref" in sent:
        ref = sent["contact_ref"]
        contacts = services.get("contacts") if registry.on("photos.contacts") else None
        if ref and not (contacts and contacts.named(request.user.id, [ref])):
            raise HttpError(404, "No such contact")
        person.contact_ref = ref
        fields.append("contact_ref")
    if sent.get("hidden") is not None:
        person.hidden = sent["hidden"]
        fields.append("hidden")
    if sent.get("cover_id") is not None:
        if not FaceAssignment.objects.filter(person=person, face_id=sent["cover_id"], source__in=people.PLACED).exists():
            raise HttpError(422, "That face isn't this person's")
        person.cover_id, person.cover_chosen = sent["cover_id"], True
        fields += ["cover", "cover_chosen"]
    if fields:
        person.save(update_fields=fields)
    return _counted(request, person.id)


class PeopleMergeIn(Schema):
    into: int  # the one kept: its name, contact and cover stay (with no name it takes the first named one's)
    people: list[int] = Field(..., min_length=1, max_length=500)  # the others: their faces move to it


@router.post("/people/merge", response=FacePersonOut, summary="Merge some of your people into one of them")
def merge(request, payload: PeopleMergeIn):
    target = _mine(request, payload.into)
    ids = set(payload.people) - {target.id}
    sources = list(FacePerson.objects.filter(owner=request.user, id__in=ids))
    if len(sources) != len(ids):
        raise HttpError(404, "Not found")
    if not sources:
        raise HttpError(422, "That's the same person")
    people.merge(request.user, target, sources)
    return _counted(request, target.id)


class NotSameIn(Schema):
    other: int


@router.post("/people/{int:person_id}/not-same", response={204: None},
             summary="Not the same person: never suggest merging these two of yours")
def not_same(request, person_id: int, payload: NotSameIn):
    a, b = _mine(request, person_id), _mine(request, payload.other)
    if a.id == b.id:
        raise HttpError(422, "That's the same person")
    people.tell_apart(a, b)
    return 204, None


class FacesIn(Schema):
    ids: list[int] = Field(..., min_length=1, max_length=1000)
    # hide: nobody (left out of People, never grouped); show: hidden faces back (grouped again)
    action: Literal["confirm", "reject", "hide", "show"]
    person: Optional[int] = None  # confirm without a person: a new person (named `name`)
    name: str = Field("", max_length=128)


class PlacedOut(Schema):
    count: int
    person: Optional[int]  # where they went (a new person's id)


@router.post("/people/faces", response=PlacedOut,
             summary="Confirm faces as a person (moving them there), reject them from one, hide them or show them again")
def place_faces(request, payload: FacesIn):
    if payload.action == "show":
        return {"count": people.show(request.user, payload.ids), "person": None}
    if payload.action == "hide":
        return {"count": people.place(request.user, payload.ids, None, HIDDEN)[1], "person": None}
    person = _mine(request, payload.person) if payload.person is not None else None
    if person is None and payload.action == "reject":
        raise HttpError(422, "Say which person to reject the faces from")
    source = FaceAssignment.CONFIRMED if payload.action == "confirm" else FaceAssignment.REJECTED
    person, count = people.place(request.user, payload.ids, person, source, payload.name.strip())
    return {"count": count, "person": person.id if person else None}


# ---------------------------------------------------------------- the info panel (photos.api.PhotoDetailOut)

class PhotoFaceOut(Schema):
    id: int
    box: list[int]
    picture: Optional[str]  # a video's face: the frame to cut it from; a photo's: none (cut from the photo shown)
    person_id: Optional[int]
    name: str
    source: Optional[Literal["auto", "confirmed"]]


def photo_faces(photo, user):
    """The faces in one photo, with who they are for this account, leaving out the ones it hid: none when it sees
    the photo only through a shared album (its people come from its own libraries)."""
    if not LibraryMember.objects.filter(user=user, library_id=photo.library_id).exists():
        return []
    mine = {a.face_id: a for a in FaceAssignment.objects.filter(user=user, face__photo=photo)
            .exclude(source=FaceAssignment.REJECTED).select_related("person")}
    with_contacts([a.person for a in mine.values() if a.person])
    out = []
    for f in photo.faces.order_by("frame", "x"):
        a = mine.get(f.id)
        if a and a.source == HIDDEN:
            continue
        out.append({"id": f.id, "box": [f.x, f.y, f.w, f.h], "picture": picture_url(f),
                    "person_id": a.person_id if a else None, "name": a.person.label if a else "",
                    "source": a.source if a else None})
    return out
