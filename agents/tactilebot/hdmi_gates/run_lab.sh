#!/bin/bash
# Windowed launch of hdmi_lab.py on the 4090 desktop (DISPLAY :0). Usage: run_lab.sh <exp> [args...]
export OMNI_KIT_ACCEPT_EULA=YES ACCEPT_EULA=Y PRIVACY_CONSENT=Y DISPLAY=:0 XAUTHORITY=/run/user/1000/gdm/Xauthority XDG_RUNTIME_DIR=/run/user/1000 XDG_SESSION_TYPE=x11
HERE="$(cd "$(dirname "$0")" && pwd)"
exec conda run --no-capture-output -n UniVTAC-isaac51 python "$HERE/hdmi_lab.py" "$@"
