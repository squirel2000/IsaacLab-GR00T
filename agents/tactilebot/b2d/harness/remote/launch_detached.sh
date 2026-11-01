#!/usr/bin/env bash
# usage: launch_detached.sh <name> <script path> [args…]  — runs the script detached (survives the websocket), log + pid file under $B/runs
set -euo pipefail
B=/data/VLA/tingying/b2d; mkdir -p $B/runs
name=$1; shift
setsid nohup bash "$@" > $B/runs/$name.log 2>&1 < /dev/null &
echo $! > $B/runs/$name.pid
sleep 3
if kill -0 "$(cat $B/runs/$name.pid)" 2>/dev/null; then echo "started $name pid=$(cat $B/runs/$name.pid)"; else echo "FAILED to stay up:"; tail -5 $B/runs/$name.log; exit 1; fi
