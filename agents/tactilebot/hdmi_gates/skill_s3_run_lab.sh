#!/usr/bin/env bash
# Windowed S3 local launcher: simulator environment plus isolated readout deps.
set -euo pipefail
HERE="$(cd "$(dirname "$0")" && pwd)"
S3_PYTHON=${S3_SIM_PYTHON:-"$HERE/../var/hdmi_gates/skill/s3_readouts_env/bin/python"}
export OMNI_KIT_ACCEPT_EULA=YES ACCEPT_EULA=Y PRIVACY_CONSENT=Y OMP_NUM_THREADS=4
export DISPLAY=:0 XAUTHORITY=/run/user/1000/gdm/Xauthority XDG_RUNTIME_DIR=/run/user/1000 XDG_SESSION_TYPE=x11
exec "$S3_PYTHON" -u "$HERE/hdmi_lab.py" "$@"
