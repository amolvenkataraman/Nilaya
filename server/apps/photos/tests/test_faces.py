"""Faces and people (photos/AI/faces.py, photos/people.py, photos/api_people.py): the numbers, grouping, videos,
hiding faces, the library switch, and that one account's people never reach another. Small made-up embeddings: no
model needed, except in RealModelTests (skipped without onnxruntime and the model files)."""

import io
import os
import shutil
import tempfile
import unittest
from unittest import mock

import numpy as np
from django.core.management import call_command
from django.core.management.base import CommandError
from django.test import TestCase, override_settings
from PIL import Image

from apps.contacts.models import Contact
from nilaya.users.models import User

from apps.photos import people
from apps.photos.AI import faces as ai
from apps.photos.AI import pipeline
from apps.photos.models import Album, AlbumPhoto, Face, FaceAssignment, FacePerson, Library, LibraryMember, Photo

RNG = np.random.default_rng(7)
BASE = ai.unit(RNG.normal(size=(6, ai.DIMS)).astype(np.float32))  # six made-up people, nearly orthogonal


def look(who, noise=0.25):
    """Another photo of made-up person `who`: their direction plus a little noise (cosine ~0.75 between two)."""
    return ai.unit(BASE[who] + noise * ai.unit(RNG.normal(size=ai.DIMS).astype(np.float32)))


def add_face(photo, vector, x=1000):
    return Face.objects.create(photo=photo, x=x, y=1000, w=2000, h=2500, score=950, model=ai.MODEL_ID,
                               embedding=ai.direction(vector), quality=200)


class NumbersTests(TestCase):
    def test_int8_storage_keeps_cosine(self):
        v = look(0)
        emb = ai.direction(v)
        self.assertEqual(len(emb), 512)  # no scale kept: cosine only needs the direction
        self.assertGreater(float(ai.vectors([emb])[0] @ v), 0.999)
        self.assertGreater(float(ai.from_direction(ai.direction(v * 3)) @ v), 0.999)

    def test_same_faces_pairs_overlapping_boxes_best_first_once_each(self):
        old = [(1000, 1000, 2000, 2000), (6000, 1000, 2000, 2000), (0, 8000, 500, 500)]
        new = [(6100, 1100, 2000, 2000), (1200, 1000, 2000, 2000), (1000, 1000, 1900, 2000), (3000, 3000, 900, 900)]
        # old 0 overlaps new 1 and new 2: the closer one (new 2) wins; old 2 and new 3 overlap nothing
        self.assertEqual(sorted(ai.same_faces(old, new)), [(0, 2), (1, 0)])
        self.assertEqual(ai.same_faces([], new), [])
        self.assertEqual(ai.same_faces([(0, 0, 1000, 1000)], [(600, 600, 1000, 1000)]), [])  # IoU 0.09

    def test_clusters_are_mutual_neighbours_above_the_threshold(self):
        vecs = np.stack([look(0) for _ in range(5)] + [look(1) for _ in range(4)] + [BASE[2], BASE[3]])
        for block in (1024, 3):  # in blocks or not: the same groups
            groups = ai.clusters(vecs, 0.4, 10, block=block)
            self.assertEqual([sorted(g) for g in groups[:2]], [[0, 1, 2, 3, 4], [5, 6, 7, 8]])
            self.assertEqual(sorted(len(g) for g in groups[2:]), [1, 1])  # two strangers: alone
        self.assertEqual(len(ai.clusters(vecs, 0.99, 10)), len(vecs))  # nothing that similar
        self.assertEqual(ai.clusters(vecs[:0], 0.4, 10), [])

    def test_alignment_maps_the_template_onto_itself_and_undoes_a_turn(self):
        t = ai.TEMPLATE
        np.testing.assert_allclose(ai.similarity_transform(t, t), [[1, 0, 0], [0, 1, 0]], atol=1e-9)
        a = np.deg2rad(20)
        turned = (t @ np.array([[np.cos(a), np.sin(a)], [-np.sin(a), np.cos(a)]])) * 2.5 + (300, 40)
        m = ai.similarity_transform(turned, t)
        np.testing.assert_allclose(np.c_[turned, np.ones(5)] @ m.T, t, atol=1e-6)


class PeopleTestCase(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.amol = User.objects.create_user("amol", password="pw")
        cls.alex = User.objects.create_user("alex", password="pw")
        cls.lib = Library.objects.create(name="Phone", owner=cls.amol, path="/x/")
        LibraryMember.objects.create(library=cls.lib, user=cls.amol, role="owner")
        LibraryMember.objects.create(library=cls.lib, user=cls.alex, role="viewer")
        cls.photos = [Photo.objects.create(owner=cls.amol, library=cls.lib, filepath=f"{i}.jpg", orientation=1,
                                           thumbnail_width=300, thumbnail_height=200) for i in range(12)]
        # person 0 in photos 0-4, person 1 in 5-8 (and with person 0 in photo 4), a stranger in 9
        cls.faces0 = [add_face(cls.photos[i], look(0)) for i in range(5)]
        cls.faces1 = [add_face(cls.photos[i], look(1), x=5000) for i in (4, 5, 6, 7, 8)]
        cls.stranger = add_face(cls.photos[9], BASE[5])

    def person_of(self, user, face):
        return FaceAssignment.objects.filter(user=user, face=face).values_list("person_id", "source").first()


class GroupingTests(PeopleTestCase):
    def test_faces_are_grouped_and_new_ones_join_the_nearest_person(self):
        people.update(self.amol)
        self.assertEqual(FacePerson.objects.filter(owner=self.amol).count(), 2)
        p0 = self.person_of(self.amol, self.faces0[0])[0]
        self.assertTrue(all(self.person_of(self.amol, f) == (p0, FaceAssignment.AUTO) for f in self.faces0))
        self.assertNotEqual(self.person_of(self.amol, self.faces1[0])[0], p0)
        self.assertIsNone(self.person_of(self.amol, self.stranger))  # one face: nobody yet
        person = FacePerson.objects.get(id=p0)
        self.assertIn(person.cover_id, [f.id for f in self.faces0])
        self.assertGreater(float(ai.from_direction(person.centroid) @ BASE[0]), 0.9)

        later = add_face(self.photos[10], look(0))
        people.update(self.amol)
        self.assertEqual(self.person_of(self.amol, later), (p0, FaceAssignment.AUTO))

    def test_rejected_faces_are_never_placed_again_and_confirmed_ones_stay(self):
        people.update(self.amol)
        p0 = FacePerson.objects.get(id=self.person_of(self.amol, self.faces0[0])[0])
        p1 = FacePerson.objects.get(id=self.person_of(self.amol, self.faces1[0])[0])
        people.place(self.amol, [self.faces0[0].id], p0, FaceAssignment.REJECTED)
        people.place(self.amol, [self.faces0[1].id], p1, FaceAssignment.CONFIRMED)  # the account knows better
        people.update(self.amol)
        self.assertEqual(self.person_of(self.amol, self.faces0[0]), (p0.id, FaceAssignment.REJECTED))
        self.assertEqual(self.person_of(self.amol, self.faces0[1]), (p1.id, FaceAssignment.CONFIRMED))
        self.assertEqual(set(people.people(self.amol).values_list("faces", flat=True)), {3, 6})

    def test_someone_is_in_a_photo_once(self):
        # photo 10: person 0 next to someone who looks a lot like them (their brother, say)
        people.update(self.amol)
        p0 = self.person_of(self.amol, self.faces0[0])[0]
        me = add_face(self.photos[10], look(0, noise=0.1))
        brother = add_face(self.photos[10], look(0, noise=0.5), x=5000)
        people.update(self.amol)
        self.assertEqual(self.person_of(self.amol, me), (p0, FaceAssignment.AUTO))  # the surer one gets the place
        self.assertIsNone(self.person_of(self.amol, brother))  # not person 0 a second time: nobody yet

    def test_a_new_group_takes_one_face_per_photo(self):
        twins = [(add_face(self.photos[i], look(2)), add_face(self.photos[i], look(2), x=5000)) for i in (0, 1, 2, 3)]
        people.update(self.amol)
        placed = [f for pair in twins for f in pair if self.person_of(self.amol, f)]
        self.assertEqual(len(placed), 4)
        self.assertEqual(len({f.photo_id for f in placed}), 4)
        self.assertEqual(len({self.person_of(self.amol, f)[0] for f in placed}), 1)

    def test_faces_grouped_twice_in_one_photo_are_untangled(self):
        people.update(self.amol)
        p0 = FacePerson.objects.get(id=self.person_of(self.amol, self.faces0[0])[0])
        # as grouping did before it knew better: photo 4's person-1 face given to person 0 too
        FaceAssignment.objects.filter(user=self.amol, face=self.faces1[0]).update(person=p0)
        people.update(self.amol)
        self.assertEqual(self.person_of(self.amol, self.faces0[4]), (p0.id, FaceAssignment.AUTO))  # the likelier
        self.assertNotEqual(self.person_of(self.amol, self.faces1[0])[0], p0.id)  # back with person 1

        # confirming one face as someone frees an automatic one of theirs in the same photo: placed again, with
        # nobody here (it looks like no one else)
        people.place(self.amol, [self.faces1[0].id], p0, FaceAssignment.CONFIRMED)
        self.assertEqual(self.person_of(self.amol, self.faces1[0]), (p0.id, FaceAssignment.CONFIRMED))
        self.assertIsNone(self.person_of(self.amol, self.faces0[4]))

    def test_the_cover_is_the_biggest_face_until_the_account_picks_one(self):
        people.update(self.amol)
        p0 = FacePerson.objects.get(id=self.person_of(self.amol, self.faces0[0])[0])
        Face.objects.filter(id__in=[f.id for f in self.faces0]).update(w=300, h=400)  # small: ~45 px
        Face.objects.filter(id=self.faces0[2].id).update(w=900, h=1200)  # the closest-up of them
        people.refresh([p0.id])
        p0.refresh_from_db()
        self.assertEqual((p0.cover_id, p0.cover_chosen), (self.faces0[2].id, False))

        self.client.force_login(self.amol)
        r = self.client.patch(f"/api/v3/photos/people/{p0.id}", {"cover_id": self.faces0[3].id},
                              content_type="application/json")
        self.assertEqual(r.json()["cover"]["thumb_url"].split("?")[0], f"/api/v3/photos/faces/{self.faces0[3].id}/cover")
        people.update(self.amol, [add_face(self.photos[10], look(0)).id])  # more faces come: the pick stays
        p0.refresh_from_db()
        self.assertEqual((p0.cover_id, p0.cover_chosen), (self.faces0[3].id, True))

    def test_merging_moves_faces_and_keeps_a_name(self):
        people.update(self.amol)
        p0 = FacePerson.objects.get(id=self.person_of(self.amol, self.faces0[0])[0])
        p1 = FacePerson.objects.get(id=self.person_of(self.amol, self.faces1[0])[0])
        p1.name = "Bob"
        p1.save()
        people.place(self.amol, [self.faces1[1].id], p1, FaceAssignment.REJECTED)
        people.merge(self.amol, p0, [p1])
        p0.refresh_from_db()
        self.assertEqual(p0.name, "Bob")
        self.assertFalse(FacePerson.objects.filter(id=p1.id).exists())
        self.assertEqual(people.people(self.amol).get(id=p0.id).photos, 8)  # 9, less the one rejected
        self.assertEqual(self.person_of(self.amol, self.faces1[1]), (p0.id, FaceAssignment.REJECTED))
        # split back: move faces to someone new (named), as from the person's Faces
        bob, moved = people.place(self.amol, [f.id for f in self.faces1[2:]], None, FaceAssignment.CONFIRMED, "Bobby")
        self.assertEqual((moved, people.people(self.amol).get(id=bob.id).photos), (3, 3))

    def test_merging_several_keeps_the_ones_name_and_contact_and_who_was_told_apart(self):
        bob = Contact.objects.create(owner=self.amol, first_name="Bob")
        kept, same_name, linked, apart = (FacePerson.objects.create(owner=self.amol, centroid=ai.direction(look(0)), **kw)
                                          for kw in ({"name": "Bob", "hidden": True}, {"name": "Bob"},
                                                     {"contact_ref": bob.id, "hidden": True}, {"name": "Ann"}))
        people.tell_apart(same_name, apart)
        people.merge(self.amol, kept, [same_name, linked])
        kept.refresh_from_db()
        apart.refresh_from_db()
        self.assertEqual((kept.label, kept.contact_ref, kept.hidden), ("Bob", bob.id, False))  # one was shown
        self.assertEqual((kept.not_same, apart.not_same), ([apart.id], [kept.id]))
        self.assertEqual(FacePerson.objects.filter(owner=self.amol).count(), 2)
        # another name never replaces the kept one's
        ann = FacePerson.objects.create(owner=self.amol, centroid=ai.direction(look(0)),
                                    contact_ref=Contact.objects.create(owner=self.amol, first_name="Ann").id)
        people.merge(self.amol, kept, [ann])
        kept.refresh_from_db()
        self.assertEqual((kept.label, kept.contact_ref), ("Bob", bob.id))


class SamePersonTests(PeopleTestCase):
    def setUp(self):
        people.update(self.amol)
        self.p0 = FacePerson.objects.get(id=self.person_of(self.amol, self.faces0[0])[0])
        # grouping split person 0: two of its faces are someone else now
        self.split = people.place(self.amol, [self.faces0[0].id, self.faces0[1].id], None, FaceAssignment.CONFIRMED)[0]
        self.client.force_login(self.amol)

    def same(self):
        return [(s["a"], s["b"]) for s in self.client.get("/api/v3/photos/people").json()["same"]]

    def test_people_alike_are_suggested_until_told_apart_or_merged(self):
        self.assertEqual(self.same(), [(self.p0.id, self.split.id)])  # person 1 and the stranger aren't alike
        r = self.client.post(f"/api/v3/photos/people/{self.split.id}/not-same", {"other": self.p0.id},
                             content_type="application/json")
        self.assertEqual(r.status_code, 204)
        self.assertEqual(self.same(), [])
        r = self.client.post("/api/v3/photos/people/merge", {"into": self.p0.id, "people": [self.split.id]},
                             content_type="application/json")
        self.assertEqual((r.status_code, r.json()["faces"]), (200, 5), r.content)
        self.assertFalse(FacePerson.objects.filter(id=self.split.id).exists())

    def test_hidden_people_and_different_names_are_not_suggested(self):
        FacePerson.objects.filter(id=self.p0.id).update(name="Ann")
        FacePerson.objects.filter(id=self.split.id).update(name="ann")
        self.assertEqual(len(self.same()), 1)  # one name, typed twice
        FacePerson.objects.filter(id=self.split.id).update(name="Bea")
        self.assertEqual(self.same(), [])
        FacePerson.objects.filter(id=self.split.id).update(name="", hidden=True)
        self.assertEqual(self.same(), [])

    def test_the_threshold_is_data(self):
        with mock.patch.dict(people.SAME, similarity=0.999):
            self.assertEqual(self.same(), [])


class IsolationTests(PeopleTestCase):
    """Two accounts see the same library: the faces are shared, the people never are."""

    def setUp(self):
        people.update(self.amol)
        people.update(self.alex)
        self.mine = FacePerson.objects.filter(owner=self.amol).first()
        self.mine.name = "Mum"
        self.mine.save()

    def test_each_account_has_its_own_people_over_the_same_faces(self):
        self.assertEqual(FacePerson.objects.filter(owner=self.alex).count(), 2)
        self.assertEqual(Face.objects.count(), 11)  # never copied per account
        self.client.force_login(self.alex)
        listed = self.client.get("/api/v3/photos/people").json()["people"]
        self.assertEqual({p["id"] for p in listed}, set(FacePerson.objects.filter(owner=self.alex).values_list("id", flat=True)))
        self.assertNotIn("Mum", [p["name"] for p in listed])

    def test_another_account_cant_read_or_change_your_people(self):
        self.client.force_login(self.alex)
        theirs = FacePerson.objects.filter(owner=self.alex).first()
        for r in (self.client.get(f"/api/v3/photos/people/{self.mine.id}/photos"),
                  self.client.get(f"/api/v3/photos/people/{self.mine.id}/faces"),
                  self.client.patch(f"/api/v3/photos/people/{self.mine.id}", {"name": "x"}, content_type="application/json"),
                  self.client.post("/api/v3/photos/people/merge", {"into": theirs.id, "people": [self.mine.id]},
                                   content_type="application/json"),
                  self.client.post("/api/v3/photos/people/merge", {"into": self.mine.id, "people": [theirs.id]},
                                   content_type="application/json"),
                  self.client.post(f"/api/v3/photos/people/{theirs.id}/not-same", {"other": self.mine.id},
                                   content_type="application/json"),
                  self.client.post(f"/api/v3/photos/people/{self.mine.id}/not-same", {"other": theirs.id},
                                   content_type="application/json"),
                  self.client.post("/api/v3/photos/people/faces", {"ids": [self.faces0[0].id], "action": "reject",
                                                                  "person": self.mine.id}, content_type="application/json")):
            self.assertEqual(r.status_code, 404, r.content)
        self.mine.refresh_from_db()
        self.assertEqual((self.mine.name, self.mine.not_same), ("Mum", []))
        self.assertTrue(FacePerson.objects.filter(id=theirs.id, not_same=[]).exists())
        # nor link one of your contacts: only the account's own
        contact = Contact.objects.create(owner=self.amol, first_name="Mum")
        r = self.client.patch(f"/api/v3/photos/people/{theirs.id}", {"contact_ref": str(contact.id)},
                              content_type="application/json")
        self.assertEqual(r.status_code, 404)

    def test_the_info_panel_shows_only_your_names(self):
        self.client.force_login(self.alex)
        faces = self.client.get(f"/api/v3/photos/{self.photos[0].id}/details").json()["faces"]
        self.assertEqual(len(faces), 1)
        self.assertNotEqual(faces[0]["name"], "Mum")
        self.assertIn(faces[0]["person_id"], set(FacePerson.objects.filter(owner=self.alex).values_list("id", flat=True)))

    def test_search_reads_only_your_names_and_people_in_one_photo_must_all_be_there(self):
        other = FacePerson.objects.filter(owner=self.amol).exclude(id=self.mine.id).get()
        other.contact_ref = Contact.objects.create(owner=self.amol, first_name="Robert", nickname="Bob").id
        other.save()
        Photo.objects.filter(library=self.lib).update(date_taken="2024-01-01T10:00:00Z")
        self.client.force_login(self.amol)
        both = self.client.get("/api/v3/photos/search", {"q": "mum bob"}).json()
        self.assertEqual([t["type"] for t in both["interpreted"]], ["person", "person"])
        self.assertEqual([i["id"] for i in both["items"]], [str(self.photos[4].id)])
        self.assertEqual(self.client.get("/api/v3/photos/search", {"q": "mum"}).json()["count"], 5)
        self.client.force_login(self.alex)
        read = self.client.get("/api/v3/photos/search", {"q": "mum"}).json()["interpreted"]
        self.assertNotIn("person", [t["type"] for t in read])  # alex never named anyone Mum


class PrivacyTests(PeopleTestCase):
    def test_a_shared_album_member_gets_no_faces_from_it(self):
        sam = User.objects.create_user("sam", password="pw")
        album = Album.objects.create(owner=self.amol, name="Trip", public=True)
        AlbumPhoto.objects.create(album=album, photo=self.photos[0])
        album.members.create(user=sam)
        self.assertEqual(people.update(sam), set())
        self.client.force_login(sam)
        self.assertEqual(self.client.get(f"/api/v3/photos/{self.photos[0].id}/details").json()["faces"], [])
        public = self.client.get(f"/api/v3/photos/public/albums/{album.id}").content.decode()
        self.assertNotIn("face", public.lower())

    def test_someone_given_a_library_gets_its_faces_grouped(self):
        sam = User.objects.create_user("sam", password="pw")
        with self.captureOnCommitCallbacks(execute=True):  # Celery runs inline here (localdev/nilaya.dev.toml)
            LibraryMember.objects.create(library=self.lib, user=sam, role="viewer")
        self.assertEqual(FacePerson.objects.filter(owner=sam).count(), 2)


class HideTests(PeopleTestCase):
    def test_a_hidden_face_is_nobody_and_never_placed_until_shown_again(self):
        people.update(self.amol)
        people.update(self.alex)
        p0 = self.person_of(self.amol, self.faces0[0])[0]
        self.client.force_login(self.amol)
        r = self.client.post("/api/v3/photos/people/faces", {"ids": [self.faces0[0].id, self.stranger.id], "action": "hide"},
                             content_type="application/json")
        self.assertEqual(r.json(), {"count": 2, "person": None})
        self.assertEqual(self.person_of(self.amol, self.faces0[0]), (None, FaceAssignment.HIDDEN))
        people.update(self.amol)
        self.assertEqual(self.person_of(self.amol, self.faces0[0]), (None, FaceAssignment.HIDDEN))  # not suggested
        listed = self.client.get("/api/v3/photos/people").json()
        self.assertEqual(listed["hidden_faces"], 2)
        self.assertEqual({p["id"]: p["faces"] for p in listed["people"]}[p0], 4)
        self.assertNotIn(self.faces0[0].id, [f["id"] for f in self.client.get(f"/api/v3/photos/people/{p0}/faces").json()])
        self.assertEqual(self.client.get(f"/api/v3/photos/{self.photos[0].id}/details").json()["faces"], [])
        self.assertEqual({f["id"] for f in self.client.get("/api/v3/photos/people/hidden-faces").json()},
                         {self.faces0[0].id, self.stranger.id})

        # per account: alex still sees it as one of theirs, and can't show amol's again
        self.client.force_login(self.alex)
        self.assertEqual(len(self.client.get(f"/api/v3/photos/{self.photos[0].id}/details").json()["faces"]), 1)
        r = self.client.post("/api/v3/photos/people/faces", {"ids": [self.faces0[0].id], "action": "show"},
                             content_type="application/json")
        self.assertEqual(r.json()["count"], 0)
        self.assertEqual(self.person_of(self.amol, self.faces0[0]), (None, FaceAssignment.HIDDEN))

        self.client.force_login(self.amol)
        r = self.client.post("/api/v3/photos/people/faces", {"ids": [self.faces0[0].id], "action": "show"},
                             content_type="application/json")
        self.assertEqual(r.json()["count"], 1)
        self.assertEqual(self.person_of(self.amol, self.faces0[0]), (p0, FaceAssignment.AUTO))  # placed again at once


class LibrarySwitchTests(PeopleTestCase):
    def switch(self, on):
        return self.client.patch(f"/api/v3/photos/libraries/{self.lib.id}", {"faces": on}, content_type="application/json")

    def test_owners_and_editors_switch_it_and_off_deletes_the_librarys_faces(self):
        people.update(self.amol)
        people.update(self.alex)
        mum = FacePerson.objects.get(id=self.person_of(self.amol, self.faces0[0])[0])
        mum.name = "Mum"
        mum.save()
        Photo.objects.filter(library=self.lib).update(ai_index_info={"faces": ai.MODEL_ID, "objects": [0]})
        self.client.force_login(self.alex)  # a viewer
        self.assertEqual(self.switch(False).status_code, 403)
        self.assertEqual(Face.objects.count(), 11)

        self.client.force_login(self.amol)
        self.assertEqual(self.switch(False).json(), {"id": self.lib.id, "visible": True, "faces": False})
        self.assertFalse(Face.objects.exists())
        self.assertFalse(FaceAssignment.objects.exists())  # every account's
        self.assertEqual(list(FacePerson.objects.values_list("id", "cover")), [(mum.id, None)])  # a name stays
        self.assertEqual(Photo.objects.get(id=self.photos[0].id).ai_index_info, {"objects": [0]})  # looked at afresh
        self.assertFalse(self.client.get("/api/v3/photos/libraries").json()[0]["faces"])

        with mock.patch("apps.photos.tasks.find_faces.delay") as task, self.captureOnCommitCallbacks(execute=True):
            self.switch(True)
        task.assert_called_once_with([self.lib.id])

    def test_the_nightly_run_queues_faces_only_when_they_can_run(self):
        from apps.photos.tasks import find_faces_nightly
        with mock.patch.object(ai, "missing", return_value="no models"), mock.patch("apps.photos.tasks.find_faces.delay") as task:
            find_faces_nightly()
        task.assert_not_called()  # no AI install: nothing waits in Redis for a worker that isn't there
        with mock.patch.object(ai, "missing", return_value=None), mock.patch("apps.photos.tasks.find_faces.delay") as task:
            find_faces_nightly()
        task.assert_called_once_with()
        Library.objects.update(faces=False)
        with mock.patch.object(ai, "missing", return_value=None), mock.patch("apps.photos.tasks.find_faces.delay") as task:
            find_faces_nightly()
        task.assert_not_called()

    def test_the_task_looks_only_at_photos_not_done_in_libraries_switched_on(self):
        from apps.photos.tasks import find_faces
        off = Library.objects.create(name="Landscapes", owner=self.amol, path="/y/", faces=False)
        Photo.objects.create(owner=self.amol, library=off, filepath="hill.jpg", orientation=1)
        Photo.objects.filter(id__in=[p.id for p in self.photos[:6]]).update(ai_index_info={"faces": ai.MODEL_ID})
        with mock.patch.object(ai, "missing", return_value=None), mock.patch.object(pipeline, "run") as run:
            find_faces()
        self.assertEqual({p.id for p in run.call_args.args[0]}, {p.id for p in self.photos[6:]})
        with mock.patch.object(ai, "missing", return_value="no models"), mock.patch.object(pipeline, "run") as run:
            find_faces()
        run.assert_not_called()


class FakeEngine:
    """Finds these boxes (made-up person 2) in every picture, or what faces(n) says for the n-th picture; the crop it
    hands over is the face's vector, so embedding just gives it back."""

    def __init__(self, boxes=((0.25, 0.25, 0.2, 0.3),), faces=None):
        self.sizes, self.embedded = [], 0
        self.faces = faces or (lambda n: [(b, look(2)) for b in boxes])

    def find(self, image):
        self.sizes.append(image.size)
        return [{"box": b, "score": 0.93, "quality": 120.0, "crop": v} for b, v in self.faces(len(self.sizes) - 1)]

    def embed(self, crop):
        self.embedded += 1
        return crop


class StepTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        import cv2
        cls.dir = tempfile.mkdtemp()
        cls.addClassCleanup(shutil.rmtree, cls.dir)
        cls.user = User.objects.create_user("ai", password="pw")
        album = Library.objects.create(name="Phone", owner=cls.user, path=cls.dir + "/")
        LibraryMember.objects.create(library=album, user=cls.user, role="owner")
        Image.new("RGB", (3000, 2000), (90, 120, 150)).save(f"{cls.dir}/a.jpg")
        cls.photo = Photo.objects.create(owner=cls.user, library=album, filepath="a.jpg")
        # 3 s at 10 fps: under 15 s, a frame every 0.5 s (pipeline.json), so frames 2, 7, 12, 17, 22 and 27
        out = cv2.VideoWriter(f"{cls.dir}/b.avi", cv2.VideoWriter_fourcc(*"MJPG"), 10, (64, 48))
        for i in range(30):
            out.write(np.full((48, 64, 3), i * 8, np.uint8))
        out.release()
        cls.video = Photo.objects.create(owner=cls.user, library=album, filepath="b.avi", video=True,
                                         duration_s=3, thumbnail_width=64, thumbnail_height=48)

    def test_faces_share_the_decode_and_the_video_frames_with_objects_and_are_stored_once(self):
        engine = FakeEngine()

        class Objects:  # a stand-in objects step
            name, decode = "objects", 640
            sizes, saved = [], []

            def wants(self, photo):
                return True

            def look(self, image):
                self.sizes.append(image.size)
                return image.size

            def save(self, photo, found):
                self.saved.append([frame for frame, _ in found])

            def finish(self):
                pass

        from apps.photos.AI import objects
        with mock.patch.object(ai, "load_engine", return_value=engine), \
                mock.patch.object(objects, "start", return_value=Objects()), \
                mock.patch.object(pipeline, "decode", wraps=pipeline.decode) as decode, \
                mock.patch.object(pipeline, "_read", wraps=pipeline._read) as read:
            pipeline.run([self.photo, self.video], ["objects", "faces"])
            pipeline.run([self.photo, self.video], ["faces"])  # done: not looked at again
        self.assertEqual(decode.call_count, 1)  # one decode, at the size faces want
        self.assertEqual(decode.call_args.args[1], ai.DATA["decode"])
        self.assertEqual(read.call_count, 6)  # and each video frame read once, for both
        self.assertEqual(Objects.saved, [[None], [2, 7, 12, 17, 22, 27]])
        self.assertEqual(Objects.sizes, [(2048, 1365)] + [(64, 48)] * 6)  # 1/2 would be under 1024: full, then 2 x 1024
        self.assertEqual(engine.sizes, Objects.sizes)
        face = Face.objects.get(photo=self.photo)
        self.assertEqual((face.frame, face.x, face.y, face.w, face.h, face.score), (None, 2500, 2500, 2000, 3000, 930))
        self.assertEqual(list(Face.objects.filter(photo=self.video).values_list("frame", flat=True)), [2])  # one person
        self.photo.refresh_from_db()
        self.assertEqual(self.photo.ai_index_info["faces"], ai.MODEL_ID)
        with mock.patch.object(ai, "load_engine", return_value=engine):
            pipeline.run([self.photo, self.video], ["faces"], force=True)  # --force: found again, not twice
        self.assertEqual(Face.objects.count(), 2)

    def test_a_video_keeps_one_face_per_person_and_shows_it_from_its_frame(self):
        a, c = (0.1, 0.1, 0.2, 0.3), (0.75, 0.6, 0.2, 0.3)
        # A stays put (followed from frame to frame: embedded once); B jumps about (embedded each time, one person);
        # C is in one frame only
        engine = FakeEngine(faces=lambda n: [(a, look(0)), ((0.4 + 0.3 * (n % 2), 0.1, 0.2, 0.3), look(1))]
                            + ([(c, BASE[3])] if n == 4 else []))
        with mock.patch.object(ai, "load_engine", return_value=engine):
            pipeline.run([self.video], ["faces"])
        self.assertEqual(engine.embedded, 1 + 6 + 1)
        faces = list(Face.objects.filter(photo=self.video).order_by("x").values_list("frame", "x"))
        self.assertEqual(faces, [(2, 1000), (2, 4000), (22, 7500)])

        face = Face.objects.get(photo=self.video, x=7500)
        self.client.force_login(self.user)
        r = self.client.get(f"/api/v3/photos/faces/{face.id}/picture")
        self.assertEqual((r.status_code, r["Content-Type"]), (200, "image/jpeg"))
        self.assertEqual(Image.open(io.BytesIO(r.content)).size, (64, 48))
        shown = self.client.get(f"/api/v3/photos/{self.video.id}/details").json()["faces"]
        self.assertEqual(shown[-1]["picture"], f"/api/v3/photos/faces/{face.id}/picture?v=22")
        # not for a photo's face (cut from its thumbnail), nor for someone who doesn't see the library
        photo_face = Face.objects.create(photo=self.photo, x=0, y=0, w=10, h=10, score=900, model=ai.MODEL_ID,
                                                  embedding=ai.direction(look(0)), quality=100)
        self.assertEqual(self.client.get(f"/api/v3/photos/faces/{photo_face.id}/picture").status_code, 404)
        self.client.force_login(User.objects.create_user("eve", password="pw"))
        self.assertEqual(self.client.get(f"/api/v3/photos/faces/{face.id}/picture").status_code, 404)

    def test_a_cover_is_cut_from_the_photo_itself(self):
        from PIL import ImageDraw
        img = Image.new("RGB", (3000, 2000), (90, 120, 150))
        ImageDraw.Draw(img).rectangle((1500, 600, 1800, 1000), fill=(220, 30, 30))  # the face: x .5, y .3, w .1, h .2
        img.save(f"{self.dir}/c.jpg")
        photo = Photo.objects.create(owner=self.user, library=self.photo.library, filepath="c.jpg",
                                     thumbnail_width=300, thumbnail_height=200)
        face = Face.objects.create(photo=photo, x=5000, y=3000, w=1000, h=2000, score=950, model=ai.MODEL_ID,
                                   embedding=ai.direction(look(0)), quality=200)
        self.client.force_login(self.user)
        r = self.client.get(f"/api/v3/photos/faces/{face.id}/cover?v=1")
        self.assertEqual((r.status_code, r["Content-Type"]), (200, "image/jpeg"))
        cover = Image.open(io.BytesIO(r.content)).convert("RGB")
        self.assertEqual(cover.size, (320, 320))  # sharp: from the 3000 px photo, not its 300 px thumbnail
        x, y, w, h = people.cover_box([5000, 3000, 1000, 2000], 1.5)
        red = cover.getpixel((round((x + w / 2) / 10000 * 320), round((y + h / 2) / 10000 * 320)))
        self.assertGreater(red[0], 180)
        self.assertLess(red[2], 80)
        self.client.force_login(User.objects.create_user("eve2", password="pw"))
        self.assertEqual(self.client.get(f"/api/v3/photos/faces/{face.id}/cover").status_code, 404)

    def test_looking_again_keeps_the_faces_found_again_and_who_they_are(self):

        def run(*boxes):
            with mock.patch.object(ai, "load_engine", return_value=FakeEngine(boxes)):
                pipeline.run([self.photo], ["faces"], force=True)

        run((0.1, 0.1, 0.2, 0.3), (0.6, 0.1, 0.2, 0.3))
        kept, gone = Face.objects.order_by("x")
        bob, _ = people.place(self.user, [kept.id], None, FaceAssignment.CONFIRMED, name="Bob")
        # A new model or --force: the first face is found again a little moved, the second not, one more appears
        run((0.11, 0.1, 0.2, 0.3), (0.4, 0.6, 0.2, 0.3))
        again = Face.objects.get(id=kept.id)
        self.assertEqual(again.x, 1100)
        self.assertFalse(Face.objects.filter(id=gone.id).exists())
        self.assertEqual(Face.objects.count(), 2)
        self.assertTrue(FaceAssignment.objects.filter(face=again, person=bob, source=FaceAssignment.CONFIRMED).exists())

    def test_without_onnxruntime_faces_are_skipped_with_one_line(self):
        with mock.patch("importlib.util.find_spec", return_value=None), \
                self.assertLogs("apps.photos.AI.faces", "WARNING") as logs:
            self.assertIsNone(ai.start())
        self.assertIn("onnxruntime isn't installed", logs.output[0])


class FetchFaceModelsTests(TestCase):
    def test_offline_it_never_downloads_and_check_verifies_both_files(self):
        with tempfile.TemporaryDirectory() as d, override_settings(PHOTOS_FACE_MODELS=d, ONLINE_MODE=False), \
                mock.patch("requests.get") as get:
            with self.assertRaisesMessage(CommandError, "ONLINE_MODE is off"):
                call_command("fetch_object_model", "--faces")
            get.assert_not_called()
            with self.assertRaisesMessage(CommandError, ai.MODELS["detector"]["file"]):
                call_command("fetch_object_model", "--faces", "--check")
        for m in ai.MODELS.values():
            self.assertRegex(m["url"], r"/resolve/[0-9a-f]{40}/")
            self.assertRegex(m["sha256"], r"^[0-9a-f]{64}$")
        # Only AuraFace's own recognition file: the rest of that repo is InsightFace's (non-commercial)
        self.assertTrue(ai.MODELS["recognizer"]["url"].endswith("/glintr100.onnx"))


class RealModelTests(TestCase):
    @classmethod
    def setUpClass(cls):
        if ai.missing():  # before TestCase opens its class transaction: skipping after it would leave it open
            raise unittest.SkipTest(f"faces can't run here: {ai.missing()}")
        super().setUpClass()

    def test_the_real_models_load_and_embed(self):
        engine = ai.load_engine()
        self.assertEqual(engine.find(Image.new("RGB", (800, 600), (200, 200, 200))), [])
        crop = (np.random.default_rng(1).random((ai.CROP, ai.CROP, 3)) * 255).astype(np.uint8)
        v = engine.embed(crop)
        self.assertEqual(v.shape, (ai.DIMS,))
        self.assertAlmostEqual(float(np.linalg.norm(v)), 1.0, places=4)
        test_photo = os.path.join(os.path.dirname(__file__), "testdata", "IMG_0001.HEIC")
        from apps.photos import imaging
        imaging.register()
        self.assertIsInstance(engine.find(pipeline.decode(test_photo, ai.DATA["decode"])), list)
