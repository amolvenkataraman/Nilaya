#!/bin/bash
# Runs placewise (the command in the arguments) and starts it afresh after a quiet spell. It loads data as places are
# looked up and keeps it: ~35 MB at the start, over 400 MB after a few lookups with all of Nilaya's packs. Loading it
# again takes about half a second. Linux only (/proc); elsewhere it just runs.

QUIET_MIN=${NILAYA_GEO_QUIET_MIN:-15}  # minutes without work before it starts afresh; 0: never
WORTH_MB=${NILAYA_GEO_WORTH_MB:-100}   # and only when it holds at least this much
LOOK_S=${NILAYA_GEO_LOOK_S:-60}

trap 'kill "$pid" 2>/dev/null; wait "$pid" 2>/dev/null; exit 0' INT TERM HUP
while :; do
    "$@" &
    pid=$!
    quiet=0 before=
    while sleep "$LOOK_S" & wait $! && kill -0 "$pid" 2>/dev/null; do
        [ "$QUIET_MIN" -gt 0 ] && [ -r "/proc/$pid/stat" ] || continue
        worked=$(awk '{print $14 + $15}' "/proc/$pid/stat")  # processor time so far, in 1/100 s
        if [ -n "$before" ] && [ $((worked - before)) -le 2 ]; then quiet=$((quiet + LOOK_S)); else quiet=0; fi
        before=$worked
        held=$(awk '/^RssAnon/ {print int($2 / 1024)}' "/proc/$pid/status")
        if [ "$quiet" -ge $((QUIET_MIN * 60)) ] && [ "${held:-0}" -ge "$WORTH_MB" ]; then
            echo "placewise: quiet for $QUIET_MIN minutes and holding $held MB, starting afresh"
            kill "$pid"
            break
        fi
    done
    wait "$pid"
    code=$?
    # It ended by itself with an error (no packs, the port in use): say so and wait a little before the next try.
    if [ "$code" -ne 0 ] && [ "$code" -ne 143 ]; then echo "placewise ended (exit code $code), trying again in 10 s"; sleep 10; fi
done
