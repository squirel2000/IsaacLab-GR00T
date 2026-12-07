#!/usr/bin/env bash
# Launch through the detached watcher or run --dry-run to print four plans.
set -euo pipefail
set +m
cd "$(dirname "${BASH_SOURCE[0]}")/.."

out="$PWD/var/hdmi_gates/skill/fh_f3e/round1"
python_path=/home/asus/miniforge3/envs/env_gr00t/bin/python
runner=("$python_path" -B hdmi_gates/fh_f1_run.py --owned-agent-episode)
common=(--fh-program vision_entry --wrist-cam-pitch-deg 9 --fh-slide-approach-sign -1
        --fh-slide-record-motion --fh-diag-log --fh-agent escalate_l1)
episodes=('1 o0_t1.5_d0' '2 o0_t1.5_d0' '1 o0_t1_d0' '3 o0_t1.5_d0')
export HDMI_MAX_CONCURRENT=2 OMP_NUM_THREADS=4 OPENBLAS_NUM_THREADS=1

episode_args() {
    read -r seed condition <<< "$1"
    episode="$out/r$seed/$condition"
    agent="$episode/agent"
    args=(--output-root "$out/r$seed" --conditions "$condition"
          --fh-args "${common[@]}" --fh-agent-dir "$agent" --seeds "$seed")
}

if [[ ${1:-} == --dry-run && $# == 1 ]]; then
    for spec in "${episodes[@]}"; do
        episode_args "$spec"
        "${runner[@]}" --dry-run "${args[@]}"
    done
    exit 0
fi
if (( $# )); then
    printf 'Usage: %s [--dry-run]\n' "$0" >&2
    exit 2
fi

mkdir -p "$out"
exec 9>"$out/.launcher.lock"
flock -n 9
rm -f "$out/lane0.PAUSED" "$out/lane1.PAUSED"
workers=()
status=
finish() {
    local rc=$?
    trap - EXIT INT TERM
    local pid
    for pid in $(jobs -pr); do
        kill -TERM "$pid" 2>/dev/null || true
    done
    for pid in "${workers[@]}"; do
        wait "$pid" 2>/dev/null || true
    done
    if [[ -z $status ]]; then
        if (( rc == 0 )); then status=DONE; else status="FAIL rc=$rc"; fi
    fi
    printf '%s\n' "$status" > "$out/STATUS.tmp"
    mv "$out/STATUS.tmp" "$out/STATUS"
    exit "$rc"
}
trap finish EXIT
trap 'exit 143' TERM
trap 'exit 130' INT

archive_incomplete() {
    if [[ -d $episode ]]; then
        mkdir -p "$out/.incomplete"
        local archive
        archive=$(mktemp -d "$out/.incomplete/r$seed.$condition.XXXXXXXX")
        mv "$episode" "$archive/"
    fi
}

completed() {
    [[ -s $episode/attempt1/results.json && -s $agent/DONE && -f $episode/launcher.rc ]] &&
        [[ $(<"$episode/launcher.rc") == 0 ]] &&
        jq -e '.returncode == 0 and (.infrastructure_failure | not) and (.verification_failed | not)' \
            "$episode/attempt1/launch.json" >/dev/null &&
        jq -e '.termination != "agent_unavailable" and .termination != "sim_exited"' "$agent/DONE" >/dev/null
}

lane() {
    local index=$1 lane_index=$1 rc startup
    episode= agent= launch_pid= driver_pid=
    cleanup() {
        if [[ -n $launch_pid ]]; then
            kill -KILL -- "-$launch_pid" 2>/dev/null || kill -KILL "$launch_pid" 2>/dev/null || true
            wait "$launch_pid" 2>/dev/null || true
            launch_pid=
        fi
        if [[ -n $driver_pid ]]; then
            if [[ ! -f $agent/DONE ]]; then
                printf '{"termination":"sim_exited"}\n' > "$agent/DONE.tmp"
                mv "$agent/DONE.tmp" "$agent/DONE"
            fi
            kill -TERM "$driver_pid" 2>/dev/null || true
            wait "$driver_pid" 2>/dev/null || true
            driver_pid=
        fi
    }
    trap cleanup EXIT
    trap 'exit 143' TERM
    trap 'exit 130' INT
    for ((; index < ${#episodes[@]}; index += 2)); do
        episode_args "${episodes[index]}"
        if completed; then continue; fi
        if [[ -f $out/lane0.PAUSED || -f $out/lane1.PAUSED ]]; then return 0; fi
        for startup in 1 2; do
            archive_incomplete
            mkdir -p "$agent"
            printf '%s\n' escalate_l1 > "$episode/mode"
            setsid "$python_path" -B -m hdmi_gates.fh_agent_driver "$agent" \
                </dev/null > "$agent/driver_process.log" 2>&1 &
            driver_pid=$!
            printf '%s\n' "$driver_pid" > "$agent/driver.pid"
            timeout --signal=KILL 75m "${runner[@]}" "${args[@]}" > "$episode/launcher.log" 2>&1 &
            launch_pid=$!
            printf '%s\n' "$launch_pid" > "$episode/sim.pid"
            rc=0
            wait "$launch_pid" || rc=$?
            if (( rc == 0 )); then launch_pid=; fi
            printf '%s\n' "$rc" > "$episode/launcher.rc"
            cleanup

            if jq -e '.termination == "agent_unavailable"' "$agent/DONE" >/dev/null; then
                printf 'PAUSED usage_limit reset_at=%s\n' "$(jq -r '.reset_at // "unknown"' "$agent/DONE")" \
                    > "$out/lane$lane_index.PAUSED"
                return 0
            fi
            if completed; then break; fi
            # A missing result with no tool calls is a failed start even when the process exits 0.
            if (( startup == 2 )) || [[ -s $episode/attempt1/results.json || -s $agent/calls.jsonl ]]; then
                printf 'Episode failed r%s/%s (rc=%s, start=%s)\n' "$seed" "$condition" "$rc" "$startup" >&2
                return 1
            fi
        done
    done
}
for lane_index in 0 1; do
    # exec the function in the asynchronous subshell so this PID owns its EXIT cleanup.
    lane "$lane_index" &
    workers+=("$!")
done
failed=0
for pid in "${workers[@]}"; do
    wait "$pid" || failed=1
done
workers=()
if (( failed )); then exit 1; fi
for paused in "$out/lane0.PAUSED" "$out/lane1.PAUSED"; do
    if [[ -s $paused ]]; then status=$(<"$paused"); break; fi
done
