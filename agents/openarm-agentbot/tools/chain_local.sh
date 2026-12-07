#!/bin/bash
# Run Pour-Water arms on this machine: GUI + recording, DR on, deploy verifiers, R2 residual grasp, measured place,
# R3-F/G flags, the registry as recovery library (copied per arm), learning off, no LLM.
# Arms with --vla need FluxVLA on ${VLA_HOST:-127.0.0.1}:3333. This script starts and stops SAM3 itself.
# Usage (from any directory): tools/chain_local.sh <arms file>; R overrides the output dir (default var/runs/chain).
# ARMS file lines: NAME SEEDS [collect] MODE-ARGS... . PRINT=1 prints commands without launching anything.
AGENT=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.." && pwd)
WORKSPACE=${WORKSPACE:-$(cd -- "$AGENT/../.." && pwd)}
R=$(realpath -m -- "${R:-$AGENT/var/runs/chain}")   # absolute: each arm runs from the Isaac Lab folder
# IsaacLab cwd resolves local_models/*.usd in the environment config.
RUN_CWD=${ISAACLAB_DIR:-$WORKSPACE/engines/sim/IsaacLab}
export PYTHONDONTWRITEBYTECODE=1
ISAAC_PY=${ISAAC_PY:-$HOME/miniforge3/envs/env_isaaclab/bin/python}
# Frozen copies the deployed registry was admitted with (gr00t_script, evalbot harness, extra pip deps, SAM3 venv).
SNAP=${OPENARM_SNAPSHOT:-$HOME/Gits/openarm_agent_snapshot}
export PYTHONPATH=$AGENT:$SNAP/pydeps${PYTHONPATH:+:$PYTHONPATH}
# SAM3 server venv (official sam3 package, git c1f6b1e); see openarm_agent/perception/sam3_server.py.
SAM3_PY=${SAM3_PY:-$SNAP/venv-sam3/bin/python}
SAM3=
set -u
PRINT=${PRINT:-0}
trap 'if [ -n "$SAM3" ]; then kill "$SAM3" 2>/dev/null || true; fi' EXIT
sam3_up() {
  "$SAM3_PY" "$AGENT/openarm_agent/perception/sam3_server.py" --host 127.0.0.1 --port 8114 > "$R/sam3.log" 2>&1 < /dev/null &
  SAM3=$!
  echo "sam3 pid $SAM3 $(date)" >> $R/chain.log
  for _ in $(seq 60); do
    curl -s -m 5 -o /dev/null -X POST http://127.0.0.1:8114/call -d "{}" && return 0
    kill -0 "$SAM3" 2>/dev/null || break
    sleep 3
  done
  exit 97
}
sam3_down() { kill "$SAM3"; sleep 5; if kill -0 "$SAM3" 2>/dev/null; then kill -9 "$SAM3"; fi; echo "sam3 $SAM3 stopped $(date)" >> $R/chain.log; }
run() {  # NAME SEEDS [mode args]
  NAME=$1; SEEDS=$2; shift 2
  local command=run
  if [ "${1:-}" = collect ]; then
    command=collect
    shift
  fi
  local -a launch=(env
    "OPENARM_GR00T_SCRIPT_ROOT=$SNAP/gr00t_script_a9d39203" "OPENARM_EVALBOT_HARNESS=$SNAP/evalbot_harness"
    PYTHONUNBUFFERED=1 "PYTHONPATH=$PYTHONPATH" "DISPLAY=${OPENARM_DISPLAY:-:0}"
    "XAUTHORITY=${OPENARM_XAUTHORITY:-/run/user/$(id -u)/gdm/Xauthority}"
    "XDG_RUNTIME_DIR=/run/user/$(id -u)" XDG_SESSION_TYPE=x11
    gnome-session-inhibit --inhibit idle --reason openarm_chain)
  local -a argv=("$ISAAC_PY" -m openarm_agent "$command" --run_dir "$R/$NAME" --seeds "$SEEDS"
    --no_capture --domain_rand --fixed_head_camera --look_away 0,0.15,0.10 --phase chain --arm "$NAME"
    --live_perception --perception_cal "$AGENT/assets/cal_sim640.json" --sam3_url http://127.0.0.1:8114
    --recovery_lib "$R/reg_$NAME.json" --registry "$AGENT/registry/registry.json" --right_idle_shift=-0.015,-0.03,0.015 --reset_check
    --deploy_verifiers --place_mode measure --mug_prompt_fallback --clear_view_v2 --proprio_lift --reach_guard
    --grasp_residual "$AGENT/assets/rrl_r2_perceived_model_99.pt" "$@")
  if [ "$PRINT" = 1 ]; then
    printf 'cd %q &&' "$RUN_CWD"
    printf ' %q' "${launch[@]}" "${argv[@]}"
    printf '\n'
    return
  fi
  [ ! -e "$R/$NAME/episodes.jsonl" ] || exit 95
  case " $* " in *" --vla "*) timeout 5 bash -c 'exec 3<>"/dev/tcp/$1/3333"' _ "${VLA_HOST:-127.0.0.1}" || { echo "VLA not reachable" >&2; exit 96; } ;; esac
  cp "$AGENT/registry/registry.json" "$R/reg_$NAME.json"
  cd "$RUN_CWD"
  "${launch[@]}" "${argv[@]}" > "$R/$NAME.out" 2>&1 < /dev/null
  RC=$?
  echo "end $NAME rc=$RC $(date)" >> $R/chain.log
  [ "$RC" = 0 ] || exit "$RC"
  "$ISAAC_PY" - "$R/$NAME" "$SEEDS" "$command" <<'CHECK'
import json, sys
from pathlib import Path
root = Path(sys.argv[1])
spec = sys.argv[2]
seeds = list(range(int(spec.split('-')[0]), int(spec.split('-')[1]) + 1)) if '-' in spec else list(map(int, spec.split(',')))
rows = [json.loads(line) for line in (root / 'episodes.jsonl').read_text().splitlines()]
attempted = [row['seed'] for row in rows]
if sys.argv[3] == 'collect':
    summary = json.loads((root / 'collection.json').read_text())
    assert attempted == seeds[:len(attempted)], 'out-of-order or duplicate episode list'
    assert attempted == seeds or summary['success_count'] >= summary['num_success'], 'collection stopped early'
else:
    assert attempted == seeds, 'incomplete or duplicate episode list'
assert all((root / 'videos' / f'{seed}.mp4').stat().st_size > 0 for seed in attempted), 'missing video'
CHECK
  [ "$?" = 0 ] || exit 94
}
ARMS=$(realpath -- "$1")
if [ "$PRINT" != 1 ]; then
  mkdir -p "$R"
  exec 9>"$R/.sim.lock"
  flock -n 9 || exit 91
  if pgrep -af "[o]penarm_agent (run|collect)|[o]penarm_agent.runtime.runner|[d]ata_collect_agent.py|[s]am3_server.py"; then
    echo "refusing to overlap existing sim/SAM3" >&2
    exit 92
  fi
  echo "chain start $ARMS $(date)" >> "$R/chain.log"
  sam3_up
fi
while read -r NAME SEEDS ARGS; do
  [ -z "$NAME" ] && continue
  eval "set -- $ARGS"
  if [ "$PRINT" = 1 ]; then
    run "$NAME" "$SEEDS" "$@"
    continue
  fi
  echo "$(date -Is) start $NAME seeds=$SEEDS" >> "$R/HEARTBEAT"
  run "$NAME" "$SEEDS" "$@"
  echo "$(date -Is) complete $NAME" >> "$R/HEARTBEAT"
done < "$ARMS"
[ "$PRINT" != 1 ] || exit 0
sam3_down
SAM3=
echo "chain done $ARMS $(date)" >> $R/chain.log
