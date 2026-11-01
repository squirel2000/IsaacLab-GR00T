"""Fetch Bench2Dex task 34 (fridge_wine_interhand_pour, UR5+RH5DG2): official replay-generalization data + official ACT ckpt.
Network only. 3 workers (HF 429 limit); verifies file count and that every hdf5 opens."""
import os, sys, time
from pathlib import Path
import h5py
from huggingface_hub import snapshot_download

ROOT = Path("/home/asus/Gits/IsaacLab-GR00T")
TASK = "34_fridge_wine_interhand_pour"
EMB = "multi_ur5_rh5dg2_with_flange"
t0 = time.time()
ck = snapshot_download("Bench2Dex/policy_ckpt", allow_patterns=[f"34/{EMB}/act_active/*"],
                       local_dir=str(ROOT / "engines/sim/b2d/policy_ckpt"), max_workers=3)
print("ckpt done", time.time() - t0, flush=True)
dd = ROOT / "datasets/bench2dex/teleopdata"
for attempt in range(12):
    try:
        snapshot_download("Bench2Dex/teleopdata", repo_type="dataset",
                          allow_patterns=[f"dataset/{TASK}/replay-generalization/*"], local_dir=str(dd), max_workers=3)
        break
    except Exception as e:
        print("retry", attempt, type(e).__name__, str(e)[:120], flush=True); time.sleep(330 if "429" in str(e) else 30)
rd = dd / "dataset" / TASK / "replay-generalization"
fs = sorted(rd.glob("episode_*.hdf5"))
bad = []
for f in fs:
    try:
        with h5py.File(f, "r") as h:
            assert h["robot/tactile/meta/site_names"].shape[0] > 0 and h["robot/qpos"].shape[0] > 0
    except Exception as e:
        bad.append((f.name, type(e).__name__))
print(f"DATA_DONE files={len(fs)} bad={bad} seconds={time.time() - t0:.0f}", flush=True)
