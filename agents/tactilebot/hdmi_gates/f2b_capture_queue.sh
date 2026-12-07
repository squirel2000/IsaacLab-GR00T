#!/usr/bin/env bash
set -euo pipefail

cd "$(dirname "$0")/.."
out="$PWD/var/hdmi_gates/skill/fh_f2b"
exec 9>"$out/.capture.lock"
flock -n 9 || exit 1

failure="capture wrapper exited before completion"
finish() {
    if [[ -n "$failure" ]]; then
        printf 'FAIL %s\n' "$failure" > "$out/.capture_status.tmp"
        mv "$out/.capture_status.tmp" "$out/CAPTURE_FAIL"
    fi
}
trap finish EXIT

pitch=$(python3 -c 'import json, sys; print(json.load(open(sys.argv[1]))["selected"][0]["pitch_deg"])' \
    "$out/geometry_summary_a3.json")
echo "[F2B_QUEUE] pid=$$ pitch_deg=$pitch"
while true; do
    failure="GPU process inventory failed"
    apps=$(nvidia-smi --query-compute-apps=pid --format=csv,noheader,nounits)
    if [[ -z "$apps" ]] && ! pgrep -f '[h]dmi_lab|[r]un_lab' >/dev/null; then
        break
    fi
    echo "[F2B_QUEUE] waiting for active simulations"
    sleep 60
done

export OMP_NUM_THREADS=4 OMNI_KIT_ACCEPT_EULA=YES ACCEPT_EULA=Y PRIVACY_CONSENT=Y
export DISPLAY=:0 XAUTHORITY=/run/user/1000/gdm/Xauthority XDG_RUNTIME_DIR=/run/user/1000 XDG_SESSION_TYPE=x11
failure="capture process did not finish; see capture.log"
rc=0
conda run --no-capture-output -n UniVTAC-isaac51 python "$PWD/hdmi_gates/f2b_capture.py" probe \
    --out "$out" --seeds 1 --wrist-cam-pitch-deg "$pitch" --eps-velocity 0.001 \
    --arm-stiffness 1.25e6 --arm-damping 2500 \
    2>&1 | awk 'BEGIN {RS = "[\r\n]+"} $0 !~ /^Step +[0-9]+/ {print; fflush()}' || rc=$?

result=$(python3 - "$out/capture_result.json" <<'PY'
import json
import sys

try:
    with open(sys.argv[1]) as stream:
        result = json.load(stream)
except (OSError, ValueError):
    print("capture emitted no result")
else:
    print(result.get("error", "PASS" if result.get("frames") == 18 else "capture is incomplete"))
PY
)
if [[ "$rc" != 0 || "$result" != PASS ]]; then
    failure="exit $rc, $result; see capture.log"
    exit 1
fi
printf 'PASS 18 frames\n' > "$out/.capture_status.tmp"
mv "$out/.capture_status.tmp" "$out/CAPTURE_DONE"
failure=""
