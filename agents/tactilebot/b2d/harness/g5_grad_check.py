"""G5 (operational, run on the training box): after a short real training run, do tactile modules get gradients, and is the tactile path alive?

Loads the final model written by the official train.sh smoke run, builds the official HDF5-native dataset (small subset),
collates real samples that DO have contact with the official collator, runs one forward + backward in train mode and reports
per-module gradient statistics. Read-only on the model (no optimizer step, nothing saved).
Usage: python g5_grad_check.py <model_dir> <subset_dir> [--gpu-index N]
"""
from __future__ import annotations

import argparse
import re
import sys
from collections import defaultdict
from pathlib import Path

import numpy as np
import torch

B2D = Path("/data/VLA/tingying/b2d")
sys.path.insert(0, str(B2D / "Bench2Dex"))
sys.path.insert(0, str(B2D / "Bench2Dex/policy/GR00T_n15_Tactile_Cross/src"))
sys.path.insert(0, str(B2D / "Bench2Dex/policy/GR00T_n15_Tactile_Cross"))

GROUPS = ["tactile_encoder", "tactile_cross_attn", "tactile_query_norm", "tactile_key_norm"]


def group_of(name: str) -> str:
    for g in GROUPS:
        if f".{g}." in name or name.startswith(g + "."):
            return g
    if "action_head" in name:
        return "action_head(other)"
    return "backbone"


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("model_dir", type=Path)
    ap.add_argument("subset_dir", type=Path)
    ap.add_argument("--n", type=int, default=4)
    args = ap.parse_args()

    from gr00t.experiment.data_config import load_data_config
    from gr00t.model.gr00t_n1 import GR00T_N1_5
    from gr00t.model.transforms import DefaultDataCollator
    from gr00t_hdf5_dataset import build_hdf5_dataset

    scene = (B2D / "Bench2Dex/scenes/06_fruit_bowl_loading.yaml").read_text()
    prompt = re.search(r"^description:\s*(.*)$", scene, re.M).group(1).strip().strip('"')
    cfg = load_data_config("policy.GR00T_n15_Tactile_Cross.gr00t_dex2bench_config:Dex2BenchGR00TDataConfig")
    ds = build_hdf5_dataset(
        input_dir=args.subset_dir,
        camera_map={"stereo_left": "cam_stereo_left", "stereo_right": "cam_stereo_right",
                    "right_wrist": "cam_wrist_right", "left_wrist": "cam_wrist_left"},
        modality_configs=cfg.modality_config(), transforms=cfg.transform(), embodiment_tag="new_embodiment",
        prompt=prompt, use_active_dof=True, robot_key="multi_ur5_rh56dfx_with_flange", state_dim=24, action_dim=24,
        truncate_at_homing=True, tactile_height=240, tactile_width=240)
    picked = []
    for i in range(0, len(ds), 3):
        item = ds[i]
        if (np.asarray(item["tactile"]) > 0).any():
            picked.append(item)
        if len(picked) >= args.n:
            break
    print("samples with contact picked:", len(picked), "of requested", args.n)
    assert picked, "no contact sample found"
    batch = DefaultDataCollator()(picked)
    print("batch tactile:", tuple(batch["tactile"].shape), batch["tactile"].dtype,
          "max", float(batch["tactile"].max()), "| action", tuple(batch["action"].shape))

    model = GR00T_N1_5.from_pretrained(str(args.model_dir), tune_llm=False, tune_visual=False,
                                       tune_projector=True, tune_diffusion_model=True).cuda().train()
    ah = model.action_head
    print("use_tactile:", ah.config.use_tactile, "| fusion:", ah.config.tactile_fusion_stage,
          "| dropout:", ah.config.tactile_dropout_prob)
    w = ah.tactile_cross_attn.out_proj.weight
    print(f"tactile_cross_attn.out_proj.weight: |w| max {float(w.abs().max()):.3e} (zero-initialised in the official code; non-zero means it was trained)")

    results = []
    for trial in range(3):                     # tactile dropout is random: repeat until the tactile path was active
        model.zero_grad(set_to_none=True)
        with torch.autocast("cuda", dtype=torch.bfloat16):      # the official run trains with bf16=True (autocast over fp32 master weights)
            out = model(batch)
        loss = out["loss"]
        loss.backward()
        stats = defaultdict(lambda: {"params": 0, "trainable": 0, "with_grad": 0, "nonzero_grad": 0, "grad_sq": 0.0})
        for n, p in model.named_parameters():
            s = stats[group_of(n)]
            s["params"] += 1
            s["trainable"] += int(p.requires_grad)
            if p.grad is not None:
                s["with_grad"] += 1
                g = float(p.grad.float().norm())
                s["nonzero_grad"] += int(g > 0)
                s["grad_sq"] += g * g
        results.append((float(loss), dict(stats)))
        print(f"--- trial {trial}: loss {float(loss):.4f} finite={bool(torch.isfinite(loss))}")
        for g in GROUPS + ["action_head(other)", "backbone"]:
            s = stats.get(g)
            if s:
                print(f"  {g:22s} params {s['params']:4d} trainable {s['trainable']:4d} with_grad {s['with_grad']:4d} "
                      f"nonzero {s['nonzero_grad']:4d} grad_norm {s['grad_sq'] ** 0.5:.4e}")
    ok_enc = any(r[1].get("tactile_encoder", {}).get("nonzero_grad", 0) > 0 for r in results)
    ok_att = any(r[1].get("tactile_cross_attn", {}).get("nonzero_grad", 0) > 0 for r in results)
    ok_loss = all(np.isfinite(r[0]) for r in results)
    print(f"RESULT finite_loss={ok_loss} tactile_encoder_has_grad={ok_enc} tactile_cross_attn_has_grad={ok_att}")
    print("GRAD_CHECK_DONE")


if __name__ == "__main__":
    main()
