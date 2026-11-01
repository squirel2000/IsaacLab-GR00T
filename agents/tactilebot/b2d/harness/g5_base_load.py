"""G5 step 1 (operational): the formal base model loads with the official class; print what was loaded."""
import sys
from pathlib import Path

import yaml

B2D = Path("/home/asus/Gits/IsaacLab-GR00T/engines/sim/b2d")
sys.path.insert(0, str(B2D / "Bench2Dex"))
sys.path.insert(0, str(B2D / "Bench2Dex/policy/GR00T_n15_Tactile_Cross/src"))
cfg = yaml.safe_load((B2D / "Bench2Dex/policy/GR00T_n15_Tactile_Cross/deploy_policy.yml").read_text())
path = cfg["base_model_path"]
print("deploy_policy.yml base_model_path:", path)
sys.path.insert(0, str(Path(__file__).resolve().parent))
from b2d_fetch import verify_base_model  # noqa: E402

info = verify_base_model(Path(path))
print("verify_base_model: snapshot", info["snapshot"], "matches_author_snapshot", info["matches_author_snapshot"])
import torch  # noqa: E402
from gr00t.model.gr00t_n1 import GR00T_N1_5  # noqa: E402

model = GR00T_N1_5.from_pretrained(pretrained_model_name_or_path=path, tune_llm=False, tune_visual=False,
                                   tune_projector=True, tune_diffusion_model=True)
n = sum(p.numel() for p in model.parameters())
print("loaded:", type(model).__name__, f"params={n / 1e9:.2f}B", "dtype", next(model.parameters()).dtype)
print("config model_type:", getattr(model.config, "model_type", None), "| action_head use_tactile:",
      getattr(model.action_head.config, "use_tactile", None))
print("action_head action_horizon/action_dim:", model.action_head.config.action_horizon, model.action_head.config.action_dim)
print("LOAD_OK")
