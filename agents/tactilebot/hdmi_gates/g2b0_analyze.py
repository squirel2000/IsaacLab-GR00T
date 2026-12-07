"""G2b-0: is the static-hold force chatter real plug motion, or noise of the force estimate?

    python g2b0_analyze.py [--data var/hdmi_gates/g2b0/sweep] [--out var/hdmi_gates/g2b0/g2b0_report.json]

Per grasp-depth setting, over the static hold (no external contact):
  force    summed gel force from the attachment springs (Fw, raw / Ff, 0.2 s mean) and from IPC contacts (F)
  markers  per-step marker displacement field and press depth; their step-to-step change vs the force change
  motion   plug pose in the gripper-centre frame (privileged): does the plug actually move when the force jumps?
  slip     in-hand drift over the transport move
Gates (G2b-0): static force p95 < 2 N, or markers/press depth quiet enough to replace it; slip < 0.5 mm.
"""

import argparse
import glob
import json
from collections import defaultdict
from pathlib import Path

import numpy as np
from scipy.spatial.transform import Rotation

ROOT = Path(__file__).resolve().parents[1] / "var/hdmi_gates/g2b0"


def rel_pose(prism, gc):
    """Plug pose in the gripper-centre frame: (xyz [mm], rotvec [deg])."""
    quat = lambda q: Rotation.from_quat(np.roll(q[3:], -1))  # poses are (x, y, z, qw, qx, qy, qz)
    Rg, Rp = quat(gc), quat(prism)
    p = Rg.inv().apply(np.asarray(prism[:3]) - gc[:3]) * 1000
    return p, np.rad2deg((Rg.inv() * Rp).as_rotvec())


from g2_nonlinear import marker_grid  # noqa: E402  (marker order changes between frames; sort by reference)


def marker_disp(m):
    return marker_grid(m).reshape(-1, 2)


def episode(s) -> dict:
    hold = s["hold"]
    Fw = np.array([np.add(r["Fw_left"], r["Fw_right"]) for r in hold])
    Ff = np.array([np.add(r["Ff_left"], r["Ff_right"]) for r in hold])
    Fc = np.array([np.add(r["F_left"], r["F_right"]) for r in hold])
    nw, nf, nc = (np.linalg.norm(a, axis=1) for a in (Fw, Ff, Fc))
    out = {"grip_N": float(np.mean([abs(r["Fw_left"][1]) for r in hold])),
           "Fw_p95_N": float(np.percentile(nw, 95)), "Fw_max_N": float(nw.max()), "Fw_chatter_frac": float((nw > 3).mean()),
           "Ff_p95_N": float(np.percentile(nf, 95)), "Fc_p95_N": float(np.percentile(nc, 95)),
           "slip_mm": s["slip"]["slip_mm"], "slip_deg": s["slip"]["slip_deg"]}
    rp = [rel_pose(np.asarray(r["prism"]), np.asarray(r["gc"])) for r in hold]
    P = np.array([p for p, _ in rp])
    A = np.array([a for _, a in rp])
    G = np.array([r["gc"][:3] for r in hold]) * 1e6
    v = np.r_[0.0, np.linalg.norm(np.diff(G, axis=0), axis=1)]  # gripper-centre travel per step [um]
    still, moving = v < 20, v >= 20
    sec = 120
    out.update({"gc_travel_p2p_mm": float(np.ptp(G, axis=0).max() / 1000), "gc_step_p95_um": float(np.percentile(v, 95)),
                "Fw_p95_still_N": float(np.percentile(nw[still], 95)) if still.any() else None,
                "Fw_p95_moving_N": float(np.percentile(nw[moving], 95)) if moving.any() else None,
                "Fw_p95_first_s_N": float(np.percentile(nw[:sec], 95)), "Fw_p95_last_s_N": float(np.percentile(nw[-sec:], 95)),
                "gc_p2p_last_s_mm": float(np.ptp(G[-sec:], axis=0).max() / 1000),
                "corr_F_gcstep": float(np.corrcoef(nw, v)[0, 1])})
    out["plug_pos_std_um"] = float(np.linalg.norm(P - P.mean(0), axis=1).std() * 1000)
    out["plug_pos_p2p_um"] = float(np.ptp(np.linalg.norm(P - P.mean(0), axis=1)) * 1000)
    out["plug_rot_p2p_deg"] = float(np.ptp(np.linalg.norm(A - A.mean(0), axis=1)))
    tac = s.get("hold_tactile") or []
    if tac:
        D = np.array([[marker_disp(f[side]["marker"]) for side in ("left", "right")] for f in tac])  # T, 2, 63, 2
        pd = np.array([[f[side]["press_depth_sum"] for side in ("left", "right")] for f in tac])
        dD = np.linalg.norm(np.diff(D, axis=0), axis=-1).mean(axis=(1, 2))  # mean marker step change per step
        dF = np.abs(np.diff(nw[: len(tac)]))
        out.update({
            "marker_step_change_mean": float(dD.mean()), "marker_step_change_p95": float(np.percentile(dD, 95)),
            "marker_disp_mean": float(np.linalg.norm(D, axis=-1).mean()),
            "marker_jitter_rel": float(np.percentile(dD, 95) / max(np.linalg.norm(D, axis=-1).mean(), 1e-9)),
            "press_sum_cv": float((pd.sum(1).std() / max(pd.sum(1).mean(), 1e-9))),
            "corr_dF_dMarker": float(np.corrcoef(dF, dD[: len(dF)])[0, 1]) if dF.std() > 0 and dD.std() > 0 else None,
        })
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--data", type=Path, default=ROOT / "sweep")
    ap.add_argument("--out", type=Path, default=ROOT / "g2b0_report.json")
    a = ap.parse_args()
    by = defaultdict(list)
    for p in sorted(glob.glob(str(a.data / "grasp_*.npy"))):
        s = np.load(p, allow_pickle=True)[0]
        e = episode(s)
        e["file"] = Path(p).name
        by[s.get("grasp_depth_mm")].append(e)
    rep = {}
    for d, eps in sorted(by.items(), key=lambda kv: kv[0]):
        keys = [k for k in eps[0] if k != "file" and all(isinstance(e.get(k), (int, float)) for e in eps)]
        rep[str(d)] = {"n": len(eps), "median": {k: float(np.median([e[k] for e in eps])) for k in keys},
                       "max": {k: float(np.max([e[k] for e in eps])) for k in keys}, "episodes": eps}
        print(f"depth {d} mm  n={len(eps)}  " + "  ".join(f"{k}={rep[str(d)]['median'][k]:.3g}" for k in keys), flush=True)
    json.dump(rep, open(a.out, "w"), indent=1)


if __name__ == "__main__":
    main()
