"""G6: does online tactile reach the policy and change its action?

Feeds recorded observations (real HDF5 frames, same format run_policy sends) through the official
deploy_policy.encode_obs + Dex2BenchGR00TPolicy.get_action, with a fixed torch seed per call:
  real vs real(repeat)  -> determinism noise floor
  real vs zero tactile  -> effect of tactile
  real vs tactile from a no-contact frame -> effect of tactile content
Usage (b2d_gr00t env, repo root on path via --b2d-root):
  python g6_tactile_ablation.py --ckpt <dir> --hdf5 <episode.hdf5> --b2d-root <Bench2Dex> --out <json> [--frames 6]
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

import cv2
import h5py
import numpy as np


def _decode(x) -> np.ndarray:
    return cv2.cvtColor(cv2.imdecode(np.frombuffer(bytes(x), np.uint8), cv2.IMREAD_COLOR), cv2.COLOR_BGR2RGB)


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--ckpt", required=True)
    ap.add_argument("--hdf5", required=True)
    ap.add_argument("--b2d-root", required=True, type=Path)
    ap.add_argument("--out", required=True, type=Path)
    ap.add_argument("--frames", type=int, default=6)
    args = ap.parse_args()
    sys.path.insert(0, str(args.b2d_root))
    sys.path.insert(0, str(Path(__file__).parent))

    import torch
    import yaml
    from robots.active_dof_utils import get_active_dof_info_for_hdf5, select_active
    import b2d_tactile as T
    from policy.GR00T_n15_Tactile_Cross import deploy_policy as dp

    cfg = yaml.safe_load((args.b2d_root / "policy/GR00T_n15_Tactile_Cross/deploy_policy.yml").read_text())
    cfg["model_path"] = args.ckpt
    policy = dp.get_model(cfg)

    f = h5py.File(args.hdf5, "r")
    names = [n.decode() if isinstance(n, bytes) else str(n) for n in f["robot/tactile/meta/site_names"][:]]
    d_max = float(f["robot/tactile/meta/max_distance_m"][()])
    depth = {n: f[f"robot/tactile/distance_along_normal_m/{n}"][:] for n in names}
    frac = np.max([T.contact_fraction(depth[n], d_max) for n in names], axis=0)
    adi = get_active_dof_info_for_hdf5(args.hdf5)   # runtime order, same as run_policy / training
    qpos_all = f["robot/qpos"][:]
    instruction = f["meta/instruction"][()]
    instruction = instruction.decode() if isinstance(instruction, bytes) else str(instruction)
    cams = {c: f[f"cameras/{c}/rgb"] for c in f["cameras"]}

    contact_idx = np.argsort(-frac)[: max(args.frames, 1)]
    quiet_idx = int(np.argmin(frac))
    zero_map = {n: np.zeros_like(depth[n][0], dtype=np.float32) for n in names}

    def obs_for(t: int, tactile_t: int | None, zero: bool = False) -> dict:
        tac = zero_map if zero else {n: depth[n][tactile_t if tactile_t is not None else t].astype(np.float32) for n in names}
        return {
            "joint_action": {"vector": select_active(qpos_all[t], adi).astype(np.float32)},
            "language": instruction,
            "observation": {c: {"rgb": _decode(ds[t])} for c, ds in cams.items()},
            "tactile": {"distance_along_normal_m": tac},
        }

    def act(obs: dict) -> np.ndarray:
        torch.manual_seed(0)
        np.random.seed(0)
        return policy.get_action(dp.encode_obs(obs))

    rows = []
    for t in map(int, contact_idx):
        a_real, a_rep = act(obs_for(t, None)), act(obs_for(t, None))
        a_zero, a_quiet = act(obs_for(t, None, zero=True)), act(obs_for(t, quiet_idx))
        scale = float(np.abs(a_real).mean()) + 1e-9
        rows.append({
            "frame": t, "contact_fraction": float(frac[t]),
            "repeat_diff": float(np.abs(a_real - a_rep).mean()),
            "zero_diff": float(np.abs(a_real - a_zero).mean()),
            "quiet_frame_diff": float(np.abs(a_real - a_quiet).mean()),
            "action_scale": scale,
        })
        print(rows[-1])
    out = {"ckpt": args.ckpt, "hdf5": args.hdf5, "rows": rows,
           "tactile_changes_action": bool(all(r["zero_diff"] > max(r["repeat_diff"], 1e-8) * 10 for r in rows)),
           "deterministic": bool(all(r["repeat_diff"] < 1e-6 for r in rows))}
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(json.dumps(out, indent=2) + "\n")
    print("tactile_changes_action:", out["tactile_changes_action"], "deterministic:", out["deterministic"])


if __name__ == "__main__":
    main()
