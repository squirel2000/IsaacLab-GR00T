#!/usr/bin/env bash
# Open the live window on the desktop of this computer; also works over SSH while somebody is logged in at the screen. Options: see tools/view.py
set -euo pipefail
cd "$(dirname "$0")/.."
export DISPLAY="${DISPLAY:-:0}" PYTHONPATH="$PWD" OMP_NUM_THREADS=1 OPENBLAS_NUM_THREADS=1
[ -n "${XAUTHORITY:-}" ] || [ ! -r "/run/user/$(id -u)/gdm/Xauthority" ] || export XAUTHORITY="/run/user/$(id -u)/gdm/Xauthority"
cd var/hdmi_env  # the window keeps its layout file here
exec venv/bin/python -m hdmi_env.tools.view "$@"
