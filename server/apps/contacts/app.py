"""Contacts plugs into the platform here (manifest: [server] register = "apps.contacts.app:register", docs/APPS.md)."""

from .service import ContactsService

INTRO = """A private personal CRM: each user's contacts are visible only to them.

- **Contact** (separate from site accounts; `username` optionally links one as `account`). Names, company/title,
  labelled multi-values (`emails`, `phones`, `addresses`), `links`, `custom_fields` (key/value), `tags`
  and `groups` (both plain name lists), `favorite`, `how_met`, `notes` (plain text).
- **Birthday** is `YYYY-MM-DD`, or `--MM-DD` when the year is unknown. `anniversary_on` is a full date.
- **Profiles** are `{network: handle}`. Send a handle, `@handle` or a profile URL; it's stored as the canonical
  handle and `profile_links` gives the URL we build ourselves (website/blog store a full http(s) URL).
  `GET meta` lists the networks: GitHub, GitLab, LinkedIn (`in/slug`), Stack Overflow, Hacker News, X,
  Mastodon (`user@instance`), Bluesky, dev.to, Kaggle, LeetCode, ORCID, Google Scholar, Discord, Telegram,
  Signal, Matrix (`@user:server`) and more. Invalid values return 400.
- **Interactions** (call, meeting, message, email, note) have a date and summary; the latest date is the
  person's `last_contacted`.
- **Keep in touch:** set `keep_in_touch_days`; `next_due` = last contact (or the day it was turned on) + N days,
  and `overdue` is true once that date arrives. Daily reminders cover overdue people and birthdays.
- **Relationships** are stored in both directions: `POST {id}/relationships {other_id, kind: "manager"}` means
  *other is this person's manager*, and the other person gets the inverse (`report`).
- **Import** (multipart `file`, max 5 MB / 5,000 contacts): vCard 2.1/3.0/4.0, Google Contacts CSV, Outlook CSV,
  LinkedIn `Connections.csv`, or any CSV with a `mapping` (JSON `{column: field}`). The format is detected.
  `import/preview` returns new/updated/duplicate/possible counts without writing; `import/commit` imports the
  same file. Matches on email, GitHub, GitLab or LinkedIn when the names agree (same last name, same first name
  or initial): `mode=merge` fills in blanks, `mode=skip` leaves them. A phone match, or a match whose names
  disagree, is only a `possible` duplicate: it imports as a new contact unless its row `id` is in `accept`
  (comma-separated). A key the file gives to people with different names (a home phone) matches no one else.
- **Export:** `export?format=vcf` (vCard 4.0) or `format=csv` (Google Contacts layout), all or `ids=a,b`.
- **Duplicates:** `GET duplicates` suggests pairs; `POST merge {keep_id, other_id, fields}` where `fields` maps a
  field name (or `profile:<network>`) to `keep` or `other`. Lists, tags, interactions and relationships combine."""


def register(ctx):
    ctx.service("contacts", ContactsService())
    ctx.guide(INTRO)
