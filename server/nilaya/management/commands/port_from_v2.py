"""Copy a Nilaya 2 database into this (fresh, migrated, empty) 3.0 database. See nilaya/port/.

    manage.py port_from_v2 postgresql://user:pass@host/olddb --report port-report.md
    manage.py port_from_v2 path/to/v2.sqlite3

The v2 database is only read. Everything is copied in one transaction; nothing is kept if a step fails.
"""

from pathlib import Path

from django.core.management.base import BaseCommand, CommandError
from django.db import transaction

from nilaya.port import checks, steps
from nilaya.port.core import Port, keep_times
from nilaya.port.source import Source

# The v2 schema this copy reads: the newest migration of each app in the v2-final release.
V2_FINAL = {
    "users": "0008_two_factor",
    "scheduler": "0041_calendar_kinds",
    "photos": "0042_screenshot_app_device_monitors",
}


class Command(BaseCommand):
    help = "Copy a Nilaya 2 database (PostgreSQL URL or SQLite file) into this empty 3.0 database."

    def add_arguments(self, parser):
        parser.add_argument("source", help="the v2 database: postgresql://... or an SQLite file")
        parser.add_argument("--report", help="also write the report (Markdown) to this file")
        parser.add_argument("--dry-run", action="store_true", help="copy, report, then roll everything back")
        parser.add_argument("--keep-despite-checks", action="store_true",
                            help="keep the copy even if value checks differ (row counts must still match); every "
                                 "differing row is listed in full, to put right afterwards")

    def handle(self, source, report=None, dry_run=False, keep_despite_checks=False, **_):
        from django.contrib.auth import get_user_model
        if get_user_model().objects.exists():
            raise CommandError("This database already has accounts: the copy needs a fresh, migrated, empty one.")
        src = Source(source)
        applied = src.migrations()
        behind = {app: (applied.get(app), name) for app, name in V2_FINAL.items() if applied.get(app, "") < name}
        if behind:
            raise CommandError("The v2 database isn't at v2-final; upgrade it to the last 2.x first: "
                               + ", ".join(f"{a} at {h} (needs {n})" for a, (h, n) in behind.items()))
        port = Port(src)
        try:
            with keep_times(), transaction.atomic():
                for step in steps.STEPS:
                    self.stdout.write(f"- {step.__doc__.splitlines()[0] if step.__doc__ else step.__name__}")
                    step(port)
                port.reset_sequences()
                for step in port.after:
                    step()
                verified = checks.run(port)
                checked = all(c.ok for c in verified)
                text = port.report() + "\n\n" + checks.table(verified, every=keep_despite_checks)
                ok = port.ok and (checked or keep_despite_checks)
                if dry_run or not ok:
                    transaction.set_rollback(True)
        finally:
            src.close()
        self.stdout.write("\n" + text + "\n")
        if report:
            Path(report).write_text(f"# Nilaya 2 → 3.0 copy\n\nFrom: {src.kind}\n\n{text}\n")
        if not ok:
            raise CommandError("Some counts or checks don't match (see the report): nothing was kept.")
        if not checked:
            self.stdout.write(self.style.WARNING(
                "Kept although some checks differ (--keep-despite-checks): every differing row is listed above."
                if not dry_run else "Dry run: counts matched, some checks differ (listed above), nothing kept."))
            return
        self.stdout.write(self.style.SUCCESS("Copied." if not dry_run else "Dry run: everything matched, nothing kept."))
