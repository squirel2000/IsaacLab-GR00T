# agents/vla-trainbot/models/fluxvla_gr00t_n17/plugin.py
"""FluxVLA GR00T N1.7 TrainingPlugin -- trains engines/vla/FluxVLA (scripts/train.py via
torchrun) with the pour-water overlay config engines/vla/fluxvla_openarm/configs/
gr00tn17_openarm_o6_pourwater.py on Pegasus, so the run goes through the shared
GPU_WAIT -> TRAINING -> DOWNLOADING -> LOCAL_EVAL -> REPORTING pipeline and its dashboard.

Thin subclass of the shared FluxVLAPluginBase (harness/core/fluxvla_plugin.py holds the
behaviour); this file only supplies the three values specific to the GR00T-N1.7 checkpoint.
tests/test_fluxvla_dit4dit_plugin.py's N17GoldenStringTests pin its launch/package strings.
"""
from __future__ import annotations

import sys
from pathlib import Path

_HERE = Path(__file__).resolve()
sys.path.insert(0, str(_HERE.parent.parent.parent / "harness" / "core"))
sys.path.insert(0, str(_HERE.parents[3] / "shared" / "tools" / "common"))
from fluxvla_plugin import FluxVLAPluginBase  # noqa: E402
# Re-exported for test_fluxvla_gr00t_n17_plugin.py, which patches flux.dataset_fetch / flux.pg
# (the same module objects the base class uses).
import dataset_fetch  # noqa: E402,F401
import pegasus as pg  # noqa: E402,F401


class Plugin(FluxVLAPluginBase):
    checkpoint_output_dir = "artifacts/checkpoints/fluxvla/gr00t_n17/"
    fluxvla_config_rel = "engines/vla/fluxvla_openarm/configs/gr00tn17_openarm_o6_pourwater.py"
    eval_client_config_rel = "fluxvla_gr00t_n17_openarm_o6_pourwater_clean.json"
