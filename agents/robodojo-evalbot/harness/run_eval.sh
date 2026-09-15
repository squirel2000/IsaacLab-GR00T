#!/usr/bin/env bash
# ---------------------------------------------------------------------------
# Thin wrapper around $WS_ROBODOJO/scripts/robodojo.sh that:
#  1. Exports OMNI_KIT_ACCEPT_EULA=YES itself (Isaac Sim's first-launch EULA
#     prompt only persists inside the shell that ran install.sh, per the pilot).
#  2. Refuses to run if --policy-env and --eval-env are missing or identical
#     (the websockets version split means they must always be distinct envs).
# ---------------------------------------------------------------------------
set -euo pipefail

d="$(pwd)"; while [ "${d}" != "/" ] && [ ! -f "${d}/workspace.yaml" ]; do d="$(dirname "${d}")"; done
[ -f "${d}/workspace.yaml" ] || { echo "[run_eval] could not find workspace.yaml" >&2; exit 1; }
source "${d}/paths.env"

policy_env=""
eval_env=""
args=("$@")
for ((i=0; i<${#args[@]}; i++)); do
  case "${args[$i]}" in
    --policy-env) policy_env="${args[$((i+1))]:-}" ;;
    --eval-env) eval_env="${args[$((i+1))]:-}" ;;
  esac
done

if [ -z "${policy_env}" ] || [ -z "${eval_env}" ]; then
  echo "[run_eval] --policy-env and --eval-env are both required" >&2
  exit 2
fi
if [ "${policy_env}" = "${eval_env}" ]; then
  echo "[run_eval] --policy-env and --eval-env must be different (websockets version split)" >&2
  exit 2
fi

export OMNI_KIT_ACCEPT_EULA=YES
cd "${WS_ROBODOJO}"
exec conda run -n "${eval_env}" bash scripts/robodojo.sh "${args[@]}"
