#!/bin/bash
# Start FluxVLA (:3333) or SAM3 (:8114) and print the server PID (stop it with that PID afterwards).
# Usage: tools/servers.sh vla|sam3   (tools/chain_local.sh starts its own SAM3; start only the VLA for chain runs)
AGENT="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.." && pwd)"
WORKSPACE=${WORKSPACE:-$(cd -- "$AGENT/../.." && pwd)}   # repo root holding engines/ and artifacts/
FLUXVLA_PY=${FLUXVLA_PY:-$HOME/miniforge3/envs/fluxvla/bin/python3}
VLA_CKPT=${VLA_CKPT:-$WORKSPACE/artifacts/checkpoints/fluxvla/gr00t_n17/N1_7_fluxvla_pourwater_sim0519_150k_bf16_noletterbox_0925/checkpoints/latest-checkpoint.safetensors}
D="$AGENT/var/runs/servers"
mkdir -p "$D"
case $1 in
vla) cd "$WORKSPACE/engines/vla/FluxVLA" || exit 1
  # no `cd && setsid ... &`: that backgrounds a subshell, so $! would be the subshell, not the server
  setsid env PYTHONUNBUFFERED=1 "$FLUXVLA_PY" -u -m fluxvla.engines.runners.serving.serve \
  --config "$WORKSPACE/engines/vla/fluxvla_openarm/configs/gr00tn17_openarm_o6_pourwater.py" \
  --ckpt-path "$VLA_CKPT" \
  --host 0.0.0.0 --port 3333 --device cuda:0 --dtype bf16 > $D/fluxvla_server.log 2>&1 < /dev/null &
  echo "fluxvla pid $!" ;;
sam3) setsid "${SAM3_PY:-$HOME/Gits/openarm_agent_snapshot/venv-sam3/bin/python}" "$AGENT/openarm_agent/perception/sam3_server.py" \
  --host 0.0.0.0 --port 8114 > $D/sam3_server.log 2>&1 < /dev/null &
  echo "sam3 pid $!" ;;
esac
