#!/usr/bin/env bash
# Run from any directory. --dry-run prints the 9 plans without creating episode directories.
set -euo pipefail
set +m
cd "$(dirname "${BASH_SOURCE[0]}")/.."

out="$PWD/var/hdmi_gates/skill/fh_f3b3/round3"
common=(--fh-program vision_entry --wrist-cam-pitch-deg 9 --fh-slide-approach-sign -1
        --fh-slide-record-motion --fh-diag-log)
episodes=(
    'escalate r1 o0_t1.5_d0'
    'escalate r2 o0_t1.5_d0'
    'escalate r3 o0_t1.5_d0'
    'full full o0.5_d90_t0'
    'full full o2_d0_t0'
    'full full o0_t1_d0'
    # 'full full o0_t1.5_d0'  # held back: tension case failed the prep3 rule-4 check (Claude 11-25 21:15)
    'full full o0_t1.5_d180'
    'full full o2_d45_t1.5_d225'
)
export HDMI_MAX_CONCURRENT=1 OMP_NUM_THREADS=4 OPENBLAS_NUM_THREADS=1

python_path=$(conda run -n env_gr00t python -B -c 'import sys; print(sys.executable)')
runner=("$python_path" -B hdmi_gates/fh_f1_run.py --owned-agent-episode)

if [[ ${1:-} == --dry-run && $# == 1 ]]; then
    for spec in "${episodes[@]}"; do
        read -r mode batch condition <<< "$spec"
        seed=1
        if [[ $mode == escalate ]]; then seed=${batch#r}; fi
        "${runner[@]}" --dry-run --output-root "$out/$batch" --conditions "$condition" \
            --fh-args "${common[@]}" --seeds "$seed" --fh-agent "$mode" --fh-agent-dir "$out/$batch/$condition/agent"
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
agent=
driver_pid=
sim_pid=
status=DONE

stop_driver() {
    if [[ -n $driver_pid ]]; then
        if [[ ! -e $agent/DONE ]]; then
            printf '{"termination":"sim_exited"}\n' > "$agent/DONE.tmp"
            mv "$agent/DONE.tmp" "$agent/DONE"
        fi
        kill -TERM "$driver_pid" 2>/dev/null || true
        wait "$driver_pid" 2>/dev/null || true
        driver_pid=
    fi
}

finish() {
    local rc=$?
    trap - EXIT
    trap '' TERM INT
    set +e
    if [[ -n $sim_pid ]]; then
        kill -KILL -- "-$sim_pid" 2>/dev/null || kill -KILL "$sim_pid" 2>/dev/null || true
        wait "$sim_pid" 2>/dev/null || true
    fi
    stop_driver
    if (( rc == 0 )) && [[ $status == DONE ]]; then
        "$python_path" -B -m hdmi_gates.fh_f3b3_summary "$out" --output "$out"
        local summary_rc=$?
        if (( summary_rc != 0 )); then
            rc=$summary_rc
            status="FAIL summary rc=$summary_rc"
        fi
    fi
    if (( rc != 0 )) && [[ $status == DONE ]]; then
        status="FAIL rc=$rc"
    fi
    printf '%s\n' "$status" > "$out/STATUS.tmp"
    mv "$out/STATUS.tmp" "$out/STATUS"
    exit "$rc"
}
trap finish EXIT
trap 'exit 143' TERM
trap 'exit 130' INT

completed_episode() {
    [[ -f $1/agent/DONE && ( -f $1/results.json || -f $1/attempt1/results.json ) ]]
}

failures=0
for index in "${!episodes[@]}"; do
    spec=${episodes[index]}
    read -r mode batch condition <<< "$spec"
    episode="$out/$batch/$condition"
    agent="$episode/agent"
    seed=1
    if [[ $mode == escalate ]]; then seed=${batch#r}; fi
    if completed_episode "$episode"; then
        continue
    fi

    probe_rc=0
    probe=$("$python_path" -B -m hdmi_gates.fh_agent_driver --probe) || probe_rc=$?
    if (( probe_rc == 3 )); then
        status="PAUSED usage_limit ${probe:-reset_at=unknown} next=$batch/$condition"
        exit 0
    fi
    if (( probe_rc != 0 )); then
        status="FAIL probe rc=$probe_rc next=$batch/$condition"
        exit "$probe_rc"
    fi
    if [[ -d $episode ]]; then
        mkdir -p "$out/.incomplete"
        archive=$(mktemp -d "$out/.incomplete/$batch.$condition.XXXXXXXX")
        mv "$episode" "$archive/"
    fi
    mkdir -p "$episode"
    mkdir "$agent"
    printf '%s\n' "$mode" > "$episode/mode"
    setsid "$python_path" -B -m hdmi_gates.fh_agent_driver "$agent" \
        </dev/null > "$agent/driver_process.log" 2>&1 &
    driver_pid=$!
    printf '%s\n' "$driver_pid" > "$agent/driver.pid"

    # GNU timeout owns a dedicated process group containing this episode's
    # runner and simulator tree. It uses SIGKILL at the 75-minute deadline.
    timeout --signal=KILL 75m "${runner[@]}" --output-root "$out/$batch" --conditions "$condition" \
        --fh-args "${common[@]}" --seeds "$seed" --fh-agent "$mode" --fh-agent-dir "$agent" \
        > "$episode/launcher.log" 2>&1 &
    sim_pid=$!
    printf '%s\n' "$sim_pid" > "$episode/sim.pid"
    rc=0
    wait "$sim_pid" || rc=$?
    if (( rc != 0 )); then
        # A runner error can return before its children exit.
        kill -KILL -- "-$sim_pid" 2>/dev/null || true
        (( failures += 1 ))
    fi
    printf '%s\n' "$rc" > "$episode/launcher.rc"
    sim_pid=
    stop_driver
    if [[ -f $agent/DONE ]] && jq -e '.termination == "agent_unavailable"' "$agent/DONE" >/dev/null; then
        reset=$(jq -r '.reset_at // "unknown"' "$agent/DONE")
        next="$batch/$condition"
        if completed_episode "$episode"; then
            next=none
            for later in "${episodes[@]:index+1}"; do
                read -r _ next_batch next_condition <<< "$later"
                candidate="$out/$next_batch/$next_condition"
                if completed_episode "$candidate"; then
                    continue
                fi
                next="$next_batch/$next_condition"
                break
            done
        fi
        status="PAUSED usage_limit reset_at=$reset next=$next"
        exit 0
    fi
done

if (( failures )); then
    status="FAIL $failures episode launcher(s) failed"
    exit 1
fi
