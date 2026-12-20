# Run from the top of the checkout. PYTHON: the checkout's .venv when there is one.
# The local test instance: make test / make run, which use localdev/nilaya.dev.toml.
PYTHON ?= $(if $(wildcard .venv/bin/python),$(CURDIR)/.venv/bin/python,python3)
MANAGE = cd server && $(PYTHON) manage.py
DEV = NILAYA_CONFIG=$(CURDIR)/localdev/nilaya.dev.toml

# Daphne listens only on this machine by default: nginx proxies to 127.0.0.1:8000. To also open
# http://<server>:8000 directly from the LAN, run `make DAPHNE_BIND=0.0.0.0` (or export DAPHNE_BIND).
DAPHNE_BIND ?= 127.0.0.1
DAPHNE_PORT ?= 8000

ct:
	cd server && $(PYTHON) -m daphne -b $(DAPHNE_BIND) -p $(DAPHNE_PORT) nilaya.asgi:application

sh:
	$(MANAGE) shell

cs:
	$(MANAGE) collectstatic --noinput

mm:
	$(MANAGE) makemigrations

mi:
	$(MANAGE) migrate

m: mm mi

# The local test instance's backend tests (4 processes, low priority).
test:
	cd server && $(DEV) nice -n 19 $(PYTHON) manage.py test --parallel 4

run:
	localdev/run.sh

# The React app's API types: the OpenAPI schema (frontend/src/lib/api-schema.json), then the TypeScript generated
# from it (api-schema.d.ts), and the apps' manifests as the app sees them (app-manifest.json). Run after changing any
# API schema or app manifest.
api-types:
	cd server && $(DEV) $(PYTHON) manage.py api_schema
	cd server && $(DEV) $(PYTHON) manage.py app manifest
	cd frontend && npm run api:types

.PHONY: ct sh cs mm mi m test run api-types
