# agents/vla-trainbot/models/gr00t_n17/plugin.py
"""GR00T-N1.x TrainingPlugin — migrated from the pre-plugin harness/stages/training_monitor.py
and harness/core/pipeline_config.py::build_train_cmd. Behavior is unchanged; only the
packaging (into the TrainingPlugin interface) is new."""
from __future__ import annotations

import os
import re
import shlex
from pathlib import Path

import sys
sys.path.insert(0, str(Path(__file__).resolve().parent.parent.parent / "harness" / "core"))
from training_plugin import TrainingPlugin  # noqa: E402
import dataset_fetch  # noqa: E402

_RE_PROGRESS = re.compile(r"(\d+)\s*/\s*(\d+)\s*\[")
_RE_LOSS = re.compile(r"'loss':\s*([0-9.eE+-]+)")
_RE_LR = re.compile(r"'learning_rate':\s*([0-9.eE+-]+)")
_RE_GRAD = re.compile(r"'grad_norm':\s*([0-9.eE+-]+)")
_RE_EVAL = re.compile(r"'eval_loss':\s*([0-9.eE+-]+)")


def _f(m):
    return float(m.group(1)) if m else None


class Plugin(TrainingPlugin):
    # "gr00t", not "gr00t_n17": this feeds directly into eval_runner.py/local_eval.py's
    # `"policy": plugin.name` field, which agents/evalbot/harness/utils/policy_client_
    # factory.py dispatches on -- that registry only knows "gr00t" (one adapter across
    # N1.5/N1.6/N1.7, differentiated by eval_client_config()'s own "version" field, e.g.
    # "N1.7"), not "gr00t_n17". Found live (2026-09-19): "gr00t_n17" raised "Unsupported
    # policy". checkpoint_output_dir already used the same "gr00t" family name below --
    # this was simply the one place that hadn't followed suit. The model/plugin directory
    # name ("gr00t_n17", used for --model selection, config.active_model, load_plugin)
    # is a separate concept and is unaffected by this.
    name = "gr00t"
    checkpoint_output_dir = "artifacts/checkpoints/gr00t/"

    def __init__(self):
        self._max_steps: int | None = None   # set by build_train_command; read by resolve_best_checkpoint

    def prepare_dataset(self, dataset_key: str, cfg: dict, s=None) -> Path:
        """GR00T trains directly against a fixed dataset_path on Pegasus once the
        reuse-check confirms it's there; no further model-specific conversion."""
        if s is not None:
            dataset_fetch.ensure_dataset_on_pegasus(
                s, dataset_key, {"h100_datasets_dir": cfg["h100_datasets_dir"]}, {})
        return Path(cfg["dataset_path"])

    def build_train_command(self, cfg: dict, dataset_path: Path) -> str:
        """Substitute {gpu}/{dataset_path}/{output_dir}/{max_steps} into the model's
        train_cmd_template. `gpu` is injected by the caller into `cfg` before this call
        (the plugin itself never picks a GPU — that's core/'s GPU_WAIT stage's job)."""
        template = cfg.get("train_cmd_template")
        if not template:
            raise SystemExit("gr00t_n17 config has no 'train_cmd_template'")
        self._max_steps = int(cfg["max_steps"])
        values = {
            "gpu": str(cfg["gpu"]),
            "dataset_path": str(dataset_path),
            "output_dir": str(cfg["output_dir"]),
            "max_steps": str(cfg["max_steps"]),
        }
        cmd = " ".join(str(template).split())
        for key, val in values.items():
            cmd = cmd.replace("{" + key + "}", val)
        return cmd

    def parse_progress_line(self, line: str) -> dict | None:
        m = _RE_PROGRESS.search(line)
        progress = {"step": int(m.group(1)), "total": int(m.group(2))} if m else {}
        lm = _RE_LOSS.search(line)
        if lm:
            return {**progress, "loss": float(lm.group(1)),
                    "lr": _f(_RE_LR.search(line)), "grad_norm": _f(_RE_GRAD.search(line))}
        em = _RE_EVAL.search(line)
        if em:
            return {**progress, "eval_loss": float(em.group(1))}
        return None

    def resolve_best_checkpoint(self, run_dir: Path) -> Path:
        """GR00T's own cleanup already keeps only checkpoint-<max_steps> (see
        _zip_and_cleanup_cmds below) — this just names it."""
        if self._max_steps is None:
            raise SystemExit("resolve_best_checkpoint called before build_train_command set "
                              "max_steps — this would silently target the wrong checkpoint directory")
        return run_dir / f"checkpoint-{self._max_steps}"

    def package_checkpoint(self, checkpoint_dir: Path, dest_tar: Path) -> dict[str, str]:
        """Return the remote shell command that zips the inference-ready subset,
        excluding optimizer.pt/duplicate shards/rng/scheduler — same exclusion list as
        the pre-plugin build_finetune_cfg (training_monitor.py:110-119)."""
        base = os.path.basename(str(checkpoint_dir.parent))
        keep = checkpoint_dir.name
        cleanup = (f"find . -maxdepth 1 -type d -name 'checkpoint-*' "
                   f"! -name {shlex.quote(keep)} -exec rm -rf {{}} +")
        ckpt_heavy = " ".join(
            shlex.quote(f"{base}/checkpoint-*/{p}")
            for p in ("optimizer.pt", "model-*.safetensors", "rng_state.pth", "scheduler.pt"))
        zip_name = dest_tar.name
        zip_cmd = (f"rm -f {shlex.quote(zip_name)} && zip -r -y {shlex.quote(zip_name)} "
                   f"{shlex.quote(base + '/')} -x {ckpt_heavy}")
        return {"cleanup_cmd": cleanup, "zip_cmd": zip_cmd, "keep_checkpoint": keep}

    def eval_client_config(self) -> Path:
        return Path("agents/evalbot/harness/configs/gr00t_n17_pourwater_openarm_o6.json")
