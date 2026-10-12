# agents/vla-trainbot/harness/core/fluxvla_dit4dit_plugin.py
"""Shared base for the FluxVLA DiT4DiT TrainingPlugins (models/fluxvla_dit4dit/ -- the v1
recipe -- and models/fluxvla_dit4dit_v2/ -- aug + state dropout + 20K schedule). It lives in
harness/core because plugins load as module `plugin` (training_plugin.load_plugin), so one
model's plugin.py can never import another's. Each concrete DiT4DiT plugin is a thin
subclass setting `fluxvla_config_rel`, `eval_client_config_rel` and `model_key`.

DiT4DiT-specific on top of FluxVLAPluginBase (harness/core/fluxvla_plugin.py):

  * checkpoint: DiT4DiT's transformer is warm-started from the RoboCasa release and carries
    an 8.3B-param Cosmos text encoder that training needs but serving does not (the overlay
    caches the fixed prompt embedding -- fluxvla_ext/dit4dit_prompt_cache.py). Packaging
    therefore does NOT ship the full run dir (unlike N1.7): `pre_package_cmd` slims
    checkpoints/latest-checkpoint.safetensors -> checkpoints/slim-latest.safetensors on
    Pegasus (drops the text encoder, casts the transformer to bf16 --
    engines/vla/fluxvla_openarm/tools/slim_dit4dit_checkpoint.py), and only that file plus
    dataset_statistics.json are zipped. No --prompt is passed: training already fills the
    prompt cache (prompt_cache_valid == 1), so the tool only needs to drop/cast.
  * eval: reads the slim checkpoint (local_eval_checkpoint override), same
    dataset_statistics.json contract as N1.7 otherwise (run_eval.check_fluxvla_checkpoint).
  * training knobs: FLUXVLA_DIT4DIT_BS / FLUXVLA_DIT4DIT_GRAD_CKPT are exported only when the
    model config sets `per_device_batch_size` / `grad_checkpointing` (the overlay config's own
    defaults -- 4, on -- apply otherwise).
"""
from __future__ import annotations

import shlex
import sys
from pathlib import Path

_HERE = Path(__file__).resolve()
sys.path.insert(0, str(_HERE.parent))
from fluxvla_plugin import FluxVLAPluginBase, LATEST_SAFETENSORS  # noqa: E402

SLIM_SAFETENSORS = "checkpoints/slim-latest.safetensors"
SLIM_TOOL_REL = "engines/vla/fluxvla_openarm/tools/slim_dit4dit_checkpoint.py"


class FluxVLADiT4DiTPluginBase(FluxVLAPluginBase):
    checkpoint_output_dir = "artifacts/checkpoints/fluxvla/dit4dit/"

    # Set by every concrete subclass (besides FluxVLAPluginBase's fluxvla_config_rel /
    # eval_client_config_rel): the model's key under config.yaml's `models:`, for messages.
    model_key: str

    def __init__(self):
        # Set by build_train_command, which build_finetune_cfg calls before package_checkpoint.
        self._fluxvla_python: str | None = None
        self._ws: str | None = None

    # ------------------------------------------------------------------ training
    def _extra_env(self, cfg: dict) -> list[str]:
        """FLUXVLA_DIT4DIT_BS / FLUXVLA_DIT4DIT_GRAD_CKPT, only for the optional keys the model
        config sets (otherwise the overlay's defaults apply). `grad_checkpointing` must be a
        real bool: a quoted `'false'` would otherwise export the wrong value."""
        q = shlex.quote
        extra: list[str] = []
        if "per_device_batch_size" in cfg:
            extra.append(f"FLUXVLA_DIT4DIT_BS={q(str(int(cfg['per_device_batch_size'])))}")
        if "grad_checkpointing" in cfg:
            value = cfg["grad_checkpointing"]
            if not isinstance(value, bool):
                raise SystemExit(
                    f"models.{self.model_key}.grad_checkpointing must be a real bool "
                    f"(true/false in YAML), got {value!r} ({type(value).__name__})")
            extra.append(f"FLUXVLA_DIT4DIT_GRAD_CKPT={q('1' if value else '0')}")
        return extra

    def build_train_command(self, cfg: dict, dataset_path: Path) -> str:
        # train_cwd = $WS/engines/vla/FluxVLA; derive the venv python and $WS for pre_package_cmd.
        self._fluxvla_python = f"{cfg['train_cwd']}/.venv/bin/python"
        self._ws = str(Path(cfg["train_cwd"]).parents[2])
        return super().build_train_command(cfg, dataset_path)

    # ------------------------------------------------------------------ checkpoint
    def pre_package_cmd(self, run_dir: Path, ckpt: Path) -> str:
        """Slim the checkpoint on Pegasus with the FluxVLA venv's own python (same
        interpreter the train command runs under) BEFORE zipping: drops the 8.3B-param
        Cosmos text encoder and casts the transformer to bf16. No --prompt: training already
        fills the prompt cache (prompt_cache_valid == 1), so the tool only drops/casts."""
        if not self._fluxvla_python or not self._ws:
            raise SystemExit("pre_package_cmd called before build_train_command set "
                             "_fluxvla_python/_ws (see build_finetune_cfg's call order)")
        q = shlex.quote
        tool = f"{self._ws}/{SLIM_TOOL_REL}"
        dst = run_dir / SLIM_SAFETENSORS
        return f"{q(self._fluxvla_python)} {q(tool)} {q(str(ckpt))} {q(str(dst))}"

    def package_checkpoint(self, checkpoint_dir: Path, dest_tar: Path) -> dict[str, str]:
        """Ships ONLY <run>/checkpoints/slim-latest.safetensors + <run>/dataset_statistics.json
        -- not the whole run dir (N1.7's default): the original latest-checkpoint.safetensors
        still carries the fp32/text-encoder weights the slim file already replaces, so
        including both would double-ship the same model. `pre_package_cmd` (the slim step)
        runs first, via `&&`."""
        base = checkpoint_dir.name
        q = shlex.quote
        zip_name = q(dest_tar.name)
        pre = self.pre_package_cmd(checkpoint_dir, checkpoint_dir / LATEST_SAFETENSORS)
        zip_cmd = (f"{pre} && "
                   f"test -f {q(base + '/dataset_statistics.json')} && "
                   f"test -f {q(base + '/' + SLIM_SAFETENSORS)} && "
                   f"rm -f {zip_name} && zip -n .safetensors {zip_name} "
                   f"{q(base + '/' + SLIM_SAFETENSORS)} {q(base + '/dataset_statistics.json')}")
        return {"cleanup_cmd": "true", "zip_cmd": zip_cmd, "keep_checkpoint": SLIM_SAFETENSORS}

    def local_eval_checkpoint(self, checkpoint_local: Path) -> Path:
        # Only the slim file is shipped (see package_checkpoint) -- there is no
        # latest-checkpoint.safetensors in the extracted local dir to fall back to.
        return Path(checkpoint_local) / SLIM_SAFETENSORS
