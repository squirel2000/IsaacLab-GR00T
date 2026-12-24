# agents/vla-trainbot/models/fluxvla_dit4dit/plugin.py
"""FluxVLA DiT4DiT TrainingPlugin (v1 recipe) -- trains engines/vla/FluxVLA with the pour-water
overlay config engines/vla/fluxvla_openarm/configs/dit4dit_openarm_o6_pourwater.py on Pegasus
(Phase B of the FluxVLA pour-water comparison against fluxvla_gr00t_n17; see
docs/superpowers/plans/2026-09-27-fluxvla-pourwater-phase-b-dit4dit.md).

Thin subclass of the shared FluxVLADiT4DiTPluginBase (harness/core/fluxvla_dit4dit_plugin.py --
read that for the slim pre-package, packaging and training-knob behaviour, which the v2 model
models/fluxvla_dit4dit_v2/ shares). Only the overlay config and evalbot backend JSON are set
here.
"""
from __future__ import annotations

import sys
from pathlib import Path

_HERE = Path(__file__).resolve()
sys.path.insert(0, str(_HERE.parent.parent.parent / "harness" / "core"))
sys.path.insert(0, str(_HERE.parents[3] / "shared" / "tools" / "common"))
from fluxvla_dit4dit_plugin import (FluxVLADiT4DiTPluginBase, SLIM_SAFETENSORS,  # noqa: E402,F401
                                    SLIM_TOOL_REL)


class Plugin(FluxVLADiT4DiTPluginBase):
    model_key = "fluxvla_dit4dit"
    fluxvla_config_rel = "engines/vla/fluxvla_openarm/configs/dit4dit_openarm_o6_pourwater.py"
    eval_client_config_rel = "fluxvla_dit4dit_openarm_o6_pourwater_clean.json"
