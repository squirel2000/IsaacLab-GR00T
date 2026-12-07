"""Plot the backfilled left/right gel force and torque of one insert_HDMI episode in the wrist frame.

The replayed ``tactile/<side>/force|torque`` are world-frame; ``embodiment/ee`` is the
end-effector pose in the robot base frame, which coincides with the world here (root at
the origin, identity rotation; checked by the probe). Writes <out>.png and <out>.json.

    python plot_backfill.py <merged.hdf5> <out_stem> [--fps 60]
"""

import argparse
import json

import h5py
import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
from scipy.spatial.transform import Rotation


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("hdf5")
    ap.add_argument("out")
    ap.add_argument("--fps", type=float, default=60.0)
    a = ap.parse_args()
    with h5py.File(a.hdf5, "r") as f:
        ee = f["embodiment/ee"][:]
        step = f["step"][:]
        atom = f["atom/id"][:]
        data = {s: {k: f[f"tactile/{s}_tactile/{k}"][:] for k in ("force", "torque")} for s in ("left", "right")}
    R = Rotation.from_quat(ee[:, [4, 5, 6, 3]])  # wxyz -> xyzw
    t = (step - step[0]) / 120.0  # control steps at 120 Hz (physical 120 Hz, saved every 2nd step)
    changes = [t[i] for i in range(1, len(atom)) if atom[i] != atom[i - 1]]
    wrist = {s: {k: R.inv().apply(v) for k, v in d.items()} for s, d in data.items()}
    wrist["sum"] = {k: wrist["left"][k] + wrist["right"][k] for k in ("force", "torque")}
    colors = {"x": "#d1495b", "y": "#2e86ab", "z": "#3b8b5a"}
    fig, axes = plt.subplots(2, 3, figsize=(15, 7), sharex=True)
    for j, side in enumerate(("left", "right", "sum")):
        for i, (k, unit) in enumerate((("force", "N"), ("torque", "N·m"))):
            ax = axes[i, j]
            for c, name in enumerate("xyz"):
                ax.plot(t, wrist[side][k][:, c], color=colors[name], lw=1.4, label=name)
            for c in changes:
                ax.axvline(c, color="#999999", lw=0.8, ls=":")
            ax.set_title(f"{side} {k} (wrist frame)")
            ax.set_ylabel(unit)
            ax.grid(alpha=0.3)
            if i == 1:
                ax.set_xlabel("time [s] (recorded episode)")
    axes[0, 0].legend(loc="best")
    fig.suptitle("insert_HDMI demo #1 - replay backfill, gel contact wrench")
    fig.tight_layout()
    fig.savefig(a.out + ".png", dpi=130)
    summ = {}
    for side in ("left", "right", "sum"):
        F = wrist[side]["force"]
        T = wrist[side]["torque"]
        summ[side] = {
            "F_peak_abs_N": np.abs(F).max(0).round(3).tolist(),
            "F_norm_peak_N": float(np.linalg.norm(F, axis=1).max()),
            "F_median_N": np.median(F, 0).round(3).tolist(),
            "T_peak_abs_Nm": np.abs(T).max(0).round(4).tolist(),
            "t_peak_s": float(t[np.argmax(np.linalg.norm(F, axis=1))]),
        }
    summ["n_frames"] = len(t)
    summ["atom_change_s"] = [round(float(c), 3) for c in changes]
    json.dump(summ, open(a.out + ".json", "w"), indent=1)
    np.savez(a.out + ".npz", t=t, **{f"{s}_{k}": wrist[s][k] for s in wrist for k in ("force", "torque")})
    print(json.dumps(summ, indent=1))


if __name__ == "__main__":
    main()
