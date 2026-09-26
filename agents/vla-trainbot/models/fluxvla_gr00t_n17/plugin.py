# agents/vla-trainbot/models/fluxvla_gr00t_n17/plugin.py
"""FluxVLA GR00T N1.7 TrainingPlugin -- trains engines/vla/FluxVLA (scripts/train.py via
torchrun) with the pour-water overlay config engines/vla/fluxvla_openarm/configs/
gr00tn17_openarm_o6_pourwater.py on Pegasus, so the run goes through the shared
GPU_WAIT -> TRAINING -> DOWNLOADING -> LOCAL_EVAL -> REPORTING pipeline and its dashboard.

How it differs from gr00t_n17 (the Isaac-GR00T HF-Trainer plugin):
  * dataset: FluxVLA's ParquetDataset needs a LeRobot v2.1 *view* of the v2.0 source
    (make_lerobot_v21_view.py); prepare_dataset builds it once on Pegasus, idempotently.
  * log: tqdm bar whose description is VLAMetric.push():
        "=>> [Epoch 000] Global Step 000002 =>> LR :: 0.000050 - Loss :: 1.4323:  4%|..| 2/50 [..."
    redrawn with \\r (str.splitlines in training_monitor.extract_metrics splits those).
  * work dir: <run>/dataset_statistics.json + <run>/checkpoints/{step-*.safetensors,
    step-*.pt, latest-checkpoint.safetensors -> abs symlink, latest-checkpoint.pt}. The run
    dir itself is the packaged unit; only latest-checkpoint.safetensors (dereferenced) ships,
    the optimizer-bearing .pt files stay on Pegasus for resume.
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
sys.path.insert(0, str(_HERE.parent.parent.parent / "harness" / "core"))
sys.path.insert(0, str(_HERE.parents[3] / "tools" / "common"))
from training_plugin import TrainingPlugin  # noqa: E402
import dataset_fetch  # noqa: E402
import pegasus as pg  # noqa: E402

LATEST_SAFETENSORS = "checkpoints/latest-checkpoint.safetensors"
LATEST_PT = "checkpoints/latest-checkpoint.pt"
_ANSI = re.compile(r"\x1b\[[0-9;?]*[A-Za-z]")


class Plugin(TrainingPlugin):
    # evalbot's policy_client_factory key for the FluxVLA ZMQ client (not the dir name).
    name = "fluxvla"
    checkpoint_output_dir = "artifacts/checkpoints/fluxvla/gr00t_n17/"
    supports_remote_eval = False      # no FluxVLA Isaac Sim path on Pegasus
    # tqdm redraws once per optimizer step (~150k lines per run); keep every Nth step (plus
    # the final one) so metrics.jsonl / the report stay the same order of size as gr00t's.
    metric_every_n_steps = 10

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

    def package_checkpoint(self, checkpoint_dir: Path, dest_tar: Path) -> dict[str, str]:
        """Zip <run>/ minus optimizer state and per-step duplicates. `zip -r` WITHOUT `-y`
        stores latest-checkpoint.safetensors (an absolute symlink on Pegasus) as the real
        file, so the local extract is self-contained; *.pt (optimizer, resume-only) and
        step-* (the symlink targets) stay remote. Fails (-> FAILED_ZIP) if the two files
        inference needs are missing. `-n .safetensors` stores the (barely compressible, multi-GB)
        bf16 weights instead of deflating them. Runs in the wrapper's cwd = dirname(output_dir)."""
        base = checkpoint_dir.name
        q = shlex.quote
        zip_name = q(dest_tar.name)
        excludes = " ".join(q(f"{base}/checkpoints/{p}") for p in ("*.pt", "step-*"))
        zip_cmd = (f"test -f {q(base + '/dataset_statistics.json')} && "
                   f"test -f {q(base + '/' + LATEST_SAFETENSORS)} && "
                   f"rm -f {zip_name} && zip -r -n .safetensors {zip_name} {q(base + '/')} -x {excludes}")
        return {"cleanup_cmd": "true", "zip_cmd": zip_cmd, "keep_checkpoint": LATEST_SAFETENSORS}

    def local_eval_checkpoint(self, checkpoint_local: Path) -> Path:
        return Path(checkpoint_local) / LATEST_SAFETENSORS

    def eval_client_config(self) -> Path:
        return Path("agents/evalbot/harness/configs/fluxvla_gr00t_n17_openarm_o6_pourwater_clean.json")
