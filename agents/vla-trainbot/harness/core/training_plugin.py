# agents/vla-trainbot/harness/core/training_plugin.py
"""Interface every model-family plugin implements. `core/` only ever calls through this —
it holds no per-model knowledge (checkpoint shape, launch command, log format).

    models/gr00t_n17/plugin.py   -> class Plugin(TrainingPlugin): ...
    models/dm05/plugin.py        -> class Plugin(TrainingPlugin): ...
    models/fluxvla_gr00t_n17/plugin.py -> class Plugin(TrainingPlugin): ...

`core.pipeline_config.resolve_model` picks the active model name; `load_plugin` imports
and instantiates that model's `Plugin` class.
"""
from __future__ import annotations

import importlib
import re
import sys
from abc import ABC, abstractmethod
from pathlib import Path

MODELS_DIR = Path(__file__).resolve().parent.parent.parent / "models"


class TrainingPlugin(ABC):
    """One implementation per model family. See each abstract method's docstring for
    exactly what `core/` expects back."""

    name: str
    checkpoint_output_dir: str    # workspace-relative; e.g. "artifacts/checkpoints/dm05/"
    # False = this model has no closed-loop eval path on the H100, so the remote EVAL stage
    # is skipped (recorded as eval_skipped) regardless of the global eval.enabled. Default
    # True keeps eval.enabled as the only switch (gr00t_n17/dm05 behavior).
    supports_remote_eval: bool = True

    @abstractmethod
    def prepare_dataset(self, dataset_key: str, cfg: dict, s=None) -> Path:
        """Convert/stage the named dataset (see core/datasets.yaml) into this model's own
        training format. Idempotent: a dataset already prepared for this plugin is
        detected and skipped, not re-converted. Returns the local or Pegasus-relative
        path the training command should read from. `s`, when given, is a live Pegasus
        session used to call dataset_fetch.ensure_dataset_on_pegasus (the shared H100
        dataset reuse-check) before any model-specific conversion; omitted (None) in
        unit tests that exercise only the pure conversion path."""

    @abstractmethod
    def build_train_command(self, cfg: dict, dataset_path: Path) -> str:
        """Return the single shell command line to launch training on Pegasus, detached
        by the caller (this method does not add `nohup`/`setsid` itself — the shared
        wrapper-script generator in Task 4/10 does that once, for every model)."""

    def parse_progress_line(self, line: str) -> dict | None:
        """Parse one training-log line into a dict with any of
        {step, total, loss, lr, grad_norm, eval_loss}, or None if the line carries no
        progress signal. May always return None if this model's log format doesn't
        support step-level parsing (documented per-plugin; the pipeline degrades to
        coarse running/done status when this is the case)."""
        m = self._RE_PROGRESS.search(line)
        progress = {"step": int(m.group(1)), "total": int(m.group(2))} if m else {}
        loss = self._RE_LOSS.search(line)
        if loss:
            return {**progress, "loss": float(loss.group(1)),
                    "lr": self._float_match(self._RE_LR.search(line)),
                    "grad_norm": self._float_match(self._RE_GRAD.search(line))}
        evaluation = self._RE_EVAL.search(line)
        if evaluation:
            return {**progress, "eval_loss": float(evaluation.group(1))}
        return None

    _RE_PROGRESS = re.compile(r"(\d+)\s*/\s*(\d+)\s*\[")
    _RE_LOSS = re.compile(r"'loss':\s*([0-9.eE+-]+)")
    _RE_LR = re.compile(r"'learning_rate':\s*([0-9.eE+-]+)")
    _RE_GRAD = re.compile(r"'grad_norm':\s*([0-9.eE+-]+)")
    _RE_EVAL = re.compile(r"'eval_loss':\s*([0-9.eE+-]+)")

    @staticmethod
    def _float_match(match):
        return float(match.group(1)) if match else None

    def postprocess_local_checkpoint(self, checkpoint_dir: Path, cfg: dict) -> None:
        """Called once, right after DOWNLOADING extracts a checkpoint to its final local
        path, before LOCAL_EVAL reads it. Default: no-op. Override when a checkpoint bakes
        in a training-machine-specific absolute path that must be corrected before the
        SAME checkpoint can be loaded for inference on this (possibly different) machine --
        e.g. a LoRA adapter's own adapter_config.json recording the Pegasus-side base
        model path (found 2026-09-25, Task 11's first dm05 LOCAL_EVAL: the checkpoint
        loaded fine, but PEFT's base-model load then tried to resolve
        '/data/VLA/.../opendm/checkpoints/DM05' as a HuggingFace repo id and crashed)."""

    def local_eval_checkpoint(self, checkpoint_local: Path) -> Path:
        """Map the extracted local run directory (DOWNLOADING's `checkpoint_local`) to what
        LOCAL_EVAL passes as the eval run's `checkpoint:`. Default: the directory itself
        (gr00t/dm05 -- evalbot's resolve_checkpoint descends into checkpoint-*/ on its own).
        Override when the model's server needs a specific file inside it, e.g. FluxVLA's
        `<run>/checkpoints/latest-checkpoint.safetensors`. The eval tag/log names stay keyed
        on the directory's name either way."""
        return checkpoint_local

    @abstractmethod
    def resolve_best_checkpoint(self, run_dir: Path) -> Path:
        """Given the finished run's remote output directory, return the path to the
        checkpoint that should be packaged."""

    @abstractmethod
    def package_checkpoint(self, checkpoint_dir: Path, dest_tar: Path) -> dict[str, str]:
        """Return the shell fragments {"cleanup_cmd", "zip_cmd", "keep_checkpoint"} needed
        to package the inference-ready subset of `checkpoint_dir` into `dest_tar` on the
        remote host. The caller (Task 6's wrapper-script generator) inlines these into the
        detached training wrapper, the same way today's build_finetune_cfg does."""

    @abstractmethod
    def eval_client_config(self) -> Path:
        """Path (repo-relative) to the existing evalbot per-model JSON config —
        e.g. `agents/evalbot/harness/configs/gr00t_n17_openarm_o6.json`."""


def load_plugin(model_name: str) -> TrainingPlugin:
    """Import `models/<model_name>/plugin.py` and instantiate its `Plugin` class."""
    plugin_dir = MODELS_DIR / model_name
    if not (plugin_dir / "plugin.py").is_file():
        raise SystemExit(
            f"no plugin for model '{model_name}' (expected {plugin_dir / 'plugin.py'}).\n"
            f"  available: {', '.join(sorted(p.name for p in MODELS_DIR.iterdir() if p.is_dir()))}"
        )
    sys.path.insert(0, str(plugin_dir))
    mod = importlib.import_module("plugin")
    importlib.reload(mod)  # a prior model's `plugin` module may already be cached
    return mod.Plugin()
