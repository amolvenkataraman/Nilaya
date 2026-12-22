"""`manage.py init`: a new server's configuration and secrets, made once, never overwritten. Runs before Django starts:
settings need both, so it can't be an ordinary management command.

- nilaya.toml ($NILAYA_CONFIG, or the top of the checkout): a copy of deploy/nilaya.example.toml when there's none. Edit
  it afterwards ([site] url, [paths], [database] and [redis] for your own Postgres and Redis).
- In its [paths] secrets folder (made, mode 700): secret.txt (Django's key), salt.txt (signs photo links; nginx's
  secure_link_secret), totp_key.txt (encrypts two-step sign-in keys) and, with --db-password, db_password.txt. Each
  only when the file isn't there: a server moved from another install keeps its own, and salt.txt must never change
  once photos have links.

Never run on start: an existing server's files are always left alone, and nothing is made until you ask.
The first admin is `manage.py createsuperuser`, run afterwards."""

import importlib.util
import os
import secrets
import shutil
import sys
from pathlib import Path


def _load(name):
    """A module of this folder loaded on its own: importing the nilaya package starts Celery, which reads the config
    this makes. config.py imports only the standard library."""
    spec = importlib.util.spec_from_file_location(f"_nilaya_init_{name}", Path(__file__).with_name(f"{name}.py"))
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


config = _load("config")

EXAMPLE = config.REPO_DIR / "deploy" / "nilaya.example.toml"
SECRETS = ("secret.txt", "salt.txt", "totp_key.txt")
USAGE = "usage: manage.py init [--db-password]"


def _write_new(path, text):
    """Make `path` (mode 600) holding `text`; False when it already exists (never overwritten)."""
    try:
        fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    except FileExistsError:
        return False
    with os.fdopen(fd, "w") as f:
        f.write(text + "\n")
    return True


def run(args, out=print):
    if any(a != "--db-password" for a in args):
        out(USAGE)
        return 2
    path = Path(os.environ.get("NILAYA_CONFIG") or config.REPO_DIR / "nilaya.toml")
    if path.exists():
        out(f"kept     {path}")
    else:
        path.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(EXAMPLE, path)
        out(f"made     {path} (from deploy/nilaya.example.toml: edit it before the first start)")
    try:
        conf = config.Config(path)
    except config.ConfigError as e:
        out(str(e))
        return 1
    folder = conf.path_of("paths", "secrets", "secrets")
    folder.mkdir(mode=0o700, parents=True, exist_ok=True)
    names = SECRETS + (("db_password.txt",) if "--db-password" in args else ())
    for name in names:
        made = _write_new(folder / name, secrets.token_urlsafe(48))
        out(f"{'made' if made else 'kept'}     {folder / name}")
    out("\nBack up the secrets folder with the database: without salt.txt every photo link changes, and without "
        "totp_key.txt two-step sign-in has to be set up again.\n"
        "salt.txt also goes in nginx's secure_link_secret lines (deploy/nginx.conf).\n"
        "Next: edit the config, then `manage.py migrate` and `manage.py createsuperuser`.")
    return 0


if __name__ == "__main__":
    sys.exit(run(sys.argv[1:]))
