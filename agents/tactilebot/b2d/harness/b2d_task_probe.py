"""Probe how much tactile contact a Bench2Dex task has, from a few official replay episodes.
Downloads N episodes per task (replay-generalization), reports per-site fraction of frames with any contact_mask
and the number of sites with >1% contact frames. Network + CPU only. Deletes the probe episodes afterwards."""
import argparse, json, os, shutil, sys
import h5py
import numpy as np
from huggingface_hub import hf_hub_download

ap = argparse.ArgumentParser()
ap.add_argument("--tasks", nargs="+", required=True)
ap.add_argument("--episodes", type=int, default=3)
ap.add_argument("--out", required=True)
ap.add_argument("--tmp", default="/tmp/b2d_probe")
a = ap.parse_args()
res = {}
for t in a.tasks:
    sites, frames, robot = {}, 0, None
    for i in range(a.episodes):
        fn = f"dataset/{t}/replay-generalization/episode_{i:06d}.hdf5"
        try:
            p = hf_hub_download("Bench2Dex/teleopdata", fn, repo_type="dataset", local_dir=a.tmp)
        except Exception as e:
            print(t, i, "download failed:", type(e).__name__); continue
        with h5py.File(p, "r") as h:
            robot = h["meta/robot_key"][()]; robot = robot.decode() if isinstance(robot, bytes) else str(robot)
            names = [n.decode() if isinstance(n, bytes) else str(n) for n in h["robot/tactile/meta/site_names"][:]]
            T = h["robot/qpos"].shape[0]; frames += T
            for n in names:
                m = h[f"robot/tactile/contact_mask/{n}"]; c = 0
                for s in range(0, T, 64):
                    c += int(m[s:s + 64].reshape(min(64, T - s), -1).any(1).sum())
                sites[n] = sites.get(n, 0) + c
        os.remove(p)
    frac = {n: c / frames for n, c in sites.items()} if frames else {}
    res[t] = {"robot_key": robot, "frames": frames, "n_sites": len(frac),
              "sites_over_1pct": sum(v > 0.01 for v in frac.values()), "sites_over_5pct": sum(v > 0.05 for v in frac.values()),
              "total_contact_frac_sum": round(sum(frac.values()), 4), "per_site": {k: round(v, 4) for k, v in sorted(frac.items(), key=lambda kv: -kv[1])}}
    print(f"{t:36s} robot={robot} frames={frames} sites>1%={res[t]['sites_over_1pct']}/{len(frac)} sites>5%={res[t]['sites_over_5pct']} sum_frac={res[t]['total_contact_frac_sum']}", flush=True)
    json.dump(res, open(a.out, "w"), indent=1)
shutil.rmtree(a.tmp, ignore_errors=True)
