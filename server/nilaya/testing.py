"""Helpers shared by the tests of several packages."""

import contextlib
import tempfile
from pathlib import Path
from unittest import mock

from nilaya import spa


@contextlib.contextmanager
def built_app():
    """A stand-in for the built index.html (the real build isn't part of the repo)."""
    with tempfile.TemporaryDirectory() as tmp:
        index = Path(tmp) / "index.html"
        index.write_text("<!doctype html><html><head><title>Nilaya</title></head><body></body></html>")
        with mock.patch.object(spa, "INDEX", index):
            yield
