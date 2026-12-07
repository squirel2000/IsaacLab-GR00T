#!/bin/bash
# HDMI G0b tare reruns -> eps 0.1 395 g / 1 kg -> G1 blind sweep, one Isaac process at a time.
# Start only when told the GPU is free. Each job waits until fewer than 2 Isaac/kit python
# processes hold the GPU, and is skipped if its results.json exists (rerun-safe).
#   nohup bash agents/tactilebot/hdmi_gates/gpu_queue.sh > agents/tactilebot/var/hdmi_gates/gpu_queue.log 2>&1 &
cd "$(dirname "$0")/.."
OUT=var/hdmi_gates
gpu_busy() { [ "$(nvidia-smi --query-compute-apps=process_name --format=csv,noheader | grep -ci 'python\|kit')" -ge 2 ]; }
run() {  # run <out_dir> <args...>
  local out=$1; shift
  [ -f "$out/results.json" ] && { echo "SKIP $out"; return; }
  while gpu_busy; do sleep 30; done
  echo "START $out $(date +%T)"
  bash hdmi_gates/run_lab.sh "$@" --out "$out" > "$out.log" 2>&1
  echo "END $out rc=$? tracebacks=$(grep -c Traceback "$out.log")"
}
mkdir -p $OUT/g0b/b $OUT/g1
for m in 100 395 1000; do run $OUT/g0b/b/w${m}_e1e-3 weight --seeds 0 --mass-g $m --eps-velocity 1e-3; done
for m in 395 1000; do run $OUT/g0b/b/w${m}_e0.1 weight --seeds 0 --mass-g $m --eps-velocity 0.1; done
# G1: blind straight push, slot estimate = truth + noise (random direction per seed), nominal in-hand pose assumed
for n in 1 2 3; do
  run $OUT/g1/blind_n$n blind --seeds 0 --eps-velocity 1e-3 --noise-mm $n --grasp-rot-deg -10 -5 0 5 10 --grasp-dx-mm -2 0 2
done
echo QUEUE_DONE
