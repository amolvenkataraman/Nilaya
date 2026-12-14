import datetime
import json

from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase
from django.utils import timezone

from nilaya.notifications.models import Notification
from nilaya.users.models import User

from apps.contacts import importers, profiles
from apps.contacts.models import Contact, DismissedDuplicate, Interaction, Relationship
from apps.contacts.reminders import run as run_reminders
from apps.contacts.vcard import parse_vcards

API = "/api/v3/contacts/"

VCF_21 = (
    "BEGIN:VCARD\r\nVERSION:2.1\r\n"
    "N;CHARSET=UTF-8;ENCODING=QUOTED-PRINTABLE:M=C3=BCller;J=C3=BCrgen;;;\r\n"
    "TEL;WORK;VOICE:+1 (416) 555-0100\r\n"
    "NOTE;ENCODING=QUOTED-PRINTABLE:Line one=0D=0ALine =\r\ntwo\r\n"
    "END:VCARD\r\n"
)
VCF_30_40 = """BEGIN:VCARD
VERSION:3.0
FN:Ada Lovelace
N:Lovelace;Ada;;;
ORG:Analytical Engines\\, Ltd;R&D
EMAIL;TYPE=INTERNET,WORK:ada@example.com
item1.URL:https://github.com/ada-l
item1.X-ABLabel:GitHub
X-SOCIALPROFILE;type=twitter:https://twitter.com/ada
CATEGORIES:math,friends
BDAY:1815-12-10
NOTE:first\\nsecond\\, still second
 folded
END:VCARD
BEGIN:VCARD
VERSION:4.0
FN:Grace Hopper
EMAIL;TYPE="home,pref":grace@example.org
BDAY:--1209
URL:https://hachyderm.io/@grace
TEL;VALUE=uri;TYPE=cell:tel:+1-555-0199
END:VCARD
"""
GOOGLE_CSV = (
    "First Name,Middle Name,Last Name,Nickname,Birthday,Notes,Labels,E-mail 1 - Label,E-mail 1 - Value,"
    "E-mail 2 - Label,E-mail 2 - Value,Phone 1 - Label,Phone 1 - Value,Organization Name,Organization Title,"
    "Website 1 - Label,Website 1 - Value\r\n"
    "Linus,,Torvalds,,1969-12-28,kernel,* myContacts ::: Friends,Work,linus@example.com,"
    "Home,LT@Example.com ::: second@example.com,Mobile,555 0101,Linux Foundation,Fellow,Profile,https://github.com/torvalds\r\n"
)
OUTLOOK_CSV = (
    "First Name,Middle Name,Last Name,Title,Suffix,E-mail Address,E-mail 2 Address,Mobile Phone,"
    "Business Phone,Company,Job Title,Birthday,Web Page,Categories\r\n"
    "Bill,,Gates,Mr.,,bill@example.com,,(416) 555-0102,,Microsoft,Co-founder,10/28/1955,https://gatesnotes.com,Tech;VIP\r\n"
)
LINKEDIN_CSV = (
    "Notes:\r\n"
    "\"When exporting your connection data, you may notice that some of the email addresses are missing.\"\r\n"
    "\r\n"
    "First Name,Last Name,URL,Email Address,Company,Position,Connected On\r\n"
    "Satya,Nadella,https://www.linkedin.com/in/satyanadella,,Microsoft,CEO,04 Nov 2026\r\n"
)


def upload(name, text):
    return SimpleUploadedFile(name, text.encode() if isinstance(text, str) else text, content_type="text/plain")


class Base(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.me = User.objects.create_user("me", password="pw")
        cls.other = User.objects.create_user("other", password="pw")

    def setUp(self):
        self.client.force_login(self.me)

    def post(self, path, body):
        return self.client.post(API + path, json.dumps(body), content_type="application/json")

    def patch(self, path, body):
        return self.client.patch(API + path, json.dumps(body), content_type="application/json")

    def make(self, **kw):
        r = self.post("", {"first_name": "Test", **kw})
        self.assertEqual(r.status_code, 201, r.content)
        return r.json()


class ParserTests(TestCase):
    def test_vcard_21_quoted_printable_charset_and_bare_types(self):
        [c] = parse_vcards(VCF_21)
        self.assertEqual((c["first_name"], c["last_name"]), ("Jürgen", "Müller"))
        self.assertEqual(c["phones"], [{"label": "work", "value": "+1 (416) 555-0100"}])
        self.assertEqual(c["notes"], "Line one\nLine two")

    def test_vcard_30_and_40_escapes_folding_labels_profiles_birthdays(self):
        ada, grace = parse_vcards(VCF_30_40)
        self.assertEqual((ada["company"], ada["department"]), ("Analytical Engines, Ltd", "R&D"))
        self.assertEqual(ada["emails"], [{"label": "work", "value": "ada@example.com"}])
        self.assertEqual(ada["notes"], "first\nsecond, still secondfolded")
        self.assertEqual(ada["birthday"], "1815-12-10")
        self.assertEqual(ada["tags"], ["math", "friends"])
        self.assertEqual(ada["profiles"], {"github": "ada-l", "twitter": "ada"})
        self.assertEqual(grace["birthday"], "--12-09")
        self.assertEqual(grace["emails"], [{"label": "home", "value": "grace@example.org"}])
        self.assertEqual(grace["phones"], [{"label": "mobile", "value": "+1-555-0199"}])
        self.assertEqual(grace["profiles"], {"mastodon": "grace@hachyderm.io"})

    def test_csv_formats_are_detected_and_mapped(self):
        g = importers.parse("contacts.csv", GOOGLE_CSV.encode())
        self.assertEqual(g.format, "google")
        [linus] = g.records
        self.assertEqual([e["value"] for e in linus["emails"]], ["linus@example.com", "LT@Example.com", "second@example.com"])
        self.assertEqual((linus["groups"], linus["profiles"], linus["birthday"]), (["Friends"], {"github": "torvalds"}, "1969-12-28"))

        o = importers.parse("outlook.csv", OUTLOOK_CSV.encode("cp1252"))
        self.assertEqual(o.format, "outlook")
        [bill] = o.records
        self.assertEqual((bill["prefix"], bill["title"], bill["birthday"], bill["tags"]), ("Mr.", "Co-founder", "1955-10-28", ["Tech", "VIP"]))
        self.assertEqual(bill["profiles"], {"website": "https://gatesnotes.com"})

        li = importers.parse("Connections.csv", LINKEDIN_CSV.encode())
        self.assertEqual(li.format, "linkedin")
        [satya] = li.records
        self.assertEqual((satya["title"], satya["profiles"]), ("CEO", {"linkedin": "in/satyanadella"}))
        self.assertIn("Connected on LinkedIn 2026-11-04", satya["how_met"])

    def test_generic_csv_guesses_and_accepts_a_mapping(self):
        text = "Full name;Mail;Employer;GH\nKen Thompson;ken@example.com;Bell Labs;kenthompson\n"
        g = importers.parse("people.csv", text.encode())
        self.assertEqual(g.format, "csv")
        self.assertEqual(g.mapping, {"Full name": "full_name", "Mail": "email", "Employer": "company", "GH": ""})
        g = importers.parse("people.csv", text.encode(), mapping={**g.mapping, "GH": "github"})
        [ken] = g.records
        self.assertEqual((ken["first_name"], ken["last_name"], ken["profiles"]), ("Ken", "Thompson", {"github": "kenthompson"}))

    def test_limits(self):
        with self.assertRaisesMessage(importers.ImportFailed, "5 MB"):
            importers.parse("big.vcf", b"x" * (importers.MAX_BYTES + 1))
        many = "BEGIN:VCARD\nFN:x\nEND:VCARD\n" * (importers.MAX_CONTACTS + 1)
        with self.assertRaisesMessage(importers.ImportFailed, "5,000"):
            importers.parse("many.vcf", many.encode())


    def test_parsing_stays_linear_in_the_input_size(self):
        import time
        spaces = "Name,Phone,Tags\r\n" + "".join(f'P{i},"1{" " * 19000}2","a{" " * 19000}b"\r\n' for i in range(5))
        fold = "\r\n ".join(["A" * 74] * 60000)  # one 4.4 MB folded NOTE
        start = time.monotonic()
        importers.parse("spaces.csv", spaces.encode())  # was ~2 s per cell (\\s*;\\s* backtracking)
        [rec] = parse_vcards(f"BEGIN:VCARD\r\nFN:X\r\nNOTE:{fold}\r\nEND:VCARD\r\n")  # was ~13 s
        self.assertLess(time.monotonic() - start, 3)
        self.assertEqual(len(rec["notes"]), 20000)


class ProfileTests(TestCase):
    def test_handles_and_urls_normalise_to_canonical_links(self):
        cases = [
            ("github", "https://github.com/Torvalds/linux", "Torvalds", "https://github.com/Torvalds"),
            ("linkedin", "linkedin.com/in/jane-doe/", "in/jane-doe", "https://www.linkedin.com/in/jane-doe"),
            ("twitter", "@jack", "jack", "https://x.com/jack"),
            ("mastodon", "https://hachyderm.io/@grace", "grace@hachyderm.io", "https://hachyderm.io/@grace"),
            ("matrix", "@neo:matrix.org", "@neo:matrix.org", "https://matrix.to/#/@neo:matrix.org"),
            ("orcid", "https://orcid.org/0000-0002-1825-0097", "0000-0002-1825-0097", "https://orcid.org/0000-0002-1825-0097"),
            ("discord", "neo", "neo", None),
            ("website", "example.com/me", "https://example.com/me", "https://example.com/me"),
        ]
        for net, raw, handle, url in cases:
            with self.subTest(net):
                self.assertEqual(profiles.normalize(net, raw), handle)
                self.assertEqual(profiles.link(net, handle), url)

    def test_rejects_unsafe_or_malformed(self):
        for net, raw in [("website", "javascript:alert(1)"), ("website", "https://user:pw@evil.com"),
                         ("github", "https://gitlab.com/x"), ("mastodon", "nobody"), ("orcid", "0000-0002-1825-0098")]:
            with self.subTest(raw), self.assertRaises(ValueError):
                profiles.normalize(net, raw)


class ApiTests(Base):
    def test_create_validates_and_normalises(self):
        c = self.make(emails=[{"label": "Work", "value": " Ada@Example.com "}],
                      profiles={"github": "github.com/ada"}, links=[{"label": "Blog", "url": "https://ada.dev"}],
                      birthday="--12-10", tags=["math"], groups=["Family"])
        self.assertEqual(c["emails"], [{"label": "work", "value": "Ada@Example.com"}])
        self.assertEqual(c["profile_links"][0]["url"], "https://github.com/ada")
        self.assertEqual((c["birthday"], c["tags"], c["groups"]), ("--12-10", ["math"], ["Family"]))
        for bad in ({"emails": [{"label": "", "value": "nope"}]}, {"links": [{"label": "x", "url": "ftp://a.b"}]},
                    {"profiles": {"github": "a b"}}, {"profiles": {"myspace": "x"}}, {"birthday": "1990-02-30"}):
            with self.subTest(bad):
                self.assertEqual(self.post("", {"first_name": "X", **bad}).status_code, 400)

    def test_contacts_are_private_to_their_owner(self):
        mine = self.make()
        self.client.force_login(self.other)
        theirs = self.make()
        self.assertEqual(self.client.get(API).json()["total"], 1)
        for r in (self.client.get(API + mine["id"]), self.patch(mine["id"], {"first_name": "Hacked"}),
                  self.client.delete(API + mine["id"]),
                  self.post(f"{theirs['id']}/relationships", {"other_id": mine["id"], "kind": "friend"}),
                  self.post("merge", {"keep_id": theirs["id"], "other_id": mine["id"], "fields": {}}),
                  self.post(f"{mine['id']}/interactions", {"kind": "call", "date": "2026-01-01", "summary": "x"})):
            self.assertEqual(r.status_code, 404)
        self.assertEqual(Contact.objects.get(id=mine["id"]).first_name, "Test")

    def test_search_and_filters(self):
        self.make(first_name="Ada", company="Engines", profiles={"github": "adal"}, tags=["math"], favorite=True)
        self.make(first_name="Bob", emails=[{"label": "", "value": "bob@corp.io"}], groups=["Work"])
        names = lambda **q: [c["name"] for c in self.client.get(API, q).json()["items"]]  # noqa: E731
        self.assertEqual(names(q="engines"), ["Ada"])
        self.assertEqual(names(q="adal"), ["Ada"])
        self.assertEqual(names(q="corp.io"), ["Bob"])
        self.assertEqual(names(tag="math"), ["Ada"])
        self.assertEqual(names(group="Work"), ["Bob"])
        self.assertEqual(names(filter="favorites"), ["Ada"])

    def test_interactions_drive_last_contacted_and_keep_in_touch(self):
        today = timezone.localdate()
        c = self.make(keep_in_touch_days=30)
        self.assertEqual(c["next_due"], str(today + datetime.timedelta(days=30)))
        old = str(today - datetime.timedelta(days=40))
        i = self.post(f"{c['id']}/interactions", {"kind": "call", "date": old, "summary": "Caught up"}).json()
        c = self.client.get(API + c["id"]).json()
        self.assertEqual((c["last_contacted"], c["overdue"]), (old, True))
        self.assertEqual([p["id"] for p in self.client.get(API, {"filter": "overdue"}).json()["items"]], [c["id"]])
        self.client.delete(f"{API}interactions/{i['id']}")
        self.assertIsNone(self.client.get(API + c["id"]).json()["last_contacted"])

    def test_relationships_are_bidirectional(self):
        a, b = self.make(first_name="Ann"), self.make(first_name="Ben")
        r = self.post(f"{a['id']}/relationships", {"other_id": b["id"], "kind": "manager"})
        self.assertEqual(r.status_code, 201)
        ben = self.client.get(API + b["id"]).json()
        self.assertEqual([(x["kind"], x["other_name"]) for x in ben["relationships"]], [("report", "Ann")])
        self.client.delete(f"{API}relationships/{r.json()['id']}")
        self.assertFalse(Relationship.objects.exists())

    def test_import_preview_then_commit_dedupes_and_records_source(self):
        self.make(first_name="Linus", emails=[{"label": "", "value": "LINUS@example.com"}])
        self.make(first_name="Other", phones=[{"label": "", "value": "+1 416 555 0102"}])
        # Linus matches by email; a second Linus row (same GitHub) merges into the first row.
        text = GOOGLE_CSV + "Linus,,Torvalds,,,,,,,,,,,,,,https://github.com/torvalds\r\nNew,,Person,,,,,,new@example.com,,,,,,,,\r\n"
        p = self.client.post(API + "import/preview", {"file": upload("g.csv", text)}).json()
        self.assertEqual((p["format"], p["total"], p["new"], p["updated"], p["duplicates"], p["possible"]),
                         ("google", 3, 1, 1, 1, 0))
        self.assertEqual(Contact.objects.count(), 2)
        r = self.client.post(API + "import/commit", {"file": upload("g.csv", text)}).json()
        self.assertEqual((r["created"], r["updated"]), (1, 1))
        linus = Contact.objects.get(first_name="Linus")
        self.assertEqual(linus.profiles, {"github": "torvalds"})
        self.assertIn("google", linus.sources)
        many = "Name,E-mail 1 - Value," + ",".join(f"Custom Field {i} - Label,Custom Field {i} - Value" for i in range(1, 51))
        many += "\r\nMany,many@example.com," + ",".join(f"k{i},v{i}" for i in range(1, 51)) + "\r\n"
        for _ in range(2):  # re-importing used to cut the 50 imported custom fields to 20
            self.client.post(API + "import/commit", {"file": upload("m.csv", many)})
            self.assertEqual(len(Contact.objects.get(first_name="Many").custom_fields), 50)
        # Bill's number is Other's: a different name makes that a possible duplicate; ticked, skip leaves it.
        [bill] = self.client.post(API + "import/preview", {"file": upload("o.csv", OUTLOOK_CSV)}).json()["sample"]
        self.assertEqual((bill["status"], bill["match"]), ("possible", "Other"))
        r = self.client.post(API + "import/commit", {"file": upload("o.csv", OUTLOOK_CSV), "mode": "skip",
                                                     "accept": str(bill["id"])}).json()
        self.assertEqual((r["created"], r["duplicates"]), (0, 1))
        self.assertEqual(self.client.post(API + "import/preview", {"file": upload("x.vcf", b"\x00\xff garbage")}).status_code, 400)

    def test_export_roundtrips_and_neutralises_csv_formulas(self):
        a = self.make(first_name="Ada", last_name="Lovelace", company="=HYPERLINK(1)", birthday="--12-10",
                      emails=[{"label": "work", "value": "ada@example.com"}], profiles={"github": "ada", "discord": "ada_dev"},
                      tags=["math"])
        self.make(first_name="Skip")
        vcf = self.client.get(API + "export", {"format": "vcf", "ids": a["id"]}).content.decode()
        [back] = parse_vcards(vcf)
        self.assertEqual((back["first_name"], back["birthday"], back["profiles"], back["tags"]),
                         ("Ada", "--12-10", {"github": "ada", "discord": "ada_dev"}, ["math"]))
        csv_text = self.client.get(API + "export", {"format": "csv"}).content.decode()
        self.assertIn("'=HYPERLINK(1)", csv_text)
        self.assertEqual(importers.parse("e.csv", csv_text.encode()).format, "google")

    def test_duplicates_and_merge(self):
        a = self.make(first_name="Ada", emails=[{"label": "", "value": "ada@x.io"}], notes="A")
        b = self.make(first_name="Ada L", emails=[{"label": "", "value": "ADA@x.io"}, {"label": "", "value": "b@x.io"}], notes="B")
        self.make(first_name="Unrelated")
        self.post(f"{b['id']}/interactions", {"kind": "email", "date": "2026-01-02", "summary": "hi"})
        [pair] = self.client.get(API + "duplicates").json()
        self.assertEqual({pair["a"]["id"], pair["b"]["id"]}, {a["id"], b["id"]})
        r = self.post("merge", {"keep_id": a["id"], "other_id": b["id"], "fields": {"first_name": "other"}}).json()
        self.assertEqual((r["first_name"], r["notes"]), ("Ada L", "A\n\nB"))  # both notes kept
        self.assertEqual([e["value"] for e in r["emails"]], ["ada@x.io", "b@x.io"])
        self.assertFalse(Contact.objects.filter(id=b["id"]).exists())
        self.assertEqual(Interaction.objects.get().contact_id.hex, a["id"].replace("-", ""))
        self.assertEqual(self.client.get(API + "duplicates").json(), [])

    def test_deletes_and_merges_tell_other_apps(self):
        from nilaya.sdk.signals import contact_deleted, contacts_merged
        heard = []

        def deleted(sender, owner, ids, **kw):
            heard.append(("deleted", sender, owner, sorted(str(i) for i in ids)))

        def merged(sender, owner, ids, into, **kw):
            heard.append(("merged", sender, owner, [str(i) for i in ids], str(into)))

        contact_deleted.connect(deleted)
        contacts_merged.connect(merged)
        self.addCleanup(contact_deleted.disconnect, deleted)
        self.addCleanup(contacts_merged.disconnect, merged)
        a, b, c, d = (self.make(first_name=n) for n in ("Ann", "Bo", "Cy", "Di"))
        self.assertEqual(self.client.delete(API + a["id"]).status_code, 204)
        self.assertEqual(self.post("bulk-delete", {"ids": [b["id"], c["id"]]}).status_code, 204)
        self.post("merge", {"keep_id": d["id"], "other_id": self.make(first_name="Di")["id"], "fields": {}})
        self.assertEqual(heard[:2], [("deleted", Contact, self.me, [a["id"]]),
                                     ("deleted", Contact, self.me, sorted([b["id"], c["id"]]))])
        self.assertEqual(heard[2][:3], ("merged", Contact, self.me))
        self.assertEqual(heard[2][4], d["id"])
        self.assertEqual(self.post("bulk-delete", {"ids": [a["id"]]}).status_code, 204)  # already gone: no signal
        self.assertEqual(len(heard), 3)

    def test_dismissed_duplicates_stay_dismissed_for_their_owner_only(self):
        a = self.make(first_name="Ada", last_name="King")
        b = self.make(first_name="Ada", last_name="King")
        self.assertEqual(len(self.client.get(API + "duplicates").json()), 1)
        self.assertEqual(self.post("duplicates/dismiss", {"a_id": b["id"], "b_id": a["id"]}).status_code, 204)
        self.assertEqual(self.client.get(API + "duplicates").json(), [])
        pair = DismissedDuplicate.objects.get()
        self.assertLess(str(pair.a_id), str(pair.b_id))
        self.client.force_login(self.other)  # someone else can't dismiss (or see) my contacts
        self.assertEqual(self.post("duplicates/dismiss", {"a_id": a["id"], "b_id": b["id"]}).status_code, 404)

    def test_a_tag_cant_be_renamed_to_blank(self):
        self.make(tags=["friends"])
        [tag] = self.client.get(API + "tags").json()
        self.assertEqual(self.patch(f"tags/{tag['id']}", {"name": "   "}).status_code, 400)
        self.assertEqual(self.client.get(API + "tags").json()[0]["name"], "friends")

    def test_duplicates_rank_without_a_query_per_person(self):
        from apps.contacts.service import duplicates
        for i in range(4):
            for name in ("Ann", "Anne"):
                Contact.objects.create(owner=self.me, first_name=name, middle_name="Q", emails=[{"label": "", "value": f"a{i}@x.io"}])
        with self.assertNumQueries(2):  # the people, the dismissed pairs
            self.assertEqual(len(duplicates(self.me)), 4)

    def test_merge_keeps_calendar_attendance(self):
        from apps.calendar.models import Calendar, Event, EventAttendee
        a, b = Contact.objects.create(owner=self.me, first_name="Ada"), Contact.objects.create(owner=self.me, first_name="Ada L")
        cal = Calendar.objects.create(name="Mine", owner=self.me)
        at = timezone.now()
        lunch, talk = (Event.objects.create(calendar=cal, name=n, startdate=at, enddate=at) for n in ("Lunch", "Talk"))
        EventAttendee.objects.create(event=lunch, contact=b, rsvp="accepted")
        EventAttendee.objects.create(event=talk, contact=a)
        EventAttendee.objects.create(event=talk, contact=b)
        self.post("merge", {"keep_id": str(a.id), "other_id": str(b.id), "fields": {}})
        self.assertEqual(sorted((x.event.name, x.contact_id == a.id) for x in EventAttendee.objects.select_related("event")),
                         [("Lunch", True), ("Talk", True)])  # moved, and one row per event



class ImportMatchingTests(Base):
    """Shared keys link people only when their names agree (contacts.matching)."""

    def preview(self, rows):
        r = self.client.post(API + "import/preview", {"file": upload("p.csv", "Name,Email,Phone\n" + rows)})
        return {x["name"]: x for x in r.json()["sample"]}

    def commit(self, rows, accept=""):
        r = self.client.post(API + "import/commit", {"file": upload("p.csv", "Name,Email,Phone\n" + rows), "accept": accept})
        self.assertEqual(r.status_code, 200, r.content)
        return r.json()

    def test_a_household_phone_matches_only_the_same_name(self):
        alice = self.make(first_name="Alice", last_name="Smith", phones=[{"label": "home", "value": "416 555 0100"}])
        rows = self.preview("Alice Smith,,4165550100\nBob Smith,,(416) 555-0100\nSmith,,416-555-0100\n")
        self.assertEqual((rows["Alice Smith"]["status"], rows["Alice Smith"]["match"]), ("duplicate", "Alice Smith"))
        self.assertEqual(rows["Bob Smith"]["status"], "new")  # the file gives the number to two people: shared
        self.assertEqual(rows["Smith"]["status"], "new")  # agrees with both, so it can't pick
        # On its own (not shared in the file), a phone with a different name is only a possible duplicate.
        bob = self.preview("Bob Smith,,416 555 0100\n")["Bob Smith"]
        self.assertEqual((bob["status"], bob["match"], bob["reason"]), ("possible", "Alice Smith", "Same phone, different name"))
        self.commit("Bob Smith,,416 555 0100\n")
        self.assertEqual(Contact.objects.count(), 2)
        self.assertEqual(Contact.objects.get(id=alice["id"]).first_name, "Alice")

    def test_initials_and_nameless_rows(self):
        self.make(first_name="Jane", last_name="Doe", emails=[{"label": "", "value": "jane@x.io"}])
        self.assertEqual(self.preview("J. Doe,jane@x.io,\n")["J. Doe"]["status"], "duplicate")  # an initial agrees
        roe = self.preview("J Roe,JANE@x.io,\n")["J Roe"]
        self.assertEqual((roe["status"], roe["reason"]), ("possible", "Same email, different name"))
        nameless = self.preview(",jane@x.io,555 0199\n")["jane@x.io"]
        self.assertEqual((nameless["status"], nameless["match"]), ("update", "Jane Doe"))  # no name agrees with anyone
        # In one file, J Doe and J Roe disagree, so jane@x.io is shared and matches only the same name.
        rows = self.preview("J Doe,jane@x.io,\nJ Roe,jane@x.io,\nJane Doe,jane@x.io,\n")
        self.assertEqual([rows[n]["status"] for n in ("J Doe", "J Roe", "Jane Doe")], ["new", "new", "duplicate"])
        self.make(first_name="Pat", last_name="Lee", phones=[{"label": "", "value": "416 555 0111"}])
        rows = self.preview("Pat,,416 555 0111\nPat Lee,,416 555 0111\n")
        self.assertEqual(rows["Pat"]["status"], "possible")  # a phone with agreeing names is still only possible
        self.assertEqual(rows["Pat Lee"]["status"], "duplicate")  # ...but the same name makes it sure

    def test_rows_in_the_file_merge_only_on_a_sure_match(self):
        # The family email is shared (Tom and Ann), so the nameless row can't join either; A Lee joins Ann on her own email.
        r = self.commit("Tom Lee,fam@x.io,\nAnn Lee,fam@x.io,\n,fam@x.io,\nAnn Lee,ann@x.io,\nA Lee,ann@x.io,\n")
        self.assertEqual((r["created"], r["duplicates"]), (4, 1))
        self.assertEqual(Contact.objects.filter(first_name="Ann").count(), 2)

    def test_ticking_a_possible_duplicate_merges_it(self):
        bob = self.make(first_name="Robert", last_name="Smith", emails=[{"label": "", "value": "bob@x.io"}])
        rows = self.preview("Bobby Smith,bob@x.io,416 555 0133\nNew Person,new@x.io,\n")
        self.assertEqual((rows["Bobby Smith"]["status"], rows["Bobby Smith"]["if_accepted"]), ("possible", "update"))
        r = self.commit("Bobby Smith,bob@x.io,416 555 0133\nNew Person,new@x.io,\n", accept=str(rows["Bobby Smith"]["id"]))
        self.assertEqual((r["created"], r["updated"]), (1, 1))
        self.assertEqual(Contact.objects.get(id=bob["id"]).phones, [{"label": "", "value": "416 555 0133"}])
        self.assertEqual(self.client.post(API + "import/commit", {"file": upload("p.csv", "Name\nX\n"), "accept": "1,x"}).status_code, 400)

    def test_a_ticked_row_keeps_its_id_when_the_address_book_changes_before_the_commit(self):
        bob = self.make(first_name="Robert", last_name="Smith", emails=[{"label": "", "value": "bob@x.io"}])
        rows = "J Doe,jd@x.io,\nJane Doe,jd@x.io,\nBobby Smith,bob@x.io,416 555 0133\n"
        preview = self.preview(rows)
        self.assertEqual(preview["Bobby Smith"]["id"], 2)  # its record's place in the file, though J and Jane merged
        # Now two people whose names disagree share jd@x.io, so in the commit J Doe and Jane Doe stay apart.
        self.make(first_name="Jim", last_name="Doe", emails=[{"label": "", "value": "jd@x.io"}])
        self.make(first_name="Kim", last_name="Roe", emails=[{"label": "", "value": "jd@x.io"}])
        r = self.commit(rows, accept=str(preview["Bobby Smith"]["id"]))
        self.assertEqual((r["created"], r["updated"]), (2, 1))
        self.assertEqual(Contact.objects.get(id=bob["id"]).phones, [{"label": "", "value": "416 555 0133"}])

    def test_a_ticked_possible_duplicate_with_nothing_new_is_a_duplicate(self):
        self.make(first_name="Robert", last_name="Smith", emails=[{"label": "", "value": "bob@x.io"}])
        bobby = self.preview("Bobby Smith,bob@x.io,\n")["Bobby Smith"]
        self.assertEqual((bobby["status"], bobby["if_accepted"]), ("possible", "duplicate"))  # the import button skips it
        r = self.commit("Bobby Smith,bob@x.io,\n", accept=str(bobby["id"]))
        self.assertEqual((r["created"], r["updated"], r["duplicates"]), (0, 0, 1))

    def test_a_reimport_with_a_changed_custom_value_appends_it(self):
        def commit(child):
            text = f"Name,E-mail 1 - Value,Custom Field 1 - Label,Custom Field 1 - Value\r\nAnn Lee,ann@x.io,Child,{child}\r\n"
            return self.client.post(API + "import/commit", {"file": upload("g.csv", text)}).json()

        self.assertEqual(commit("Tom")["created"], 1)
        self.assertEqual(commit("Sue")["updated"], 1)  # a second child, not a changed one
        self.assertEqual(commit("Tom")["duplicates"], 1)
        self.assertEqual(Contact.objects.get().custom_fields, [{"key": "Child", "value": "Tom"}, {"key": "Child", "value": "Sue"}])

    def test_merging_keeps_custom_fields_with_the_same_key(self):
        a = self.make(first_name="Ann", custom_fields=[{"key": "Child", "value": "Tom"}])
        b = self.make(first_name="Ann", custom_fields=[{"key": "Child", "value": "Sue"}, {"key": "Child", "value": "Tom"}])
        r = self.post("merge", {"keep_id": a["id"], "other_id": b["id"], "fields": {}}).json()
        self.assertEqual([c["value"] for c in r["custom_fields"]], ["Tom", "Sue"])

class ReminderTests(Base):
    def test_birthdays_and_keep_in_touch_notify_once(self):
        today = datetime.date(2026, 11, 4)
        tomorrow = today + datetime.timedelta(days=1)
        Contact.objects.create(owner=self.me, first_name="Bday", birthday_month=tomorrow.month, birthday_day=tomorrow.day,
                              birthday_year=1990)
        for i in range(2):
            p = Contact(owner=self.me, first_name=f"Late{i}", keep_in_touch_days=7, last_contacted=today - datetime.timedelta(days=30))
            p.save()
        Contact.objects.create(owner=self.other, first_name="NotMine", birthday_month=tomorrow.month, birthday_day=tomorrow.day)
        run_reminders(today=today)
        run_reminders(today=today)
        titles = sorted(Notification.objects.filter(user=self.me).values_list("title", flat=True))
        self.assertEqual(titles, ["Bday turns 36 tomorrow", "Catch up with Late0", "Catch up with Late1"])
        for i in range(4):  # a batch of newly-overdue people becomes one digest
            Contact(owner=self.me, first_name=f"Batch{i}", keep_in_touch_days=1, last_contacted=today - datetime.timedelta(days=9)).save()
        run_reminders(today=today)
        self.assertEqual(Notification.objects.filter(user=self.me, title="4 people to catch up with").count(), 1)


class BirthdaysTests(TestCase):
    def test_birthdays_in_range_with_age_and_leap_day(self):
        user = User.objects.create_user("bday", password="pw")
        Contact.objects.create(owner=user, first_name="Ada", birthday_year=1990, birthday_month=3, birthday_day=10)
        Contact.objects.create(owner=user, first_name="Leap", birthday_month=2, birthday_day=29)
        Contact.objects.create(owner=User.objects.create_user("other", password="pw"), first_name="Nope",
                              birthday_month=3, birthday_day=10)
        self.client.force_login(user)
        r = self.client.get("/api/v3/contacts/birthdays?start=2027-02-01&end=2027-03-31").json()
        self.assertEqual([(b["name"], b["date"], b["age"]) for b in r],
                         [("Leap", "2027-02-28", None), ("Ada", "2027-03-10", 37)])
