#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/.."
out=var/hdmi_gates/skill/fh_f3b1b
export CUDA_VISIBLE_DEVICES= OMP_NUM_THREADS=4 OPENBLAS_NUM_THREADS=1
if conda run --no-capture-output -n env_gr00t python -B -m hdmi_gates.fh_f3b1_dryrun --out "$out/run" --status "$out/RUN_STATUS"; then
    exit 0
else
    rc=$?
    if [[ ! -e "$out/RUN_STATUS" ]]; then
        printf 'FAILED: CPU dry run exited %s\n' "$rc" > "$out/RUN_STATUS"
    fi
    exit "$rc"
fi
