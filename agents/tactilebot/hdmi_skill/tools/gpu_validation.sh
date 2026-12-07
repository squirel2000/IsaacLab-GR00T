#!/usr/bin/env bash
set -euo pipefail

tools_dir="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)"
tactilebot="$(cd -- "$tools_dir/../.." && pwd)"
stamp="$(date -u +%Y%m%dT%H%M%S)_$$"
relative="gpu_validation_$stamp"
root="$tactilebot/var/runs/$relative"
run="$tools_dir/run.sh"
names=(episode collect episode_record deploy act_only)
pids=()
exit_codes=()

echo "Estimated wall time: 35–50 minutes based on archived development run times, with allowance for A5 collection."
echo "Output: $root"
if [[ ${PRINT:-0} != 1 ]]; then
    mkdir -p -- "$root"
fi

launch() {
    local index=$1 name=$2
    shift 2
    if [[ ${PRINT:-0} == 1 ]]; then
        "$run" "$@" --out "$relative/$name"
        return
    fi
    if (( index > 0 )); then
        sleep 120
    fi
    if (( index >= 2 )); then
        local previous=$((index - 2))
        exit_codes[previous]=0
        wait "${pids[previous]}" || exit_codes[previous]=$?
    fi
    "$run" "$@" --out "$relative/$name" > "$root/$name.log" 2>&1 &
    pids[index]=$!
}

launch 0 "${names[0]}" episode --slot 1
launch 1 "${names[1]}" collect --episodes 1 --nominal --seed-base 2100000000
launch 2 "${names[2]}" episode --slot 1 --record
# The CLI default rollout starts at development seed 2100020000 for both modes.
launch 3 "${names[3]}" rollout --mode deploy --episodes 1 --record
launch 4 "${names[4]}" rollout --mode act_only --episodes 1 --record
if [[ ${PRINT:-0} == 1 ]]; then
    exit 0
fi
for index in 3 4; do
    exit_codes[index]=0
    wait "${pids[index]}" || exit_codes[index]=$?
done

conda_bin="${CONDA_EXE:-conda}"
if ! command -v "$conda_bin" >/dev/null && [[ -x "$HOME/miniforge3/bin/conda" ]]; then
    conda_bin="$HOME/miniforge3/bin/conda"
fi
CUDA_VISIBLE_DEVICES='' "$conda_bin" run --no-capture-output -n UniVTAC-isaac51 \
    python -I -B "$tools_dir/gpu_summary.py" "$root" "${exit_codes[@]}"
