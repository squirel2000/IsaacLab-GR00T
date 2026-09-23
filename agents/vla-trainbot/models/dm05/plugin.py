# agents/vla-trainbot/models/dm05/plugin.py
"""DM0.5 (OpenDM LoRA) TrainingPlugin — wraps agents/dm05-trainbot's existing (manual)
launch_lora.sh and convert_lerobot_to_jsonl.py rather than reimplementing them. Gemma
licence boundary: checkpoint_output_dir is artifacts/checkpoints/dm05/, never gr00t/."""
from __future__ import annotations

import re
import shlex
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent.parent / "harness" / "core"))
from training_plugin import TrainingPlugin  # noqa: E402
import dataset_fetch  # noqa: E402
import pegasus as pg  # noqa: E402

sys.path.insert(0, str(Path(__file__).resolve().parent))
import convert_lerobot_to_jsonl as convert  # noqa: E402

# Confirmed against engines/vla/opendm/opendm/trainer/trainer.py (Task 9 Step 2):
# DMTrainer subclasses transformers.Trainer and only overrides log() to merge its own
# loss_cache (*_loss keys) and an explicit 'step' key into the SAME logs dict before
# calling super().log(logs, ...) -- it never prints/logs per-step progress itself
# (the loguru `logger.info` calls in that file are only for checkpoint-save and
# FSDP-config messages, not the training loop). super().log() is stock
# transformers.Trainer.log(), which dispatches to the default ProgressCallback
# (transformers/trainer_callback.py), printing `str(shallow_logs)` -- a plain Python
# dict repr with the SAME field names GR00T's own HF-Trainer-based logs use:
# 'loss', 'grad_norm', 'learning_rate', 'eval_loss', 'epoch' (floats formatted to 4
# significant figures via `.4g`, which still matches the numeric regex below,
# scientific notation included). The extra 'step' key OpenDM injects sits inside the
# same dict rather than in a separate "N/M [...]" tqdm bar line, so it's not picked up
# by _RE_PROGRESS (that pattern only fires on tqdm's own bar-render lines) -- this
# plugin's dm05 runs simply don't get step/total from the dict line, only from the
# tqdm line, exactly like gr00t_n17.
_RE_PROGRESS = re.compile(r"(\d+)\s*/\s*(\d+)\s*\[")
# Values are quoted strings in OpenDM's actual dict repr ('loss': '0.04933'), not bare floats
# like GR00T's own HF-Trainer logs -- confirmed live 2026-09-23 against the real remote
# training log (task 11's dm05 validation run), which is why this plugin's own progress
# parsing showed loss=None the whole time despite OpenDM logging every step. The optional
# `'?` on both sides tolerates either form, so this still matches if a future OpenDM version
# stops quoting them.
_RE_LOSS = re.compile(r"'loss':\s*'?([0-9.eE+-]+)'?")
_RE_LR = re.compile(r"'learning_rate':\s*'?([0-9.eE+-]+)'?")
_RE_GRAD = re.compile(r"'grad_norm':\s*'?([0-9.eE+-]+)'?")
_RE_EVAL = re.compile(r"'eval_loss':\s*'?([0-9.eE+-]+)'?")


def _f(m):
    return float(m.group(1)) if m else None


class Plugin(TrainingPlugin):
    name = "dm05"
    checkpoint_output_dir = "artifacts/checkpoints/dm05/"

    def prepare_dataset_registration(self, s, cfg: dict) -> None:
        """Upload configs/openarm_o6_dataset.py to Pegasus's OPENDM_DATA_PATH once, so
        launch_lora.sh's registration import (see that script's own header comment on
        why this exact env var / directory is required) actually finds it. Idempotent:
        skipped if the file is already present remotely."""
        remote_dir = str(cfg["opendm_data_path"]).rstrip("/")
        remote_file = f"{remote_dir}/openarm_o6_dataset.py"
        out, _ = pg.sh(s, f"test -f {remote_file!r} && echo EXISTS || echo MISSING", timeout=30)
        if "EXISTS" in out:
            return
        local = str(Path(__file__).resolve().parent / "configs" / "openarm_o6_dataset.py")
        pg.put_file(s, local, remote_file)

    def prepare_dataset(self, dataset_key: str, cfg: dict, s=None) -> Path:
        """Convert the shared LeRobot dataset into OpenDM JSONL locally (convert_lerobot_to_jsonl.py
        is pure local file I/O -- pyarrow/pathlib.glob -- it cannot run against a Pegasus-only path),
        using the SAME converter dm05-trainbot already verified end-to-end. Idempotent: skips
        conversion if the local JSONL dir already has content. When `s` is given, also uploads the
        (possibly just-converted) local JSONL tree to Pegasus -- once, idempotent on the remote side
        too -- and returns the REMOTE path, since that's what build_train_command's JSONL_DIR env var
        must resolve on the training host."""
        if s is not None:
            self.prepare_dataset_registration(s, cfg)
            dataset_fetch.ensure_dataset_on_pegasus(
                s, dataset_key, {"h100_datasets_dir": cfg["h100_datasets_dir"]}, {})
        jsonl_dir = Path(cfg["jsonl_dir"])
        if not (jsonl_dir.is_dir() and any(jsonl_dir.glob("*.jsonl"))):
            src = Path(cfg.get("_lerobot_source_path", cfg["image_dir"]))
            n = convert.convert(src, jsonl_dir)
            if n == 0:
                raise RuntimeError(f"convert_lerobot_to_jsonl wrote 0 frames from {src}")
        if s is None:
            return jsonl_dir
        remote_dir = str(cfg["remote_jsonl_dir"]).rstrip("/")
        out, _ = pg.sh(
            s, f"test -d {remote_dir!r} && ls {remote_dir!r} | grep -q '\\.jsonl$' "
               f"&& echo EXISTS || echo MISSING", timeout=30)
        if "MISSING" in out:
            pg.put(s, str(jsonl_dir), remote_dir)
        return Path(remote_dir)

    def build_train_command(self, cfg: dict, dataset_path: Path) -> str:
        """Wrap launch_lora.sh with its positional args; env vars carry the rest
        (OPENDM_REPO/JSONL_DIR/IMAGE_DIR/OPENDM_DATA_PATH) exactly as documented in that
        script's own header."""
        script = "models/dm05/launch_lora.sh"   # relative to the Pegasus-side repo root
        args = [
            cfg["dataset_name"], str(cfg["output_dir"]), str(cfg["num_steps"]),
            str(cfg.get("nproc_per_node", 1)), str(cfg.get("save_steps", cfg["num_steps"])),
        ]
        env = (
            f"OPENDM_REPO={shlex.quote(str(cfg['opendm_repo']))} "
            f"JSONL_DIR={shlex.quote(str(dataset_path) + '/')} "
            f"IMAGE_DIR={shlex.quote(str(cfg['image_dir']))} "
            f"OPENDM_DATA_PATH={shlex.quote(str(cfg['opendm_data_path']))} "
            f"USE_LORA={shlex.quote(str(cfg.get('use_lora', 1)))}"
        )
        quoted_args = " ".join(shlex.quote(a) for a in args)
        return f"{env} bash {shlex.quote(script)} {quoted_args}"

    def parse_progress_line(self, line: str) -> dict | None:
        """Confirmed in Task 9 Step 2: OpenDM's DMTrainer is a thin transformers.Trainer
        subclass and its logs are printed in the identical HF-Trainer dict-repr style
        GR00T's plugin already parses (same field names: loss/grad_norm/learning_rate/
        eval_loss); reuse that plugin's regex approach verbatim."""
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
        """LoRA runs via launch_lora.sh write directly into --trainer-config.output-dir
        with no nested checkpoint-<N>/ subdirectory (unlike GR00T's HF-Trainer shape) —
        the run directory itself IS the checkpoint."""
        return run_dir

    def package_checkpoint(self, checkpoint_dir: Path, dest_tar: Path) -> dict[str, str]:
        """LoRA adapter checkpoints are small (adapter weights + lora_trainable_summary.json,
        no optimizer/scheduler/rng state to exclude) -- zip the whole directory, no cleanup
        pass needed."""
        base = checkpoint_dir.name
        zip_name = dest_tar.name
        zip_cmd = (f"rm -f {shlex.quote(zip_name)} && zip -r -y {shlex.quote(zip_name)} "
                   f"{shlex.quote(base + '/')}")
        return {"cleanup_cmd": "true", "zip_cmd": zip_cmd, "keep_checkpoint": base}

    def eval_client_config(self) -> Path:
        return Path("agents/evalbot/harness/configs/dm05_openarm_o6.json")
