#!/bin/bash
set -euo pipefail
# Usage: g3_run.sh POLICY SEED N OUT
if [[ $# != 4 || ! "$1" =~ ^(tactile|ft)$ || ! "$2" =~ ^[0-9]+$ || ! "$3" =~ ^[1-9][0-9]*$ ]]; then
    echo "Usage: $0 tactile|ft SEED N OUT" >&2
    exit 2
fi
export OMP_NUM_THREADS=4
HERE="$(cd "$(dirname "$0")" && pwd)"
ROOT="$(cd "$HERE/.." && pwd)"
policy="$1"
seed="$2"
n="$3"
out="$(realpath -m "$4")"
mkdir -p "$out"
port="${G3_PORT:-9733}"
if [[ "$policy" == ft && -z "${G3_PORT:-}" ]]; then port=9734; fi
training=("${G3_TRAIN_DIR:-$ROOT/var/hdmi_gates/g2b/full_v2}")
if [[ -n "${G3_TRANSFER_DIR:-}" ]]; then training+=("$G3_TRANSFER_DIR"); fi
python_bin="$(conda run -n env_gr00t python -c 'import sys; print(sys.executable)')"
log="$(mktemp "$out/server_${policy}_XXXXXX.log")"
"$python_bin" "$HERE/g3_infer_server.py" --features "$policy" --port "$port" --data "${training[@]}" >"$log" 2>&1 &
server_pid=$!
cleanup() {
    if kill -0 "$server_pid" 2>/dev/null; then kill "$server_pid"; fi
    wait "$server_pid" 2>/dev/null || true
}
trap cleanup EXIT
trap 'exit 130' INT
trap 'exit 143' TERM
ready=0
for ((i=0; i<1800; i++)); do
    if grep -q '^G3_READY ' "$log"; then ready=1; break; fi
    if ! kill -0 "$server_pid" 2>/dev/null; then cat "$log" >&2; exit 1; fi
    sleep 1
done
if (( ! ready )); then echo "Server startup timeout: $log" >&2; exit 1; fi
bash "$HERE/run_lab.sh" g2b --g3 --g3-policy "$policy" --g3-port "$port" \
    --g3-episodes "$n" --g3-max-corrections 5 --seeds "$seed" --out "$out" \
    --eps-velocity "${G3_EPS:-0.003}" --arm-stiffness 1.25e6 --arm-damping 2500 \
    --g2b-dirs 1 --g2b-speed-mm-s 1 --g2b-skip-rock --g2b-tactile-every 2
