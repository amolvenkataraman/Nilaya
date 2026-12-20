#!/usr/bin/env bash
# One-time local test setup: venv, secrets, SQLite DB, dummy data.
# Everything it creates lives in .venv/ and localdev/data/ (both gitignored).
#   localdev/setup.sh            # venv + DB + users/calendars/todos/places
#   localdev/setup.sh --photos   # ... plus photos from localdev/data/sources/{Phone,Camera} (hardlinked)
set -euo pipefail
cd "$(dirname "$0")/.."
DATA=localdev/data

mkdir -p "$DATA"/{secrets,photos,private/photo_cache/thumbnail,static,media/users/profile_pictures}

# 1. venv (Python 3.12, the server's packages but psycopg's binary build instead of a source build, and not the optional AI install, requirements-ai.txt)
[ -d .venv ] || uv venv -q --python 3.12 .venv
grep -vE '^\s*psycopg\s*($|[<>=~!#])' server/requirements.txt > "$DATA/requirements.txt"
uv pip install -q --python .venv -r "$DATA/requirements.txt" "psycopg[binary]"

# 2. generated secrets (never the server's)
for f in secret.txt salt.txt totp_key.txt; do
  [ -s "$DATA/secrets/$f" ] || .venv/bin/python -c "import secrets; print(secrets.token_urlsafe(48))" > "$DATA/secrets/$f"
done
chmod 700 "$DATA/secrets"; chmod 600 "$DATA/secrets"/*

# 3. DB + dummy data
export NILAYA_CONFIG="$PWD/localdev/nilaya.dev.toml"
.venv/bin/python server/manage.py migrate -v0
.venv/bin/python server/manage.py seed_local "$@"
echo "Done. Build the app (frontend/build.sh), then start it with: localdev/run.sh"
