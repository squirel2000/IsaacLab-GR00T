#!/bin/bash
# 11-17: after the eps 3e-3 transfer collection: transfer eval (full_v2 -> eps3_transfer), then a 3-episode G3 tactile smoke.
cd "$(dirname "$0")/.."
while kill -0 2685511 2>/dev/null; do sleep 30; done
export OMP_NUM_THREADS=4
conda run -n env_gr00t python hdmi_gates/g2b_analyze.py --data var/hdmi_gates/g2b/full_v2 --test-data var/hdmi_gates/g2b/eps3_transfer \
  --out var/hdmi_gates/g2b/analysis/eps3_transfer/report.json --models gbm --no-window-events > var/hdmi_gates/g2b/analysis/eps3_transfer.log 2>&1
hdmi_gates/g3_run.sh tactile 0 3 var/hdmi_gates/g3/smoke > var/hdmi_gates/g3/smoke_tactile.log 2>&1
echo CHAIN_DONE
