#!/bin/bash
# Start Nilaya in a tmux session: Daphne, the Celery worker, beat, placewise and the AI worker.
# The checkout lives in NILAYA_DIR (default /opt/nilaya) with its venv in .venv and its configuration in nilaya.toml.

SESSION=nilaya
WORKDIR=${NILAYA_DIR:-/opt/nilaya}
VENV=$WORKDIR/.venv
SERVER=$WORKDIR/server

# Celery worker processes: CELERY_CONCURRENCY if set, else one per CPU core less one (left for Daphne and
# Postgres), at least 1 and at most 4. 2 cores -> 1, a 4-core Pi -> 3, 8+ cores -> 4. AI indexing (object tags,
# faces) has its own single worker instead (window 5): see CELERY_TASK_ROUTES in server/nilaya/settings.py.
CORES=$(nproc 2>/dev/null || echo 2)
DEFAULT_CONCURRENCY=$(( CORES - 1 < 1 ? 1 : (CORES - 1 > 4 ? 4 : CORES - 1) ))
CONCURRENCY=${CELERY_CONCURRENCY:-$DEFAULT_CONCURRENCY}

tmux new-session -d -s "$SESSION" -n main

# Window 0: Daphne (the Makefile's default target)
tmux send-keys -t "$SESSION:0" "cd $WORKDIR && source $VENV/bin/activate && make" C-m

# Window 1: a shell
tmux new-window -t "$SESSION:1" -n shell
tmux send-keys -t "$SESSION:1" "cd $SERVER && source $VENV/bin/activate" C-m

# Window 2: the Celery worker
tmux new-window -t "$SESSION:2" -n worker
tmux send-keys -t "$SESSION:2" "cd $SERVER && $VENV/bin/celery -A nilaya worker --loglevel=info --concurrency=$CONCURRENCY -Q nilaya" C-m

# Window 3: beat
tmux new-window -t "$SESSION:3" -n beat
tmux send-keys -t "$SESSION:3" "cd $SERVER && $VENV/bin/celery -A nilaya beat --loglevel=info" C-m

# Window 4: placewise, the offline place-name and place-search service (server/nilaya/geo/). Loopback only and
# keyless, so other programs on this server can use it too (http://127.0.0.1:8770). --offline: never downloads;
# packs are installed once with `placewise data install ...` (docs/UPGRADING.md).
tmux new-window -t "$SESSION:4" -n placewise
tmux send-keys -t "$SESSION:4" "cd $WORKDIR && $VENV/bin/placewise --offline serve --host 127.0.0.1 --port 8770" C-m

# Window 5: the AI worker, one process: photos' AI indexing (object tags, faces; queue "ai").
tmux new-window -t "$SESSION:5" -n ai
tmux send-keys -t "$SESSION:5" "cd $SERVER && $VENV/bin/celery -A nilaya worker --loglevel=info --concurrency=1 -Q ai -n ai@%h" C-m
