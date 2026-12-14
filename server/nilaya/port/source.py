"""The v2 database, opened read-only, and the converters from its stored values.

SQLite (local copies, tests) stores datetimes as UTC text, UUIDs as 32 hex digits and JSON as text; PostgreSQL
gives Python values (except IP addresses, read as text like SQLite's). Every converter takes either and returns
the Python value, or None for NULL.
"""

import datetime as dt
import decimal
import json
import sqlite3
import uuid
from pathlib import Path

UTC = dt.timezone.utc
BATCH = 2000


class Source:
    def __init__(self, where):
        self.where = str(where)
        if self.where.startswith(("postgres://", "postgresql://")):
            import psycopg
            from psycopg.rows import dict_row
            from psycopg.types.string import TextLoader
            self.kind = "postgres"
            self.conn = psycopg.connect(self.where, row_factory=dict_row)
            self.conn.read_only = True
            # IP addresses as text, as SQLite gives them: Django's GenericIPAddressField can't save ipaddress objects.
            for name in ("inet", "cidr"):
                self.conn.adapters.register_loader(name, TextLoader)
        else:
            path = Path(self.where).resolve()
            if not path.is_file():
                raise FileNotFoundError(f"No v2 database at {path}")
            self.kind = "sqlite"
            self.conn = sqlite3.connect(f"file:{path}?mode=ro", uri=True)
            self.conn.row_factory = sqlite3.Row
        self._tables = None
        self._columns = {}

    @property
    def tables(self):
        if self._tables is None:
            if self.kind == "sqlite":
                q = "select name from sqlite_master where type = 'table'"
            else:
                q = "select table_name as name from information_schema.tables where table_schema = 'public'"
            self._tables = {self._get(r, "name") for r in self._execute(q)}
        return self._tables

    def has(self, table):
        return table in self.tables

    def count(self, table):
        if not self.has(table):
            return 0
        row = next(iter(self._execute(f'select count(*) as n from "{table}"')))
        return self._get(row, "n")

    def columns(self, table):
        if table not in self._columns:
            if self.kind == "sqlite":
                self._columns[table] = [r[1] for r in self.conn.execute(f'pragma table_info("{table}")')]
            else:
                with self.conn.cursor() as cur:
                    cur.execute(f'select * from "{table}" limit 0')
                    self._columns[table] = [d.name for d in cur.description]
        return self._columns[table]

    def rows(self, table, order="id"):
        """Every row of a v2 table as a dict, in batches (a missing table has none), ordered by `order` when the
        table has that column (join tables and one-to-one rows may have no id)."""
        if not self.has(table):
            return
        order = order if order in self.columns(table) else None
        sql = f'select * from "{table}"' + (f' order by "{order}"' if order else "")
        if self.kind == "postgres":
            with self.conn.cursor(name=f"port_{table}") as cur:
                cur.itersize = BATCH
                cur.execute(sql)
                yield from cur
        else:
            cur = self.conn.execute(sql)
            while chunk := cur.fetchmany(BATCH):
                for r in chunk:
                    yield dict(r)

    def migrations(self):
        """The newest applied migration of each v2 app."""
        out = {}
        for r in self._execute("select app, name from django_migrations"):
            app, name = self._get(r, "app"), self._get(r, "name")
            out[app] = max(out.get(app, ""), name)
        return out

    def _execute(self, sql):
        if self.kind == "postgres":
            with self.conn.cursor() as cur:
                cur.execute(sql)
                return cur.fetchall()
        return self.conn.execute(sql).fetchall()

    @staticmethod
    def _get(row, key):
        return row[key]

    def close(self):
        self.conn.close()


# ---- converters


def uid(v):
    if v is None or v == "":
        return None
    return v if isinstance(v, uuid.UUID) else uuid.UUID(str(v))


def when(v):
    """A datetime, aware (SQLite's text and naive values are UTC)."""
    if v is None or v == "":
        return None
    if isinstance(v, str):
        v = dt.datetime.fromisoformat(v)
    if isinstance(v, dt.datetime) and v.tzinfo is None:
        v = v.replace(tzinfo=UTC)
    return v


def day(v):
    if v is None or v == "":
        return None
    if isinstance(v, dt.datetime):
        return v.date()
    return v if isinstance(v, dt.date) else dt.date.fromisoformat(str(v)[:10])


def clock(v):
    if v is None or v == "":
        return None
    return v if isinstance(v, dt.time) else dt.time.fromisoformat(str(v))


def js(v, default=None):
    """A JSON column: SQLite gives text, PostgreSQL the value."""
    if v is None:
        return default
    if isinstance(v, (str, bytes)):
        try:
            return json.loads(v)
        except ValueError:
            return default
    return v


def dec(v):
    if v is None or v == "":
        return None
    return v if isinstance(v, decimal.Decimal) else decimal.Decimal(str(v))


def blob(v):
    return None if v is None else bytes(v)


def flag(v):
    return bool(v) if v is not None else False


def text(v):
    """A text column 3.0 keeps non-null: NULL becomes ''."""
    return "" if v is None else str(v)


def colour(v):
    """3.0 colours: lowercase #rrggbb, or '' for none (v2 used NULL and '')."""
    return (v or "").strip().lower()
