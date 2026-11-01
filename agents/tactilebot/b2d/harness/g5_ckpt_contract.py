"""G5 step 6 (operational): the saved checkpoint carries the tactile contract and reloads; compare with the dataset schema."""
import importlib.util
import json
import sys
from pathlib import Path

import h5py

import os
B2D = Path(os.environ.get("B2D_ROOT", "/home/asus/Gits/IsaacLab-GR00T/engines/sim/b2d"))
sys.path.insert(0, str(B2D / "Bench2Dex"))
sys.path.insert(0, str(B2D / "Bench2Dex/policy/GR00T_n15_Tactile_Cross/src"))
spec = importlib.util.spec_from_file_location("tactile_io", B2D / "Bench2Dex/policy/GR00T_n15_Tactile_Cross/tactile_io.py")
tio = importlib.util.module_from_spec(spec); sys.modules["tactile_io"] = tio; spec.loader.exec_module(tio)

ckpt = Path(sys.argv[1])
ep = B2D / "teleopdata/dataset/06_fruit_bowl_loading/replay-generalization/episode_000000.hdf5"
cfg = json.loads((ckpt / "config.json").read_text())
ah = cfg.get("action_head_cfg", cfg)
keys = ["use_tactile", "tactile_num_sites", "tactile_site_names", "tactile_native_height", "tactile_native_width",
        "tactile_depth_key", "tactile_depth_unit", "tactile_d_max_m", "tactile_resolution_step",
        "tactile_fusion_stage", "tactile_grid_size", "tactile_dropout_prob", "action_horizon", "action_dim"]
missing = [k for k in keys if k not in ah]
for k in keys:
    print(f"{k:26s} {ah.get(k)}")
print("missing keys:", missing)
sc = tio.read_tactile_checkpoint_schema(ckpt)
with h5py.File(ep) as f:
    sd = tio.read_tactile_schema(f, source=str(ep))
print("checkpoint schema == dataset schema:", sc == sd)
tio.validate_tactile_schema(sc, sd, source=str(ep))
print("validate_tactile_schema: OK")
