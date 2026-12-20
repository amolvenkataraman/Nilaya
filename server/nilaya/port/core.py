"""One copy run: the v2 source, id maps, batched saves and the count report."""

import contextlib
import itertools
from collections import defaultdict
from dataclasses import dataclass, field

from django.apps import apps as django_apps
from django.core.management.color import no_style
from django.db import connection, models
from django.utils import timezone

from nilaya.sdk.ids import uuid7

from . import source as conv


def _batches(items, size):
    """Lists of up to `size` items from any iterable (itertools.batched needs Python 3.12; servers run 3.11)."""
    it = iter(items)
    while chunk := list(itertools.islice(it, size)):
        yield chunk


@dataclass
class Line:
    v2: str              # v2 table(s)
    v2_rows: int
    v3: str              # 3.0 model
    v3_rows: int
    expected: int        # rows 3.0 should have
    note: str = ""

    @property
    def ok(self):
        return self.v3_rows == self.expected


@dataclass
class Port:
    src: object
    ids: dict = field(default_factory=lambda: defaultdict(dict))  # "<v2 table>" -> {v2 id: 3.0 id}
    lines: list = field(default_factory=list)
    warnings: list = field(default_factory=list)
    models: list = field(default_factory=list)
    started: object = field(default_factory=timezone.now)
    after: list = field(default_factory=list)  # run once everything is copied (e.g. refresh the photo views)

    def rows(self, table, order="id"):
        return self.src.rows(table, order)

    def save(self, model, objs, *, v2, expected=None, note=""):
        """Save 3.0 rows (any iterable of unsaved instances) in batches and add a line to the report.
        `v2` names the table(s) they came from; `expected` defaults to that table's row count."""
        tables = v2 if isinstance(v2, (list, tuple)) else [v2]
        before = model._base_manager.count()
        for chunk in _batches(objs, 1000):
            model._base_manager.bulk_create(chunk)
        made = model._base_manager.count() - before
        v2_rows = sum(self.src.count(t) for t in tables)
        self.lines.append(Line(", ".join(tables), v2_rows, model._meta.label, made,
                               v2_rows if expected is None else expected, note))
        self.models.append(model)
        return made

    def copy(self, model, table, *, rename=None, maps=None, values=None, new_ids=False, where=None, expected=None,
             note=""):
        """Copy one v2 table into `model`, column by column, converting each value for its 3.0 field's type.

        rename: {3.0 attname: v2 column} where the name changed ("owner_id": "user_id").
        maps:   {3.0 attname: v2 table} for references to rows whose ids changed (recorded by new_ids).
        values: {3.0 attname: value or function(row)} computed values; they win over columns.
        new_ids: the v2 integer id becomes a new UUID (recorded in self.ids[table]).
        where:  function(row) -> bool, to leave rows out (give `expected`).
        Columns 3.0 doesn't have are dropped; 3.0 fields v2 didn't have get their defaults."""
        rename, maps, values = rename or {}, maps or {}, values or {}
        fields = [f for f in model._meta.concrete_fields]
        pk = model._meta.pk.attname

        def build(row):
            data = {}
            for f in fields:
                name = f.attname
                if name in values:
                    v = values[name]
                    data[name] = v(row) if callable(v) else v
                    continue
                if name == pk and new_ids:
                    data[name] = self.ids[table].setdefault(row["id"], uuid7())
                    continue
                column = rename.get(name, name)
                if column not in row:
                    if isinstance(f, models.DateTimeField) and not f.null and not f.has_default():
                        data[name] = self.started  # an auto_now time v2 didn't have
                        filled.add(name)
                    continue
                v = row[column]
                if name in maps and v is not None:
                    v = self.ids[maps[name]].get(v)
                    if v is None:
                        self.warn(f"{table}.{column}: a reference to a missing {maps[name]} row was cleared")
                data[name] = convert(f, v)
            return model(**data)

        filled = set()
        rows = (build(r) for r in self.rows(table) if where is None or where(r))
        made = self.save(model, rows, v2=table, expected=expected, note=note)
        if filled and made:
            self.lines[-1].note = "; ".join(filter(None, [note, f"no v2 {', '.join(sorted(filled))}: the copy's time"]))
        return made

    def warn(self, text):
        self.warnings.append(text)

    def reset_sequences(self):
        """Integer ids were copied as they were: start each table's next id after the largest."""
        sql = connection.ops.sequence_reset_sql(no_style(), list(dict.fromkeys(self.models)))
        with connection.cursor() as cur:
            for statement in sql:
                cur.execute(statement)

    def report(self):
        out = ["| v2 | rows | 3.0 | rows | ok | note |", "|---|---:|---|---:|:-:|---|"]
        for l in self.lines:
            mark = "yes" if l.ok else f"**no** (expected {l.expected})"
            out.append(f"| {l.v2} | {l.v2_rows} | {l.v3} | {l.v3_rows} | {mark} | {l.note} |")
        if self.warnings:
            out += ["", "Warnings:", ""] + [f"- {w}" for w in self.warnings]
        return "\n".join(out)

    @property
    def ok(self):
        return all(l.ok for l in self.lines)


def convert(f, v):
    """A stored v2 value for 3.0 field `f`."""
    kind = f.get_internal_type()
    if isinstance(f, models.ForeignKey):
        f = f.target_field
        kind = f.get_internal_type()
    if kind == "UUIDField":
        return conv.uid(v)
    if kind == "DateTimeField":
        return conv.when(v)
    if kind == "DateField":
        return conv.day(v)
    if kind == "TimeField":
        return conv.clock(v)
    if kind == "JSONField":
        return conv.js(v, f.get_default() if v is None and not f.null else None)
    if kind == "BooleanField":
        return conv.flag(v)
    if kind == "BinaryField":
        return conv.blob(v)
    if kind == "DecimalField":
        return conv.dec(v)
    if f.name == "colour":
        return conv.colour(v)
    if kind in ("CharField", "TextField", "EmailField", "URLField", "SlugField") and not f.null:
        return conv.text(v)
    return v


@contextlib.contextmanager
def keep_times():
    """Copied rows keep their times: auto_now / auto_now_add would stamp them with now."""
    changed = []
    for model in django_apps.get_models():
        for f in model._meta.concrete_fields:
            if getattr(f, "auto_now", False) or getattr(f, "auto_now_add", False):
                changed.append((f, f.auto_now, f.auto_now_add))
                f.auto_now = f.auto_now_add = False
    try:
        yield
    finally:
        for f, now, add in changed:
            f.auto_now, f.auto_now_add = now, add
