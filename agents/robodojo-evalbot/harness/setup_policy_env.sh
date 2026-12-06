#!/usr/bin/env bash
# ---------------------------------------------------------------------------
# Create a dedicated conda env for one XPolicyLab policy adapter and verify it
# has the modern websockets API the policy-server code needs.
#
# `client_server/ws/model_server.py` hard-imports `websockets.asyncio.server`,
# only present in websockets>=13 (XPolicyLab pins >=14). Isaac Sim's bundled
# stack needs websockets==12.0 (re-pinned by RoboDojo's own install.sh
# pin_runtime_deps()). These cannot share one env — this script always creates
# a fresh <adapter>-xpl env, never installs into the RoboDojo sim env.
# ---------------------------------------------------------------------------
set -euo pipefail

ADAPTER="${1:?Usage: setup_policy_env.sh <ADAPTER_NAME>  (e.g. GR00T_N17, OpenDM, demo_policy)}"
ENV_NAME="$(echo "${ADAPTER}" | tr '[:upper:]_' '[:lower:]-')-xpl"

d="$(pwd)"; while [ "${d}" != "/" ] && [ ! -f "${d}/workspace.yaml" ]; do d="$(dirname "${d}")"; done
[ -f "${d}/workspace.yaml" ] || { echo "[setup_policy_env] could not find workspace.yaml" >&2; exit 1; }
source "${d}/paths.env"

POLICY_DIR="${WS_ROBODOJO}/XPolicyLab/policy/${ADAPTER}"
[ -d "${POLICY_DIR}" ] || { echo "[setup_policy_env] no such adapter: ${POLICY_DIR}" >&2; exit 1; }

echo "[setup_policy_env] adapter=${ADAPTER} env=${ENV_NAME} policy_dir=${POLICY_DIR}"

if [ -f "${POLICY_DIR}/install.sh" ]; then
  # Adapters with their own install.sh (GR00T_N17 uses uv+.venv, not conda; OpenDM
  # honors OPENDM_CONDA_ENV). Pass our env name through where the adapter supports it.
  ( cd "${POLICY_DIR}" && OPENDM_CONDA_ENV="${ENV_NAME}" bash install.sh )
else
  conda create -n "${ENV_NAME}" python=3.11 -y
  conda run -n "${ENV_NAME}" pip install -e "${WS_ROBODOJO}/XPolicyLab"
fi

echo "[setup_policy_env] verifying modern websockets API..."
if conda run -n "${ENV_NAME}" python -c "import websockets.asyncio.server" 2>/dev/null; then
  echo "[setup_policy_env] OK: ${ENV_NAME} has websockets.asyncio.server"
elif [ -x "${POLICY_DIR}/gr00t_n17/.venv/bin/python" ] \
     && "${POLICY_DIR}/gr00t_n17/.venv/bin/python" -c "import websockets.asyncio.server" 2>/dev/null; then
  echo "[setup_policy_env] OK: ${POLICY_DIR}/gr00t_n17/.venv has websockets.asyncio.server (uv-managed)"
else
  echo "[setup_policy_env] FAIL: websockets.asyncio.server not importable — check the adapter's install output" >&2
  exit 1
fi
