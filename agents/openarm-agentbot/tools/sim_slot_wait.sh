#!/usr/bin/env bash
# Wait for a free simulator slot on this machine before starting an Isaac Sim / Kit process.
#   tools/sim_slot_wait.sh [max_wait_s]   (exit 0 = slot free, 1 = gave up)
# A slot is free when, for SETTLE_S seconds in a row:
#   - no Isaac / Kit python process younger than RECENT_S s exists (a new Kit app takes 60-90 s to show up in
#     nvidia-smi, so two launchers that only look at the GPU can start together: 2026-12-08, 3 sims, 19 GB swap);
#   - MemAvailable >= MIN_RAM_GB and GPU free memory >= MIN_GPU_GB.
set -u
MAX_WAIT=${1:-7200}
RECENT_S=${RECENT_S:-150}
MIN_RAM_GB=${MIN_RAM_GB:-12}
MIN_GPU_GB=${MIN_GPU_GB:-12}
SETTLE_S=${SETTLE_S:-30}
PATTERN='python.*(isaac|IsaacLab|UniVTAC|isaacsim|openarm_agent|hdmi_skill|data_collect_agent)'

free_now() {
    local young ram gpu
    young=$(ps -eo pid,etimes,args | awk -v s="$RECENT_S" -v me=$$ 'NR>1 && $2<s && $1!=me' | grep -E "$PATTERN" | grep -v -E 'grep|sim_slot_wait' | wc -l)
    ram=$(awk '/MemAvailable/ {printf "%d", $2/1048576}' /proc/meminfo)
    gpu=$(nvidia-smi --query-gpu=memory.free --format=csv,noheader,nounits | head -1 | awk '{printf "%d", $1/1024}')
    echo "young=$young ram_avail=${ram}GB gpu_free=${gpu}GB"
    [ "$young" -eq 0 ] && [ "$ram" -ge "$MIN_RAM_GB" ] && [ "$gpu" -ge "$MIN_GPU_GB" ]
}

start=$(date +%s)
ok_since=""
while :; do
    if state=$(free_now); then
        ok_since=${ok_since:-$(date +%s)}
        if [ $(( $(date +%s) - ok_since )) -ge "$SETTLE_S" ]; then
            echo "$(date '+%F %T') slot free ($state)"
            exit 0
        fi
    else
        ok_since=""
    fi
    if [ $(( $(date +%s) - start )) -ge "$MAX_WAIT" ]; then
        echo "$(date '+%F %T') gave up after ${MAX_WAIT}s ($state)"
        exit 1
    fi
    sleep 10
done
