"""G5 steps 3-4 (operational): build the official HDF5-native dataset exactly as train.sh/gr00t_finetune.py do and inspect one sample.

Run in env b2d_gr00t with PYTHONPATH=<Bench2Dex>/policy/GR00T_n15_Tactile_Cross/src:<Bench2Dex>. No model, no training.
"""
from __future__ import annotations

import re
import sys
from pathlib import Path

import numpy as np

B2D = Path("/home/asus/Gits/IsaacLab-GR00T/engines/sim/b2d")
SUBSET = Path("/home/asus/Gits/IsaacLab-GR00T/datasets/bench2dex/replay_check/subset3")
OFFICIAL = B2D / "teleopdata/dataset/06_fruit_bowl_loading/replay-generalization"
EXPECTED_SITES = ["right_thumb_pad", "right_index_pad", "right_middle_pad", "right_ring_pad", "right_little_pad",
                  "left_thumb_pad", "left_index_pad", "left_middle_pad", "left_ring_pad", "left_little_pad"]


def describe(v):
    if isinstance(v, np.ndarray):
        return f"ndarray shape={v.shape} dtype={v.dtype}"
    if hasattr(v, "shape"):
        return f"{type(v).__name__} shape={tuple(v.shape)} dtype={getattr(v, 'dtype', '?')}"
    if isinstance(v, (list, tuple)):
        return f"{type(v).__name__} len={len(v)} first={describe(v[0]) if v else None}"
    return f"{type(v).__name__}: {str(v)[:100]}"


def main() -> None:
    SUBSET.mkdir(parents=True, exist_ok=True)
    for i in range(3):
        link = SUBSET / f"episode_{i:06d}.hdf5"
        if not link.exists():
            link.symlink_to(OFFICIAL / f"episode_{i:06d}.hdf5")
    sys.path.insert(0, str(B2D / "Bench2Dex"))
    sys.path.insert(0, str(B2D / "Bench2Dex/policy/GR00T_n15_Tactile_Cross"))
    from gr00t.data.embodiment_tags import EmbodimentTag  # noqa: F401
    from gr00t.experiment.data_config import load_data_config
    from gr00t_hdf5_dataset import build_hdf5_dataset

    scene = (B2D / "Bench2Dex/scenes/06_fruit_bowl_loading.yaml").read_text()
    prompt = re.search(r"^description:\s*(.*)$", scene, re.M).group(1).strip().strip('"')
    cfg_cls = load_data_config("policy.GR00T_n15_Tactile_Cross.gr00t_dex2bench_config:Dex2BenchGR00TDataConfig")
    camera_map = {"stereo_left": "cam_stereo_left", "stereo_right": "cam_stereo_right",
                  "right_wrist": "cam_wrist_right", "left_wrist": "cam_wrist_left"}
    ds = build_hdf5_dataset(
        input_dir=SUBSET, camera_map=camera_map, modality_configs=cfg_cls.modality_config(),
        transforms=cfg_cls.transform(), embodiment_tag="new_embodiment", prompt=prompt,
        use_active_dof=True, robot_key="multi_ur5_rh56dfx_with_flange", state_dim=24, action_dim=24,
        truncate_at_homing=True, tactile_height=240, tactile_width=240)
    print("prompt:", prompt)
    print("samples:", len(ds), "| action_indices (horizon):", len(cfg_cls.action_indices), "| trajectory lengths:", ds.trajectory_lengths)
    print("tactile_site_names:", list(ds.tactile_site_names))
    print("tactile_output_shape:", ds.tactile_output_shape, "| schema:", ds.tactile_schema)
    assert list(ds.tactile_site_names) == EXPECTED_SITES, "site order differs from the official HDF5 order"

    item = ds[0]
    print("--- sample 0 ---")
    for k, v in item.items():
        print(f"{k:28s} {describe(v)}")
    tac = np.asarray(item["tactile"])
    print(f"tactile: shape={tac.shape} dtype={tac.dtype} min={tac.min():.4f} max={tac.max():.4f} "
          f"mean={tac.mean():.6f} nonzero_share={(tac > 0).mean():.6f}")
    assert tac.shape == (10, 1, 240, 240) and tac.dtype == np.float32
    assert np.isfinite(tac).all() and tac.min() >= 0.0 and tac.max() <= 1.0

    # find a sample that actually has contact and emulate batching of 2 -> [B,N,1,H,W]
    batch = [ds[i] for i in (0, len(ds) // 2)]
    stacked = np.stack([np.asarray(b["tactile"]) for b in batch])
    print("stacked tactile batch shape:", stacked.shape)
    assert stacked.shape == (2, 10, 1, 240, 240)
    contact_idx = None
    for i in range(0, len(ds), max(len(ds) // 200, 1)):
        t = np.asarray(ds[i]["tactile"])
        if (t > 0).any():
            contact_idx = i
            print(f"first sampled step with contact: idx={i} max={t.max():.4f} sites_with_contact="
                  f"{[EXPECTED_SITES[j] for j in range(10) if (t[j] > 0).any()]}")
            break
    print("contact sample found:", contact_idx is not None)
    print("SMOKE_OK")


if __name__ == "__main__":
    main()
