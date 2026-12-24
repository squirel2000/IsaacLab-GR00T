# agents/vla-trainbot/harness/core/fluxvla_plugin.py
"""Shared base for every FluxVLA-family TrainingPlugin (trains engines/vla/FluxVLA via
scripts/train.py / torchrun, on Pegasus, with a model-specific overlay config under
engines/vla/fluxvla_openarm/configs/), so each concrete model
(models/fluxvla_gr00t_n17/plugin.py, models/fluxvla_dit4dit/plugin.py, ...) only has to
supply the handful of things that actually differ between FluxVLA checkpoints.

A concrete subclass MUST set:
  * `checkpoint_output_dir` -- workspace-relative dir this model's checkpoints extract into
    (e.g. "artifacts/checkpoints/fluxvla/gr00t_n17/").
  * `fluxvla_config_rel` -- this model's overlay config path, relative to $WS (documentation/
    self-description; the actual absolute path used at launch is cfg["fluxvla_config"]).
  * `eval_client_config_rel` -- the filename of this model's evalbot backend JSON under
    agents/evalbot/harness/configs/.

A concrete subclass MAY override:
  * `pre_package_cmd(run_dir, ckpt) -> str` -- a shell fragment `package_checkpoint` runs
    (via `&&`) before its own zip_cmd; default "" (no-op). E.g. DiT4DiT's override slims the
    checkpoint (drops the 8.3B-param text encoder) before zipping it.
  * `_extra_env(cfg) -> list[str]` -- additional `NAME=value` fragments appended to the
    torchrun launch line's env; default [] (no extra env, N1.7's exact historical behaviour).

How FluxVLA plugins differ from gr00t_n17 (the Isaac-GR00T HF-Trainer plugin):
  * dataset: FluxVLA's ParquetDataset needs a LeRobot v2.1 *view* of the v2.0 source
    (make_lerobot_v21_view.py); prepare_dataset builds it once on Pegasus, idempotently.
  * log: tqdm bar whose description is VLAMetric.push():
        "=>> [Epoch 000] Global Step 000002 =>> LR :: 0.000050 - Loss :: 1.4323:  4%|..| 2/50 [..."
    redrawn with \\r (str.splitlines in training_monitor.extract_metrics splits those).
  * work dir: <run>/dataset_statistics.json + <run>/checkpoints/{step-*.safetensors,
    step-*.pt, latest-checkpoint.safetensors -> abs symlink, latest-checkpoint.pt}. The run
    dir itself is the packaged unit; only the inference-ready checkpoint file (dereferenced)
    ships, the optimizer-bearing .pt files stay on Pegasus for resume.
  * eval: evalbot policy "fluxvla"; run_eval.check_fluxvla_checkpoint needs a FILE
    checkpoint with <file>.parent.parent/dataset_statistics.json -> local_eval_checkpoint.
  * no remote (H100) EVAL path -> supports_remote_eval = False.
"""
from __future__ import annotations

import re
import shlex
import sys
from pathlib import Path

_HERE = Path(__file__).resolve()
sys.path.insert(0, str(_HERE.parent))
sys.path.insert(0, str(_HERE.parents[3] / "shared" / "tools" / "common"))
from training_plugin import TrainingPlugin  # noqa: E402
import dataset_fetch  # noqa: E402
import pegasus as pg  # noqa: E402

LATEST_SAFETENSORS = "checkpoints/latest-checkpoint.safetensors"
LATEST_PT = "checkpoints/latest-checkpoint.pt"
_ANSI = re.compile(r"\x1b\[[0-9;?]*[A-Za-z]")


class FluxVLAPluginBase(TrainingPlugin):
    # evalbot's policy_client_factory key for the FluxVLA ZMQ client (not the dir name).
    name = "fluxvla"
    supports_remote_eval = False      # no FluxVLA Isaac Sim path on Pegasus
    # tqdm redraws once per optimizer step (~150k lines per run); keep every Nth step (plus
    # the final one) so metrics.jsonl / the report stay the same order of size as gr00t's.
    metric_every_n_steps = 10

    # Set by every concrete subclass -- see module docstring.
    checkpoint_output_dir: str
    fluxvla_config_rel: str
    eval_client_config_rel: str

    # A value must be followed by its separator, so a log chunk cut mid-number (fetch()
    # boundary) yields no record instead of a truncated one; tqdm redraws the line anyway.
    _RE_STEP = re.compile(r"Global Step\s+(\d+)(?=\s)")
    _RE_FLUX_LR = re.compile(r"LR\s*::\s*([0-9.eE+-]+)(?=[\s:])")
    _RE_FLUX_LOSS = re.compile(r"Loss\s*::\s*([0-9.eE+-]+)(?=[\s:])")

    # ------------------------------------------------------------------ dataset
    def prepare_dataset(self, dataset_key: str, cfg: dict, s=None) -> Path:
        """Return the LeRobot v2.1 view path (cfg['dataset_path']). With a session: run the
        shared reuse-check for the v2.0 SOURCE (dataset_key under h100_datasets_dir), then
        build the view on Pegasus with the FluxVLA venv only if
        <view>/meta/episodes_stats.jsonl is missing (make_lerobot_v21_view.py never touches
        the source; data/ and videos/ are symlinks)."""
        view = str(cfg["dataset_path"]).rstrip("/")
        if s is None:
            return Path(view)
        src = dataset_fetch.ensure_dataset_on_pegasus(
            s, dataset_key, {"h100_datasets_dir": cfg["h100_datasets_dir"]}, {})
        marker = shlex.quote(f"{view}/meta/episodes_stats.jsonl")
        check = f"test -f {marker} && echo EXISTS || echo MISSING"
        out, _ = pg.sh(s, check, timeout=60)
        if "EXISTS" in out:
            return Path(view)
        build = (f"cd {shlex.quote(str(cfg['train_cwd']))} && {cfg['env_activate']} && "
                 f"python {shlex.quote(str(cfg['view_tool']))} {shlex.quote(str(src))} "
                 f"{shlex.quote(view)}")
        log_out, rc = pg.sh(s, build, timeout=3600)
        out, _ = pg.sh(s, check, timeout=60)
        if "EXISTS" not in out:
            raise SystemExit(f"LeRobot v2.1 view build failed (rc={rc}); {view}/meta/"
                             f"episodes_stats.jsonl still missing:\n{str(log_out).strip()[-2000:]}")
        return Path(view)

    # ------------------------------------------------------------------ training
    def _extra_env(self, cfg: dict) -> list[str]:
        """Hook: extra `NAME=value` fragments for the torchrun launch line's env (default
        none). E.g. DiT4DiT exports its batch size / grad-checkpointing knobs."""
        return []

    def build_train_command(self, cfg: dict, dataset_path: Path) -> str:
        """The verified Pegasus launch line (cwd = train_cwd = engines/vla/FluxVLA, venv
        activated by the wrapper's env_activate). `gpu` is injected into cfg by the caller.
        With cfg['auto_resume'] true, a relaunch into the same output_dir continues from
        <output_dir>/checkpoints/latest-checkpoint.pt when (and only when) it exists --
        FluxVLA never auto-resumes on its own (scripts/train.py --resume-from)."""
        out = str(cfg["output_dir"]).rstrip("/")
        q = shlex.quote
        tmpdir = str(cfg.get("tmpdir", "/data/tmp"))
        env = " ".join([
            f"CUDA_VISIBLE_DEVICES={q(str(cfg['gpu']))}",
            f"TMPDIR={q(tmpdir)}",
            f"HF_HOME={q(str(cfg.get('hf_home', '/data/.cache/huggingface')))}",
            "WANDB_MODE=disabled",
            f"FLUXVLA_OPENARM_MAX_STEPS={q(str(int(cfg['max_steps'])))}",
            f"FLUXVLA_OPENARM_DATASET={q(str(dataset_path))}",
            *self._extra_env(cfg),
        ])
        cmd = (f"mkdir -p {q(tmpdir)} && {env} torchrun --standalone --nproc-per-node "
               f"{int(cfg.get('nproc_per_node', 1))} scripts/train.py "
               f"--config {q(str(cfg['fluxvla_config']))} --work-dir {q(out)}")
        if cfg.get("auto_resume"):
            latest = q(f"{out}/{LATEST_PT}")
            cmd += f" $([ -f {latest} ] && echo --resume-from {latest})"
        return cmd

    def parse_progress_line(self, line: str) -> dict | None:
        """{step, total, loss, lr} from a VLAMetric tqdm line; None without a loss value
        (status-only lines, unrelated output) or off the metric_every_n_steps grid."""
        line = _ANSI.sub("", line)
        loss = self._RE_FLUX_LOSS.search(line)
        step = self._RE_STEP.search(line)
        if not (loss and step):
            return None
        rec = {"step": int(step.group(1)), "loss": float(loss.group(1)),
               "lr": self._float_match(self._RE_FLUX_LR.search(line))}
        bar = self._RE_PROGRESS.search(line)
        if bar:
            rec["total"] = int(bar.group(2))
        n = max(1, int(self.metric_every_n_steps))
        if rec["step"] % n and rec["step"] != rec.get("total"):
            return None
        return rec

    # ------------------------------------------------------------------ checkpoint
    def resolve_best_checkpoint(self, run_dir: Path) -> Path:
        """The FluxVLA work dir is the unit: inference needs <run>/dataset_statistics.json
        next to <run>/checkpoints/ (serve.py reads stats from ckpt.parent.parent)."""
        return run_dir

    def pre_package_cmd(self, run_dir: Path, ckpt: Path) -> str:
        """Shell fragment `package_checkpoint` runs (via `&&`) before its own zip_cmd.
        Default: no-op. Override to transform the checkpoint (e.g. slim it) before it's
        shipped."""
        return ""

    def package_checkpoint(self, checkpoint_dir: Path, dest_tar: Path) -> dict[str, str]:
        """Zip <run>/ minus optimizer state and per-step duplicates. `zip -r` WITHOUT `-y`
        stores latest-checkpoint.safetensors (an absolute symlink on Pegasus) as the real
        file, so the local extract is self-contained; *.pt (optimizer, resume-only) and
        step-* (the symlink targets) stay remote. Fails (-> FAILED_ZIP) if the two files
        inference needs are missing. `-n .safetensors` stores the (barely compressible, multi-GB)
        bf16 weights instead of deflating them. Runs in the wrapper's cwd = dirname(output_dir).
        `pre_package_cmd` (default no-op) runs first, via `&&`."""
        base = checkpoint_dir.name
        q = shlex.quote
        zip_name = q(dest_tar.name)
        excludes = " ".join(q(f"{base}/checkpoints/{p}") for p in ("*.pt", "step-*"))
        zip_cmd = (f"test -f {q(base + '/dataset_statistics.json')} && "
                   f"test -f {q(base + '/' + LATEST_SAFETENSORS)} && "
                   f"rm -f {zip_name} && zip -r -n .safetensors {zip_name} {q(base + '/')} -x {excludes}")
        pre = self.pre_package_cmd(checkpoint_dir, checkpoint_dir / LATEST_SAFETENSORS)
        if pre:
            zip_cmd = f"{pre} && {zip_cmd}"
        return {"cleanup_cmd": "true", "zip_cmd": zip_cmd, "keep_checkpoint": LATEST_SAFETENSORS}

    def local_eval_checkpoint(self, checkpoint_local: Path) -> Path:
        return Path(checkpoint_local) / LATEST_SAFETENSORS

    def eval_client_config(self) -> Path:
        return Path("agents/evalbot/harness/configs") / self.eval_client_config_rel
