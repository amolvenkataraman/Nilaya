"""Colours are stored and served as lowercase "#rrggbb", nothing else.

- `to_hex` turns a colour from outside (an import, old data) into that form: CSS names (css_colours.json), #rgb,
  #rgba, #rrggbbaa (alpha dropped), rgb()/rgba(), any case. Anything else gives `default`.
- `HexColour` / `HexColourOrEmpty`: API input types. They take #rrggbb only (any case) and lowercase it.
- `validate_hex`: the model fields' validator.
- `hex_migration`: the data migrations that brought stored colours to this form.
"""

import json
import re
from pathlib import Path
from typing import Annotated

from django.core.validators import RegexValidator
from pydantic import AfterValidator, Field

NAMES = json.loads(Path(__file__).with_name("css_colours.json").read_text())
_HEX6 = "#[0-9a-fA-F]{6}"
_LOOSE_HEX = re.compile(r"#([0-9a-f]{3,4})|#?([0-9a-f]{6})(?:[0-9a-f]{2})?")  # to_hex's: #rgb(a), #rrggbb(aa)
_RGB = re.compile(r"rgba?\(([^)]*)\)")

HexColour = Annotated[str, Field(pattern=f"^{_HEX6}$"), AfterValidator(str.lower)]
HexColourOrEmpty = Annotated[str, Field(pattern=f"^({_HEX6})?$"), AfterValidator(str.lower)]
validate_hex = RegexValidator(r"^#[0-9a-f]{6}\Z", "Colours look like #rrggbb (lowercase).")


def _channel(p):
    v = float(p[:-1]) * 255 / 100 if p.endswith("%") else float(p)
    return int(max(0, min(255, v)) + 0.5)


def to_hex(value, default=None):
    """`value` as lowercase "#rrggbb", or `default` when it isn't a colour."""
    v = str(value or "").strip().lower()
    if v in NAMES:
        return NAMES[v]
    if m := _LOOSE_HEX.fullmatch(v):
        return "#" + ("".join(c * 2 for c in m[1][:3]) if m[1] else m[2])
    if m := _RGB.fullmatch(v):
        parts = [p for p in re.split(r"[\s,/]+", m[1]) if p]
        if len(parts) in (3, 4):
            try:
                return "#" + "".join(f"{_channel(p):02x}" for p in parts[:3])
            except ValueError:
                pass
    return default


def hex_migration(app, fields):
    """A RunPython function: every colour in `fields` ({model: [field, …]}) of `app` becomes lowercase #rrggbb.
    Empty ones stay empty where the field allows it; an unparseable one gets the field's default (each is printed).
    Only rows not already in that form are read, so it's quick on a large table."""
    def run(apps, schema_editor):
        converted = replaced = 0
        for model_name, names in fields.items():
            model = apps.get_model(app, model_name)
            for name in names:
                field = model._meta.get_field(name)
                rows = model.objects.exclude(**{f"{name}__regex": r"^#[0-9a-f]{6}$"}).only("pk", name)
                changed = []
                for row in rows.iterator(chunk_size=500):
                    old = getattr(row, name)
                    if old in (None, "") and (field.null or field.blank):
                        continue
                    parsed = to_hex(old)
                    new = parsed or field.get_default()
                    if new == old:
                        continue
                    if parsed is None:
                        replaced += 1
                        print(f"  {app}.{model_name} {row.pk} {name}: {old!r} isn't a colour, now {new!r}")
                    else:
                        converted += 1
                    setattr(row, name, new)
                    changed.append(row)
                model.objects.bulk_update(changed, [name], batch_size=500)
        if converted or replaced:
            print(f"  {app}: {converted} colours converted to #rrggbb, {replaced} unparseable set to the default")
    return run
