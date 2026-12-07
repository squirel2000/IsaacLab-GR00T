#!/usr/bin/env bash
set -eu
cd "$(dirname "$0")/.."
out=var/hdmi_gates/skill/fh_f2_r8b_smoke
finish() {
    rc=$?
    if (( rc == 0 )); then
        printf 'DONE\n' > "$out/STATUS.tmp"
    else
        reason=$(tail -n 1 "$out/chain.log" | cut -c1-900)
        printf 'FAIL:%s (exit %s)\n' "$reason" "$rc" > "$out/STATUS.tmp"
    fi
    mv "$out/STATUS.tmp" "$out/STATUS"
}
trap finish EXIT
trap 'exit 143' TERM
trap 'exit 130' INT
export HDMI_MAX_CONCURRENT=1 OMP_NUM_THREADS=4 OPENBLAS_NUM_THREADS=1
conda run --no-capture-output -n env_gr00t python -B hdmi_gates/fh_f2_r8b_smoke.py
