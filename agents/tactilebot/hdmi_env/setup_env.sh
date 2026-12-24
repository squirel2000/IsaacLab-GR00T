#!/usr/bin/env bash
# Create the Isaac Lab 3.1 environment of hdmi_env (about 10 GB). Safe to run again.
set -euo pipefail
ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/../../.." && pwd)"
key() { awk -F': *' -v k="$1" '!/^[[:space:]]*#/ && $1==k {print $2; exit}' "$ROOT/workspace.yaml"; }
LAB="$ROOT/$(key isaaclab31)"
COMMIT=ea68a5be7af4e4bc6d8f9d8d24f51c2a189af278 # tag v3.1.0

[ -d "$LAB/.git" ] || git clone --depth 1 --branch v3.1.0 https://github.com/isaac-sim/IsaacLab "$LAB"
[ "$(git -C "$LAB" rev-parse HEAD)" = "$COMMIT" ] || { echo "$LAB is not at v3.1.0" >&2; exit 1; }
cd "$LAB"
export UV_PROJECT_ENVIRONMENT="$ROOT/$(key tactilebot)/var/hdmi_env/venv"
export UV_HTTP_TIMEOUT=600 UV_HTTP_RETRIES=8 # the CUDA packages are large; the defaults time out
uv sync --frozen --extra ovrtx --extra importers
uv pip install --python "$UV_PROJECT_ENVIRONMENT/bin/python" --no-deps opencv-python-headless==4.12.0.88 # for the depth noise model of openarm_agent
