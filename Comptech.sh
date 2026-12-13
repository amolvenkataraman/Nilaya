#!/bin/bash

SESSION=Comptech
WORKDIR=/opt/Comptech
VENV=$WORKDIR/CT_env/bin/activate

# Celery worker processes: CELERY_CONCURRENCY if set, else one per CPU core less one (left for Daphne and
# Postgres), at least 1 and at most 4. 2 cores -> 1, a 4-core Pi -> 3, 8+ cores -> 4. Each worker that indexes
# AI indexing (object tags, faces) has its own single worker (window 5): its models take ~1.2 GB together.
CORES=$(nproc 2>/dev/null || echo 2)
DEFAULT_CONCURRENCY=$(( CORES - 1 < 1 ? 1 : (CORES - 1 > 4 ? 4 : CORES - 1) ))
CONCURRENCY=${CELERY_CONCURRENCY:-$DEFAULT_CONCURRENCY}

# Start new tmux session in detached mode
tmux new-session -d -s "$SESSION" -n main

# Window 0: cd, activate venv, run program
tmux send-keys -t "$SESSION:0" "cd $WORKDIR" C-m
tmux send-keys -t "$SESSION:0" "source $VENV" C-m
tmux send-keys -t "$SESSION:0" "make" C-m

# Window 1: ...
tmux new-window -t "$SESSION:1" -n idle
tmux send-keys -t "$SESSION:1" "cd $WORKDIR" C-m
tmux send-keys -t "$SESSION:1" "source $VENV" C-m

# Window 2: ...
tmux new-window -t "$SESSION:2" -n idle
tmux send-keys -t "$SESSION:2" "cd $WORKDIR" C-m
tmux send-keys -t "$SESSION:2" "source $VENV" C-m
tmux send-keys -t "$SESSION:2" "export DJANGO_SETTINGS_MODULE=$SESSION.settings" C-m
tmux send-keys -t "$SESSION:2" "$WORKDIR/CT_env/bin/celery -A $SESSION worker --loglevel=info --concurrency=$CONCURRENCY -Q celery" C-m

# Window 3: ...
tmux new-window -t "$SESSION:3" -n idle
tmux send-keys -t "$SESSION:3" "cd $WORKDIR" C-m
tmux send-keys -t "$SESSION:3" "export DJANGO_SETTINGS_MODULE=$SESSION.settings" C-m
tmux send-keys -t "$SESSION:3" "source $VENV" C-m
tmux send-keys -t "$SESSION:3" "$WORKDIR/CT_env/bin/celery -A $SESSION beat --loglevel=info" C-m

# Window 4: placewise, the offline place-name and place-search service (geo/). Loopback only and keyless, so
# other programs on this server can use it too (http://127.0.0.1:8770). --offline: never downloads; packs
# are installed once with `placewise data install ...` (docs/UPGRADE-placewise.md).
tmux new-window -t "$SESSION:4" -n placewise
tmux send-keys -t "$SESSION:4" "cd $WORKDIR" C-m
tmux send-keys -t "$SESSION:4" "$WORKDIR/CT_env/bin/placewise --offline serve --host 127.0.0.1 --port 8770" C-m

# Window 5: the AI worker, one process: photos' AI indexing (object tags, faces; photos/tasks.py, queue "ai").
tmux new-window -t "$SESSION:5" -n ai
tmux send-keys -t "$SESSION:5" "cd $WORKDIR" C-m
tmux send-keys -t "$SESSION:5" "export DJANGO_SETTINGS_MODULE=$SESSION.settings" C-m
tmux send-keys -t "$SESSION:5" "$WORKDIR/CT_env/bin/celery -A $SESSION worker --loglevel=info --concurrency=1 -Q ai -n ai@%h" C-m
