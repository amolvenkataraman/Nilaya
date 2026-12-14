"""This server's configuration: one TOML file, nilaya.toml, instead of edits to settings.py.

The file is $NILAYA_CONFIG, or nilaya.toml at the top of the checkout. deploy/nilaya.example.toml lists every key with
its default; localdev/nilaya.dev.toml is the local test instance's. A missing file is an error: a server must say
where its data lives. Relative paths are relative to the file's folder. Secrets are never in it: they are files in
[paths] secrets (secret.txt, salt.txt, ...), next to which nothing else needs to change.
"""

import os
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


def load():
    return Config(os.environ.get("NILAYA_CONFIG") or REPO_DIR / "nilaya.toml")
