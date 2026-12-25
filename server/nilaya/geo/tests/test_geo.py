from types import SimpleNamespace as NS
from unittest import mock

from django.core.cache import cache
from django.test import SimpleTestCase, TestCase

from nilaya.geo import naming, places


def _place(name, tier=None, kind="locality", codes=None):
    return NS(name=name, tier=tier, kind=NS(value=kind), codes=codes or {}, id=f"x:{name}")


def _result(city=None, parks=(), within_city=True, cdp=False, near=(), water=None):
    c = _place(city, codes={"class": "cdp"} if cdp else {}) if city else None
    return NS(city=c, within=tuple(parks), city_within=within_city, near=tuple(near), water=water)


def _water(name, relation="on", km=1.0, kind="lake"):
    return NS(place=_place(name, kind="water", codes={"type": kind}), relation=NS(value=relation), distance_km=km)


class PlaceNameTests(SimpleTestCase):
    def test_city_national_park_and_both(self):
        park, forest = _place("Yosemite National Park", 1, "park"), _place("Sierra National Forest", 2, "park")
        self.assertEqual(naming.place_name(_result("Toronto")), "Toronto")
        self.assertEqual(naming.place_name(_result("Yosemite Valley", [park], cdp=True)), "Yosemite National Park")
        self.assertEqual(naming.place_name(_result("San Francisco", [park])), "Yosemite National Park, San Francisco")
        self.assertEqual(naming.place_name(_result("Mill Valley", [park], within_city=False)), "Yosemite National Park")
        self.assertEqual(naming.place_name(_result("Fresno", [forest])), "Fresno")  # a forest never replaces a town
        self.assertEqual(naming.place_name(_result(None, [forest])), "Sierra National Forest")
        town = NS(place=_place("Three Rivers"))
        self.assertEqual(naming.place_name(_result(None, near=[NS(place=_place("Lake", kind="water")), town])), "Three Rivers")

    def test_on_the_water_is_the_water_but_the_shore_keeps_its_town(self):
        self.assertEqual(naming.place_name(_result("Toronto", water=_water("Lake Ontario"))), "Lake Ontario")
        self.assertEqual(naming.place_name(_result("Toronto", near=[_water("Lake Ontario", "near", 0.008)])), "Lake Ontario")
        self.assertEqual(naming.place_name(_result("Toronto", near=[_water("Lake Ontario", "near", 0.03)])), "Toronto")
        self.assertEqual(naming.place_name(_result("London", near=[_water("Thames", "near", 0.01, "river")])), "London")


class SearchTermTests(SimpleTestCase):
    def hit(self, name, score, kind="landmark", codes=None):
        return NS(place=_place(name, kind=kind, codes=codes), score=score)

    def test_confidence_codes_and_generic_words(self):
        pearson = self.hit("Toronto Pearson International Airport", 0.9, "airport", {"iata": "YYZ"})
        toronto = self.hit("Toronto", 0.91)
        self.assertIs(places._pick([toronto, pearson], "yyz"), pearson)  # a code is the airport, not its city
        self.assertIsNone(places._pick([self.hit("Dongola", 0.69, "locality")], "dog"))  # fuzzy and fair: no
        self.assertIsNone(places._pick([self.hit("Lake Mead National Recreation Area", 0.9, "park")], "lake"))
        self.assertIsNotNone(places._pick([self.hit("M5V", 0.36, "postal_code")], "M5V"))  # exactly its name
        self.assertIsNotNone(places._pick([self.hit("Golden Gate Bridge", 0.7)], "golden gate"))  # words in the name
        self.assertIsNone(places._pick([self.hit("Baia Mare Airport", 0.5, "airport", {"iata": "BAY"})], "bay"))
        self.assertIsNotNone(places._pick([self.hit("North Pacific Ocean", 0.26, "water")], "pacific ocean"))


# A square lake 0.2 degrees across (about 22 km north-south, 16 km east-west at 43.5 N), with a small island.
LAKE = [[[43.4, -79.6], [43.4, -79.4], [43.6, -79.4], [43.6, -79.6]],
        [[43.49, -79.51], [43.49, -79.49], [43.51, -79.49], [43.51, -79.51]]]
TERM = {"id": "lake:1", "water": {"box": [43.39, -79.61, 43.61, -79.39], "ids": ["lake:1"], "names": ["Square Lake"],
                                  "near_km": 0.3}}


def _answer(lat, lon):
    """What placewise would say of a point by LAKE: on it inside, near it within 1 km of its outer edge."""
    edge_km = min(abs(lat - 43.4), abs(lat - 43.6)) * 111.2, min(abs(lon + 79.6), abs(lon + 79.4)) * 80.6
    inside = 43.4 < lat < 43.6 and -79.6 < lon < -79.4
    lake = NS(id="lake:1", kind=NS(value="water"))
    km = min(edge_km) if inside else max(
        (43.4 - lat if lat < 43.4 else lat - 43.6 if lat > 43.6 else 0) * 111.2,
        (-79.6 - lon if lon < -79.6 else lon + 79.4 if lon > -79.4 else 0) * 80.6)
    if 43.49 < lat < 43.51 and -79.51 < lon < -79.49:  # on the island
        return NS(water=None, near=(NS(place=lake, distance_km=0.8),))
    if inside:
        return NS(water=NS(place=lake, relation=NS(value="on"), distance_km=km), near=())
    return NS(water=None, near=(NS(place=lake, distance_km=km),) if km <= 1 else ())


class WaterSearchTests(TestCase):
    def setUp(self):
        cache.clear()
        from apps.photos.models import Library, Photo
        from nilaya.users.models import User
        user = User.objects.create_user("wes", password="pw")
        album = Library.objects.create(name="Camera", owner=user, path="/w/")
        mk = lambda lat, lon, **kw: Photo.objects.create(  # noqa: E731
            owner=user, library=album, filepath=f"{lat},{lon}.jpg", orientation=1, latitude=lat, longitude=lon, **kw)
        self.boat = mk(43.55, -79.55)  # far out on the lake
        self.shore = mk(43.6020, -79.50)  # ~220 m north of the shore
        self.town = mk(43.6100, -79.50)  # ~1.1 km inland: the town behind it
        self.island = mk(43.50, -79.50)  # on the island: ~1 km from its shore, inside the lake's box
        self.ferry = mk(43.70, -79.30, location_city="Square Lake")  # outside the box, named on it: still not in it
        self.photos = Photo.objects.all()

    def search(self):
        with mock.patch.object(places.service, "rings", return_value=LAKE), \
                mock.patch.object(places.service, "lookup_many",
                                  side_effect=lambda lats, lons: [_answer(a, b) for a, b in zip(lats, lons)]) as look:
            found = set(places.ids_on_or_near_water(self.photos, TERM))
        return found, sum(len(c.args[0]) for c in look.call_args_list)

    def test_on_or_near_and_only_likely_spots_are_looked_up_once(self):
        found, looked_up = self.search()
        self.assertEqual(found, {self.boat.id, self.shore.id})
        # The boat (inside) and the shore (near the edge) go to placewise; the town, ~1.1 km inland, doesn't, and
        # nor does the island: ~1 km from every shore, inside a hole of the outline.
        self.assertEqual(looked_up, 2)
        again, looked_up = self.search()  # each spot's answer is kept
        self.assertEqual((again, looked_up), (found, 0))

    def test_a_row_named_after_the_water_is_asked_about(self):
        from apps.photos.models import Photo
        Photo.objects.filter(id=self.town.id).update(location_city="Square Lake")  # geo.naming put it on the water
        found, looked_up = self.search()
        self.assertEqual((found, looked_up), ({self.boat.id, self.shore.id}, 3))  # placewise still decides

    def test_no_outline_looks_up_everything_in_the_box(self):
        with mock.patch.object(places.service, "rings", return_value=[]), \
                mock.patch.object(places.service, "lookup_many",
                                  side_effect=lambda lats, lons: [_answer(a, b) for a, b in zip(lats, lons)]) as look:
            found = set(places.ids_on_or_near_water(self.photos, TERM))
        self.assertEqual(found, {self.boat.id, self.shore.id})
        self.assertEqual(len(look.call_args.args[0]), 4)

    def test_a_box_across_the_antimeridian(self):
        from apps.photos.models import Photo
        fiji = Photo.objects.create(owner=self.boat.owner, library=self.boat.library, filepath="fiji.jpg", orientation=1,
                                    latitude=-17.0, longitude=179.9)
        sea = NS(id="sea:1", kind=NS(value="water"))
        term = {"id": "sea:1", "water": {"box": [-60, 128, 58, -120], "ids": ["sea:1"], "near_km": 0.5}}
        with mock.patch.object(places.service, "rings", return_value=[]), \
                mock.patch.object(places.service, "lookup_many", side_effect=lambda lats, lons: [
                    NS(water=NS(place=sea, relation=NS(value="on"), distance_km=5), near=()) for _ in lats]):
            self.assertEqual(places.ids_on_or_near_water(self.photos.all(), term), [fiji.id])

    def test_placewise_down_finds_nothing(self):
        with mock.patch.object(places.service, "rings", side_effect=places.service.Unavailable("down")):
            self.assertEqual(places.ids_on_or_near_water(self.photos, TERM), [])


class ServiceCallTests(TestCase):
    """Every call that returns names asks placewise for English (0.3 answers in local languages otherwise), and
    cached answers live under service.CACHE_PREFIX."""

    def setUp(self):
        cache.clear()
        self.calls = []
        test = self

        class Client:
            def __getattr__(self, name):
                def call(*args, **kwargs):
                    test.calls.append((name, kwargs))
                    if name == "get":
                        return NS(outline=None, place=NS(id="x:1", name="X"))
                    return [] if name in ("lookup_many", "find") else NS()
                return call

        from nilaya.geo import service
        self.service = service
        patcher = mock.patch.object(service, "_client", return_value=Client())
        patcher.start()
        self.addCleanup(patcher.stop)
        self.addCleanup(cache.clear)

    def test_every_call_asks_for_english(self):
        s = self.service
        s.lookup(43.6, -79.4)
        s.lookup_many([43.6], [-79.4])
        s.find("toronto", limit=3)
        s.outline("x:1")
        s.rings("x:2")
        self.assertEqual([n for n, _ in self.calls], ["lookup", "lookup_many", "find", "get", "get"])
        for name, kwargs in self.calls:
            self.assertEqual(kwargs.get("languages"), ("en",), name)

    def test_cached_answers_use_the_prefix(self):
        self.service.outline("x:1")
        places._find("toronto")
        self.assertIsNotNone(cache.get(self.service.CACHE_PREFIX + "outline:x:1"))
        self.assertIsNone(cache.get("geo:outline:x:1"))
