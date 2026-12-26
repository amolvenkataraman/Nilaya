#!/bin/bash
# Start Nilaya in a tmux session: Daphne, the Celery worker (with beat inside it), placewise and the AI worker.
# The checkout lives in NILAYA_DIR (default /opt/nilaya) with its venv in .venv and its configuration in nilaya.toml.

SESSION=nilaya
WORKDIR=${NILAYA_DIR:-/opt/nilaya}
VENV=$WORKDIR/.venv
SERVER=$WORKDIR/server

# Celery worker processes at most (one at rest: server/nilaya/autoscale.py): CELERY_CONCURRENCY if set, else one per CPU core less one (left for Daphne and
# Postgres), at least 1 and at most 4. 2 cores -> 1, a 4-core Pi -> 3, 8+ cores -> 4. AI indexing (object tags,
# faces) has its own single worker instead (window 5): see CELERY_TASK_ROUTES in server/nilaya/settings.py.
CORES=$(nproc 2>/dev/null || echo 2)
DEFAULT_CONCURRENCY=$(( CORES - 1 < 1 ? 1 : (CORES - 1 > 4 ? 4 : CORES - 1) ))
CONCURRENCY=${CELERY_CONCURRENCY:-$DEFAULT_CONCURRENCY}

# Without a model file on this server the AI worker would hold ~115 MB to do nothing, so the main worker takes its
# queue. After installing models (manage.py fetch_object_model), start this script again.
QUEUES=nilaya,ai
(cd "$SERVER" && "$VENV/bin/python" - <<'PY'
import sys
from pathlib import Path
from nilaya.config import load
config = load()
models = config.path_of("paths", "models", str(Path.cwd().parent / "models"))
places = [Path(config.get("photos", key, models) or "/nonexistent") for key in ("objects_model", "face_models")]
sys.exit(0 if any(p.is_file() or (p.is_dir() and any(p.glob("*.onnx"))) for p in places) else 3)
PY
)
[ $? -eq 3 ] || QUEUES=nilaya

tmux new-session -d -s "$SESSION" -n main

# Window 0: Daphne (the Makefile's default target)
tmux send-keys -t "$SESSION:0" "cd $WORKDIR && source $VENV/bin/activate && make" C-m

# Window 1: a shell
tmux new-window -t "$SESSION:1" -n shell
tmux send-keys -t "$SESSION:1" "cd $SERVER && source $VENV/bin/activate" C-m

# Window 2: the Celery worker, with beat inside it (-B). Only one worker may have -B, or every job is sent twice.
tmux new-window -t "$SESSION:2" -n worker
tmux send-keys -t "$SESSION:2" "cd $SERVER && $VENV/bin/celery -A nilaya worker --loglevel=info --autoscale=$CONCURRENCY,1 -B -Q $QUEUES" C-m

# (No window 3: it was beat.)

# Window 4: placewise, the offline place-name and place-search service (server/nilaya/geo/). Loopback only and
# keyless, so other programs on this server can use it too (http://127.0.0.1:8770). --offline: never downloads;
# packs are installed once with `placewise data install ...` (docs/UPGRADING.md). deploy/placewise.sh starts it afresh
# after a quiet spell, which gives back what its lookups loaded.
tmux new-window -t "$SESSION:4" -n placewise
tmux send-keys -t "$SESSION:4" "bash $WORKDIR/deploy/placewise.sh $VENV/bin/placewise --offline serve --host 127.0.0.1 --port 8770 --cache-size 10000" C-m

# Window 5: the AI worker: photos' AI indexing (object tags, faces; queue "ai"). One process while there's work and none
# at rest, so the models' memory (~1 GB with faces) is given back.
if [ "$QUEUES" = nilaya ]; then
    tmux new-window -t "$SESSION:5" -n ai
    tmux send-keys -t "$SESSION:5" "cd $SERVER && $VENV/bin/celery -A nilaya worker --loglevel=info --autoscale=1,0 -Q ai -n ai@%h" C-m
fi
