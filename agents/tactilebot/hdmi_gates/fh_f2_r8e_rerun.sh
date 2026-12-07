#!/usr/bin/env bash
set -eu
base=agents/tactilebot
out="$base/var/hdmi_gates/skill/fh_f2_r8e_rerun"
mkdir -p "$out"
finish() {
    rc=$?
    if (( rc == 0 )); then
        printf 'DONE\n' > "$out/STATUS.tmp"
    else
        reason=$(tail -1 "$out/chain.log" | cut -c1-900)
        printf 'FAIL rc=%s %s\n' "$rc" "$reason" > "$out/STATUS.tmp"
    fi
    mv "$out/STATUS.tmp" "$out/STATUS"
}
trap finish EXIT
trap 'exit 143' TERM
trap 'exit 130' INT
while [ ! -f "$base/var/hdmi_gates/skill/fh_f2_r8e_batch/STATUS" ]; do sleep 30; done
export HDMI_MAX_CONCURRENT=1 OMP_NUM_THREADS=4 OPENBLAS_NUM_THREADS=1
conda run --no-capture-output -n env_gr00t python "$base/hdmi_gates/fh_f1_run.py" \
    --output-root "$out" --conditions o0.5_d270_t0 \
    --fh-args --fh-program vision_entry --wrist-cam-pitch-deg 9 \
    --fh-slide-approach-sign -1 --fh-slide-record-motion --fh-diag-log
