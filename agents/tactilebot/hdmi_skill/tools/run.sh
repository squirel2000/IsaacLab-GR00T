#!/usr/bin/env bash
set -euo pipefail

tools_dir="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)"
export DISPLAY=:0 OMP_NUM_THREADS=4 OMNI_KIT_ACCEPT_EULA=YES ACCEPT_EULA=Y PRIVACY_CONSENT=Y
export XDG_SESSION_TYPE=x11
export XDG_RUNTIME_DIR="${XDG_RUNTIME_DIR:-/run/user/$(id -u)}"
export XAUTHORITY="$XDG_RUNTIME_DIR/gdm/Xauthority"

conda_bin="${CONDA_EXE:-conda}"
if ! command -v "$conda_bin" >/dev/null && [[ -x "$HOME/miniforge3/bin/conda" ]]; then
    conda_bin="$HOME/miniforge3/bin/conda"
fi
cmd=("$conda_bin" run --no-capture-output -n UniVTAC-isaac51 python -I -B "$tools_dir/launch.py")
if [[ ${PRINT:-0} == 1 || " $* " == *" --dry-run "* ]]; then
    export CUDA_VISIBLE_DEVICES=''
    for arg in "$@"; do
        if [[ $arg == --dry-run ]]; then
            exec "${cmd[@]}" "$@"
        fi
    done
    exec "${cmd[@]}" "$@" --dry-run
fi
case "${1:-}" in
    verify|-h|--help|'')
        export CUDA_VISIBLE_DEVICES=''
        exec "${cmd[@]}" "$@"
        ;;
    episode|collect|rollout) ;;
    *) exec "${cmd[@]}" "$@" ;;
esac
for arg in "$@"; do
    if [[ $arg == --help || $arg == -h ]]; then
        exec "${cmd[@]}" "$@"
    fi
done

lock_dir="/tmp/tactilebot-hdmi-$(id -u)"
mkdir -m 700 -p -- "$lock_dir"
exec 9>"$lock_dir/start.lock"
flock -x 9
exec 8>"$lock_dir/slot1.lock"
exec 7>"$lock_dir/slot2.lock"
busy=0
if flock -n 8; then
    if ! flock -n 7; then
        busy=1
    fi
    exec 7>&-
elif flock -n 7; then
    busy=1
    exec 8>&-
else
    echo "HDMI launch refused: both simulator slots are occupied" >&2
    exit 2
fi

# Existing admission/skill executables and direct CLI workers also consume slots.
external=$(python3 -I -B "$tools_dir/process_guard.py")
if (( external + busy >= 2 )); then
    echo "HDMI launch refused: two HDMI simulators or reservations are active" >&2
    exit 2
fi
gpu="${CUDA_VISIBLE_DEVICES-0}"
if [[ -z "$gpu" || "$gpu" == *,* ]]; then
    echo "HDMI launch refused: set CUDA_VISIBLE_DEVICES to one physical GPU" >&2
    exit 2
fi
if ! free=$(nvidia-smi -i "$gpu" --query-gpu=memory.free --format=csv,noheader,nounits); then
    echo "HDMI launch refused: cannot read free GPU memory" >&2
    exit 2
fi
if [[ ! "$free" =~ ^[[:space:]]*[0-9]+[[:space:]]*$ ]] || (( free < 10240 )); then
    echo "HDMI launch refused: 10240 MiB free GPU memory required" >&2
    exit 2
fi
export CUDA_VISIBLE_DEVICES="$gpu" HDMI_SKILL_GUARDED=1
flock -u 9
exec 9>&-
exec "${cmd[@]}" "$@"
