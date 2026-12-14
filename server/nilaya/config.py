"""This server's configuration: one TOML file, nilaya.toml, instead of edits to settings.py.

The file is $NILAYA_CONFIG, or nilaya.toml at the top of the checkout. deploy/nilaya.example.toml lists every key with
its default; localdev/nilaya.dev.toml is the local test instance's. A missing file is an error: a server must say
where its data lives. Relative paths are relative to the file's folder. Secrets are never in it: they are files in
[paths] secrets (secret.txt, salt.txt, ...), next to which nothing else needs to change.
"""

import json
import os
import re
import tomllib
from pathlib import Path

REPO_DIR = Path(__file__).resolve().parents[2]


class ConfigError(Exception):
    pass


class Config:
    def __init__(self, path):
        self.path = Path(path).resolve()
        if not self.path.exists():
            raise ConfigError(
                f"No configuration at {self.path}. Copy deploy/nilaya.example.toml there, or set NILAYA_CONFIG "
                "(the local test instance: NILAYA_CONFIG=localdev/nilaya.dev.toml).")
        try:
            self.data = tomllib.loads(self.path.read_text())
        except tomllib.TOMLDecodeError as e:
            raise ConfigError(f"{self.path} isn't valid TOML: {e}") from None
        self.base = self.path.parent

    def get(self, section, key, default=None):
        return self.data.get(section, {}).get(key, default)

    def path_of(self, section, key, default):
        """A path setting, absolute, without a trailing slash."""
        value = self.get(section, key, default)
        return (self.base / Path(value).expanduser()).resolve() if value is not None else None

    @property
    def data_dir(self):
        """[paths] data: what Nilaya keeps outside the checkout that isn't a file people uploaded, so far the apps
        installed with `manage.py app install` (<data>/apps/<id>/, and their checksums, <data>/apps.lock)."""
        return self.path_of("paths", "data", "data")


def load():
    return Config(os.environ.get("NILAYA_CONFIG") or REPO_DIR / "nilaya.toml")


_APPS_HEADER = re.compile(r"^[ \t]*\[[ \t]*apps[ \t]*\][ \t]*(?:#.*)?$")
_TABLE_HEADER = re.compile(r"^[ \t]*\[")
_OFF = re.compile(r"^([ \t]*)off[ \t]*=")


def _brackets(line):
    """How much a line opens TOML brackets (outside strings and comments), and where its comment starts (or None)."""
    depth, quote, escaped = 0, None, False
    for i, ch in enumerate(line):
        if quote:
            if escaped:
                escaped = False
            elif ch == "\\" and quote == '"':
                escaped = True
            elif ch == quote:
                quote = None
        elif ch in "\"'":
            quote = ch
        elif ch == "#":
            return depth, i
        else:
            depth += (ch == "[") - (ch == "]")
    return depth, None


def set_apps_off(path, off):
    """Write [apps] off = [...] into a config file in place (`manage.py app enable/disable`): only that line changes
    (or is added, with the [apps] section if there is none), every other byte of the file stays as it was. An off
    list written over several lines becomes one line; a comment after it is kept."""
    path = Path(path)
    text = path.read_text()
    before = tomllib.loads(text)
    line = "off = [" + ", ".join(json.dumps(n) for n in off) + "]"
    lines = text.splitlines(keepends=True)
    start = next((i for i, row in enumerate(lines) if _APPS_HEADER.match(row.rstrip("\r\n"))), None)
    if start is None:
        new = text + ("\n" if text and not text.endswith("\n") else "") + ("\n" if text.strip() else "")
        new += f"[apps]\n{line}\n"
    else:
        end = next((i for i in range(start + 1, len(lines)) if _TABLE_HEADER.match(lines[i])), len(lines))
        at = next((i for i in range(start + 1, end) if _OFF.match(lines[i])), None)
        if at is None:
            lines.insert(start + 1, line + "\n")
        else:
            depth, stop, comment = 0, at, None
            for stop in range(at, end):  # the value runs until its brackets close
                opened, comment_at = _brackets(lines[stop])
                depth += opened
                row = lines[stop]
                comment = (row[len(row[:comment_at].rstrip()):].rstrip("\r\n")  # with the spaces before it
                           if comment_at is not None else None)
                if depth <= 0:
                    break
            row = lines[stop]
            ending = row[len(row.rstrip("\r\n")):]
            lines[at:stop + 1] = [_OFF.match(lines[at])[1] + line + (comment or "") + ending]
        new = "".join(lines)
    try:
        after = tomllib.loads(new)
    except tomllib.TOMLDecodeError:
        after = None
    if after != {**before, "apps": {**before.get("apps", {}), "off": list(off)}}:
        raise ConfigError(f"Couldn't change [apps] off in {path} by itself: set it there by hand: {line}")
    path.write_text(new)
