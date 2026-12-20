"""Nilaya 3.0, phase B: rebuild every app's migrations from its models (a fresh database; v2's history is gone).

    python3 tools/v3_migrations.py

Deletes each app's migration files, runs makemigrations, then adds what makemigrations can't write:
the GIN index on photos' ai_index_info (PostgreSQL only) and the photo views from apps/photos/sql/.
Re-run it whenever a model changes during phase B; at the end the result is committed as 3.0's 0001s.
"""

import os
import re
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SERVER = ROOT / "server"
PY = str(ROOT / ".venv" / "bin" / "python")
VIEWS = '''"""The photo views: per-spot counts for the heat map and per-day counts (apps/photos/sql/). Materialized views on
PostgreSQL (refreshed by apps.photos.models.refresh_photo_matviews), plain views on SQLite (the local test instance).
Written by hand; tools/v3_migrations.py keeps it after the generated migrations."""

from pathlib import Path

from django.conf import settings
from django.db import migrations

SQL = Path(__file__).resolve().parent.parent / "sql"
VIEWS = ("location_cache", "daily")


def create(apps, schema_editor):
    vendor = "postgres" if schema_editor.connection.vendor == "postgresql" else "sqlite"
    for view in VIEWS:
        schema_editor.execute((SQL / f"{view}.{vendor}.sql").read_text().replace("{time_zone}", settings.TIME_ZONE))


def drop(apps, schema_editor):
    kind = "MATERIALIZED VIEW" if schema_editor.connection.vendor == "postgresql" else "VIEW"
    for view in VIEWS:
        schema_editor.execute(f"DROP {kind} IF EXISTS photos_photo_{view}")


class Migration(migrations.Migration):

    dependencies = [("photos", "__LAST__")]

    operations = [migrations.RunPython(create, drop)]
'''


def migration_dirs():
    for base in (SERVER / "apps", SERVER / "nilaya"):
        for d in sorted(base.glob("*/migrations")):
            yield d


def main():
    for d in migration_dirs():
        for f in d.glob("*.py"):
            if f.name != "__init__.py":
                f.unlink()
    env = {**os.environ, "NILAYA_CONFIG": str(ROOT / "localdev" / "nilaya.dev.toml")}
    # The platform's apps first, one at a time, so each app's 0001 can point at them (fewer split 0002s).
    for label in ("users", "apikeys", "notifications", "feeds", "analytics", "maintenance", "places", "contacts"):
        subprocess.run([PY, "manage.py", "makemigrations", label, "-v0"], cwd=SERVER, env=env, check=True)
    subprocess.run([PY, "manage.py", "makemigrations", "-v0"], cwd=SERVER, env=env, check=True)

    photos = SERVER / "apps" / "photos" / "migrations"
    generated = sorted(p for p in photos.glob("0*.py"))
    # The GIN index: out of CreateModel (SQLite can't build it), into a PostgresOnly(AddIndex) of its own.
    gin = re.compile(r"\s*django\.contrib\.postgres\.indexes\.GinIndex\(fields=\['ai_index_info'\], name='idx_objects_gin'\),?")
    for path in generated:
        text = path.read_text()
        if "idx_objects_gin" not in text:
            continue
        op = re.compile(r"\n\s*migrations\.AddIndex\(\s*model_name='photo',\s*index=django\.contrib\.postgres\.indexes\."
                        r"GinIndex\(fields=\['ai_index_info'\], name='idx_objects_gin'\),\s*\),")
        text = op.sub("", text, count=1) if op.search(text) else gin.sub("", text, count=1)
        text = text.replace("from django.db import migrations, models\n",
                            "from django.db import migrations, models\n\nfrom nilaya.db_compat import PostgresOnly\n", 1)
        text = text.rstrip().removesuffix("]").rstrip() + (
            "\n        PostgresOnly(migrations.AddIndex(\n            model_name='photo',\n"
            "            index=django.contrib.postgres.indexes.GinIndex(fields=['ai_index_info'], name='idx_objects_gin'),\n"
            "        )),\n    ]\n")
        if "import django.contrib.postgres.indexes" not in text:
            text = "import django.contrib.postgres.indexes\n" + text
        path.write_text(text)
    last = generated[-1].stem
    n = int(last[:4]) + 1
    (photos / f"{n:04d}_views.py").write_text(VIEWS.replace("__LAST__", last))
    print("Migrations rebuilt:", sum(1 for d in migration_dirs() for _ in d.glob("0*.py")), "files")


if __name__ == "__main__":
    sys.exit(main())
