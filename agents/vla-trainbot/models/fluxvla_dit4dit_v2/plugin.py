# agents/vla-trainbot/models/fluxvla_dit4dit_v2/plugin.py
"""FluxVLA DiT4DiT v2 TrainingPlugin -- the v1 DiT4DiT recipe plus train-only AugVideo,
train-only whole-vector state dropout (p=0.2) and a 20K-step schedule, with the overlay config
engines/vla/fluxvla_openarm/configs/dit4dit_openarm_o6_pourwater_v2.py.

Thin subclass of the shared FluxVLADiT4DiTPluginBase (harness/core/fluxvla_dit4dit_plugin.py):
slim pre-package, packaging, progress parsing and the FLUXVLA_DIT4DIT_BS/GRAD_CKPT knobs are
exactly fluxvla_dit4dit's. Only the overlay config and evalbot backend JSON differ.
Launch: python agents/vla-trainbot/trainbot.py run --model fluxvla_dit4dit_v2 --reset
"""
from __future__ import annotations

import sys
from pathlib import Path

_HERE = Path(__file__).resolve()
sys.path.insert(0, str(_HERE.parent.parent.parent / "harness" / "core"))
sys.path.insert(0, str(_HERE.parents[3] / "shared" / "tools" / "common"))
from fluxvla_dit4dit_plugin import FluxVLADiT4DiTPluginBase  # noqa: E402


class Plugin(FluxVLADiT4DiTPluginBase):
    model_key = "fluxvla_dit4dit_v2"
    fluxvla_config_rel = "engines/vla/fluxvla_openarm/configs/dit4dit_openarm_o6_pourwater_v2.py"
    eval_client_config_rel = "fluxvla_dit4dit_v2_openarm_o6_pourwater_clean.json"
