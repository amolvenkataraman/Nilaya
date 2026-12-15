"""Installing and removing apps: `manage.py app install <folder|zip>` and `manage.py app remove <id> [--purge]`
(docs/APPS.md, "Installing an app").

An installed app lives in <data>/apps/<id>/ ([paths] data in nilaya.toml), outside the checkout, and is imported as
nilaya_apps.<id> (nilaya/loader.py). install() checks it as the next start will (its manifest, an id no other app
has, nothing another app already claims), copies it there, records the sha256 of each of its files in
<data>/apps.lock, and migrate() makes its tables. At start-up the loader skips an installed app whose files don't
match apps.lock: that is the only safeguard in 3.0. An installed app's code runs with the server's rights, so install
only apps you trust. remove() deletes the folder and its apps.lock entry; with purge, its tables first (its
migrations undone). Changes apply when Nilaya restarts.
"""

import json
import os
import re
import shutil
import stat
import tempfile
import tomllib
import zipfile
from contextlib import contextmanager
from pathlib import Path, PurePosixPath

from nilaya import loader

MAX_UNZIPPED = 200 * 2**20  # a zip that would unpack to more than this is refused


class InstallError(Exception):
    pass


def builtin_ids():
    return {path.parent.name for path in loader.manifests()}


def write_lock(data, lock):
    """apps.lock, all at once (a half-written lock would skip every installed app)."""
    path = Path(data) / loader.LOCK
    part = path.with_name(path.name + ".part")
    part.write_text(json.dumps(dict(sorted(lock.items())), indent=2, sort_keys=True) + "\n")
    os.replace(part, path)


def _unzip(archive, into):
    """A zip of one folder, unpacked, after checking every entry: no absolute paths, no `..`, no links, nothing
    outside the one top folder, not too big. Returns the folder."""
    with zipfile.ZipFile(archive) as z:
        tops, total = set(), 0
        for info in z.infolist():
            name, parts = info.filename, PurePosixPath(info.filename).parts
            if (not parts or name.startswith("/") or "\\" in name or re.match(r"^[A-Za-z]:", name) or ".." in parts):
                raise InstallError(f"{archive}: {name!r} isn't a safe path (absolute, or with ..)")
            if stat.S_ISLNK(info.external_attr >> 16):
                raise InstallError(f"{archive}: {name!r} is a symbolic link")
            if len(parts) == 1 and not info.is_dir():
                raise InstallError(f"{archive}: {name!r} is outside the app's folder (a zip holds one folder)")
            tops.add(parts[0])
            total += info.file_size
        if len(tops) != 1:
            raise InstallError(f"{archive}: a zip holds one folder, the app's, and this has "
                               f"{', '.join(sorted(tops)) or 'none'}")
        if total > MAX_UNZIPPED:
            raise InstallError(f"{archive}: unpacks to {total // 2**20} MiB, more than {MAX_UNZIPPED // 2**20} MiB")
        z.extractall(into)
    return Path(into) / tops.pop()


SKIPPED = {"__pycache__", "node_modules", ".git"}  # caches and build tools: never installed, and so never served


def _copy(source, target):
    """An app's folder copied, without SKIPPED folders; links and special files are refused."""
    for root, dirs, files in os.walk(source):
        dirs[:] = sorted(d for d in dirs if d not in SKIPPED)
        here = Path(root)
        for name in [*dirs, *files]:
            mode = (here / name).lstat().st_mode
            if stat.S_ISLNK(mode) or not (stat.S_ISDIR(mode) or stat.S_ISREG(mode)):
                raise InstallError(f"{here / name} is a link or a special file: an app is plain files")
        (target / here.relative_to(source)).mkdir(parents=True, exist_ok=True)
        for name in files:
            shutil.copyfile(here / name, target / here.relative_to(source) / name)


def _app_id(folder):
    try:
        app_id = tomllib.loads((folder / loader.MANIFEST).read_text()).get("id")
    except OSError:
        raise InstallError(f"{folder} has no {loader.MANIFEST}: is it an app's folder?") from None
    except (UnicodeDecodeError, tomllib.TOMLDecodeError) as e:
        raise InstallError(f"{folder / loader.MANIFEST} isn't valid TOML: {e}") from None
    if not isinstance(app_id, str) or not loader.ID.match(app_id):
        raise InstallError(f"{folder / loader.MANIFEST}: id must be lower-case letters, digits and _, starting with a "
                           "letter")
    return app_id


def install(source, data):
    """Copy an app (a folder, or a .zip of one) into data/apps/<id>/ and record its files in apps.lock, if the
    next start would load it. Returns the app as the loader reads it. Its tables: migrate(), next."""
    source, data = Path(source), Path(data)
    (data / loader.INSTALLED).mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=data, prefix=".install-") as tmp:
        if source.is_dir():
            folder = source
        elif source.is_file() and zipfile.is_zipfile(source):
            folder = _unzip(source, Path(tmp) / "unzipped")
        else:
            raise InstallError(f"{source} isn't an app's folder or a .zip of one")
        app_id = _app_id(folder)
        target, lock = data / loader.INSTALLED / app_id, loader.read_lock(data)
        if app_id in builtin_ids():
            raise InstallError(f"{app_id!r} is the id of an app built into Nilaya: an installed app needs its own")
        if target.exists() or app_id in lock:
            raise InstallError(f"an app with the id {app_id!r} is already installed ({target}): "
                               f"manage.py app remove {app_id} first")
        staged = Path(tmp) / "app" / app_id
        _copy(folder, staged)
        try:
            spec, _ = loader.read_app(staged / loader.MANIFEST, loader.read_platform(), installed=True)
        except loader.ManifestError as e:
            raise InstallError(f"its {loader.MANIFEST}: {e}") from None
        staged.rename(target)  # the same filesystem: all at once
        write_lock(data, {**lock, app_id: {"version": spec["version"], "files": loader.checksums(target)}})
    # Against every other app, as the next start reads them: an API prefix, scope, route or label that another app
    # has, or an app it requires that isn't there, and it's refused.
    loaded = loader.load(data=data)
    if app_id not in loaded.apps:
        shutil.rmtree(target)
        write_lock(data, lock)
        why = loaded.skipped.get(app_id, "it wouldn't load").removeprefix(f"{target / loader.MANIFEST}: ")
        raise InstallError(f"{app_id} wouldn't load, so it isn't installed: {why}")
    return loaded.apps[app_id]


def remove(app_id, data, purge=False, stdout=None):
    """Delete an installed app's folder and its apps.lock entry (and its collected web files); with purge, its
    tables first. Built-in apps can't be removed, only switched off."""
    from django.conf import settings

    data = Path(data)
    target, lock = data / loader.INSTALLED / app_id, loader.read_lock(data)
    if app_id in builtin_ids():
        raise InstallError(f"{app_id} is built into Nilaya: it can't be removed, only switched off "
                           f"(manage.py app disable {app_id})")
    if not target.exists() and app_id not in lock:
        raise InstallError(f"no app {app_id!r} is installed in {target.parent}")
    if purge:
        if not (target / loader.MANIFEST).exists():
            raise InstallError(f"{target} is gone, so its tables can't be dropped through its migrations: remove it "
                               "without --purge, or install it again first")
        migrate(app_id, data, zero=True, stdout=stdout)
    if target.exists():
        shutil.rmtree(target)
    lock.pop(app_id, None)
    write_lock(data, lock)
    shutil.rmtree(Path(settings.STATIC_ROOT) / "apps" / app_id, ignore_errors=True)  # what collectstatic copied


@contextmanager
def _in_installed_apps(package):
    """Django with the app in INSTALLED_APPS for a moment (it isn't when it was installed after this process started,
    or when its files don't match apps.lock any more)."""
    from django.apps import apps
    from django.conf import settings

    if any(config.name == package for config in apps.get_app_configs()):
        yield
        return
    apps.set_installed_apps([*settings.INSTALLED_APPS, package])
    try:
        yield
    finally:
        apps.unset_installed_apps()


def migrate(app_id, data, zero=False, stdout=None):
    """Make an installed app's tables (its migrations), or with zero drop them (undone, back to none) and forget its
    content types and permissions."""
    from django.contrib.contenttypes.models import ContentType
    from django.core.management import call_command

    loader.mount(Path(data) / loader.INSTALLED)
    if not (Path(data) / loader.INSTALLED / app_id / "migrations").is_dir():
        return  # no tables
    with _in_installed_apps(f"{loader.PACKAGE}.{app_id}"):
        call_command("migrate", app_id, *(["zero"] if zero else []), interactive=False, stdout=stdout)
    if zero:
        ContentType.objects.filter(app_label=app_id).delete()
        ContentType.objects.clear_cache()
