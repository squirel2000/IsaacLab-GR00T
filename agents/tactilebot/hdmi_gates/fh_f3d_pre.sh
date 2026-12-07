#!/usr/bin/env bash
# Run from any directory. --dry-run prints all ten plans without creating the output tree.
set -euo pipefail
cd "$(dirname "${BASH_SOURCE[0]}")/.."

out="$PWD/var/hdmi_gates/skill/fh_f3d_pre"
common=(--fh-program vision_entry --wrist-cam-pitch-deg 9 --fh-slide-approach-sign -1
        --fh-slide-record-motion --fh-diag-log --fh-agent l1)
episodes=(
    '1 o0.5_d90_t0'
    '1 o1_d180_t0'
    '1 o1.5_d0_t0'
    '1 o0_t1_d0'
    '1 o0_t1_d180'
    '1 o1_d45_t1_d225'
    '1 o0_t1.5_d0'
    '2 o0_t1.5_d0'
    '3 o0_t1.5_d0'
    '1 o2_d0_t0'
)
export HDMI_MAX_CONCURRENT=1 OMP_NUM_THREADS=4 OPENBLAS_NUM_THREADS=1
runner=(/home/asus/miniforge3/envs/env_gr00t/bin/python -B hdmi_gates/fh_f1_run.py)

dry=()
if [[ ${1:-} == --dry-run && $# == 1 ]]; then
    dry=(--dry-run)
elif (( $# )); then
    printf 'Usage: %s [--dry-run]\n' "$0" >&2
    exit 2
else
    mkdir -p "$out"
    exec 9>"$out/.launcher.lock"
    flock -n 9
    finish() {
        local rc=$? status=DONE
        if (( rc != 0 )); then status="FAIL rc=$rc"; fi
        printf '%s\n' "$status" > "$out/STATUS.tmp"
        mv "$out/STATUS.tmp" "$out/STATUS"
    }
    trap finish EXIT
    trap 'exit 143' TERM
    trap 'exit 130' INT
fi

for spec in "${episodes[@]}"; do
    read -r seed condition <<< "$spec"
    args=(--output-root "$out/r$seed" --conditions "$condition" --fh-args "${common[@]}" --seeds "$seed")
    if (( ${#dry[@]} )); then
        "${runner[@]}" --dry-run "${args[@]}"
    else
        # timeout owns this episode's process group, including the simulator.
        timeout --signal=KILL 75m "${runner[@]}" "${args[@]}"
    fi
done
