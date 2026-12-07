#!/usr/bin/env bash
# F3b-2: L0 (r8e, unchanged) on the 7 train stress cells (off route) + 2 F2 cells on the live `l0` route.
set -eu
base=agents/tactilebot
out="$base/var/hdmi_gates/skill/fh_f3b2"
mkdir -p "$out/stress" "$out/l0check"
finish() {
    rc=$?
    if (( rc == 0 )); then printf 'DONE\n' > "$out/STATUS.tmp"
    else printf 'FAIL rc=%s\n' "$rc" > "$out/STATUS.tmp"; fi
    mv "$out/STATUS.tmp" "$out/STATUS"
}
trap finish EXIT
trap 'exit 143' TERM
trap 'exit 130' INT
export HDMI_MAX_CONCURRENT=1 OMP_NUM_THREADS=4 OPENBLAS_NUM_THREADS=1
common=(--fh-program vision_entry --wrist-cam-pitch-deg 9 --fh-slide-approach-sign -1 --fh-slide-record-motion --fh-diag-log)
conda run --no-capture-output -n env_gr00t python "$base/hdmi_gates/fh_f1_run.py" --output-root "$out/stress" \
    --conditions o2_d0_t0 o2_d90_t0 o2_d180_t0 o2_d270_t0 o0_t1.5_d0 o0_t1.5_d180 o2_d45_t1.5_d225 \
    --fh-args "${common[@]}" > "$out/stress.log" 2>&1
conda run --no-capture-output -n env_gr00t python "$base/hdmi_gates/fh_f1_run.py" --output-root "$out/l0check" \
    --conditions o0.5_d90_t0 o0_t1_d90 \
    --fh-args "${common[@]}" --fh-agent l0 > "$out/l0check.log" 2>&1
