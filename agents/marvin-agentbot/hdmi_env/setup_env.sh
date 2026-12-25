#!/usr/bin/env bash
# Create the Python environment of hdmi_env on the shared Isaac Lab 3.1 (about 10 GB). Safe to run again.
set -euo pipefail
ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/../../.." && pwd)"
key() { awk -F': *' -v k="$1" '!/^[[:space:]]*#/ && $1==k {print $2; exit}' "$ROOT/workspace.yaml"; }
LAB="$ROOT/$(key isaaclab)"
COMMIT="$(git -C "$ROOT" rev-parse "HEAD:$(key isaaclab)")" # the Isaac Lab commit this repository records

if [ ! -e "$LAB/.git" ]; then # a new worktree has only an empty folder
  git clone --no-checkout https://github.com/Deming08/IsaacLab.git "$LAB"
  git -C "$LAB" checkout --detach "$COMMIT"
fi
[ "$(cat "$LAB/VERSION")" = 3.1.0 ] || { echo "$LAB is not Isaac Lab 3.1.0" >&2; exit 1; }
cd "$LAB"
export UV_PROJECT_ENVIRONMENT="$ROOT/$(key marvin_agentbot)/var/hdmi_env/venv"
export UV_HTTP_TIMEOUT=600 UV_HTTP_RETRIES=8 # the CUDA packages are large; the defaults time out
uv sync --frozen --extra ovrtx --extra importers
