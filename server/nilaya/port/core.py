"""One copy run: the v2 source, id maps, batched saves and the count report."""

import itertools
from collections import defaultdict
from dataclasses import dataclass, field

from django.core.management.color import no_style
from django.db import connection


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

    def rows(self, table, order="id"):
        return self.src.rows(table, order)

    def save(self, model, objs, *, v2, expected=None, note=""):
        """Save 3.0 rows (any iterable of unsaved instances) in batches and add a line to the report.
        `v2` names the table(s) they came from; `expected` defaults to that table's row count."""
        tables = v2 if isinstance(v2, (list, tuple)) else [v2]
        before = model._base_manager.count()
        for chunk in itertools.batched(objs, 1000):
            model._base_manager.bulk_create(chunk)
        made = model._base_manager.count() - before
        v2_rows = sum(self.src.count(t) for t in tables)
        self.lines.append(Line(", ".join(tables), v2_rows, model._meta.label, made,
                               v2_rows if expected is None else expected, note))
        self.models.append(model)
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
