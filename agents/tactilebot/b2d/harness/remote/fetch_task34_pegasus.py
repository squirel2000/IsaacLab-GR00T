"""Pegasus: fetch Bench2Dex task 34 (fridge_wine_interhand_pour, UR5+RH5DG2) replay-generalization data only (about 18 GB), verify every hdf5 opens."""
import time
from pathlib import Path
import h5py
from huggingface_hub import snapshot_download

TASK = "34_fridge_wine_interhand_pour"
dd = Path("/data/VLA/tingying/b2d/teleopdata")
t0 = time.time()
for attempt in range(12):
    try:
        snapshot_download("Bench2Dex/teleopdata", repo_type="dataset", allow_patterns=[f"dataset/{TASK}/replay-generalization/*"],
                          local_dir=str(dd), max_workers=3)
        break
    except Exception as e:
        print("retry", attempt, type(e).__name__, str(e)[:120], flush=True)
        time.sleep(330 if "429" in str(e) else 30)
rd = dd / "dataset" / TASK / "replay-generalization"
fs = sorted(rd.glob("episode_*.hdf5"))
bad = []
for f in fs:
    try:
        with h5py.File(f, "r") as h:
            assert h["robot/tactile/meta/site_names"].shape[0] > 0 and h["robot/qpos"].shape[0] > 0
    except Exception as e:
        bad.append((f.name, type(e).__name__))
print(f"PEGASUS_TASK34_DONE files={len(fs)} bad={bad} seconds={time.time() - t0:.0f}", flush=True)
