"""Checkpoint download module — reuses run_finetune.download (resumable + sha256).

``run_finetune.download`` already streams the server-side ``.zip`` with HTTP Range resume
and verifies both size and sha256, so this module only wraps it with an outer retry loop
and records the verified local path/size into the pipeline state for the report stage.
"""
from __future__ import annotations

import threading
import time
import zipfile
from pathlib import Path

import run_finetune as rf
import pipeline_config as pc
import pipeline_progress as pp
from gpu_monitor import connect_with_retry
from training_monitor import build_finetune_cfg, info_from_state
from pipeline_logging import get_logger
from pipeline_paths import REPO_ROOT

log = get_logger("download")


def _size(p: Path) -> int:
    """Current byte size of a (possibly absent) file — one stat, no race."""
    try:
        return p.stat().st_size
    except OSError:
        return 0


def extract_to_checkpoint_dir(zip_local: Path, checkpoint_output_dir: str) -> Path:
    """Extract the downloaded zip's single top-level run directory into
    `checkpoint_output_dir` (workspace-relative, e.g. "artifacts/checkpoints/gr00t/").

    Replaces the old cross-machine SSH deploy: since the orchestrator now runs directly
    on asus-4090, "deploying" a checkpoint is just placing it at its final local path.

    A relative `checkpoint_output_dir` is resolved against REPO_ROOT, never the calling
    process's own cwd -- found live (2026-09-19): the orchestrator is launched from
    agents/vla-trainbot/, so a bare `Path("artifacts/checkpoints/gr00t/")` silently
    extracted one level too deep (agents/vla-trainbot/artifacts/...) instead of the repo
    root, and nothing downstream re-validated the recorded path.
    """
    dest_root = Path(checkpoint_output_dir)
    if not dest_root.is_absolute():
        dest_root = REPO_ROOT / dest_root
    dest_root.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(zip_local) as zf:
        top_level = {name.split("/")[0] for name in zf.namelist() if name.strip("/")}
        zf.extractall(dest_root)
    if len(top_level) != 1:
        raise RuntimeError(f"expected exactly one top-level dir in {zip_local}, found {top_level}")
    run_dir = dest_root / next(iter(top_level))
    _backfill_checkpoint_weight_symlinks(run_dir)
    return run_dir


def _backfill_checkpoint_weight_symlinks(run_dir: Path) -> None:
    """Symlink the run dir's top-level `model-*.safetensors` into each `checkpoint-*/`
    subdirectory that's missing them.

    `package_checkpoint`'s zip deliberately excludes these files from `checkpoint-*/` to
    avoid shipping the multi-GB weights twice (they already live at the run dir's top
    level) — but `agents/evalbot/harness/run_eval.py`'s shared `resolve_checkpoint()`
    auto-descends into any `checkpoint-*` subdirectory it finds, assuming it's a
    self-contained HF checkpoint, and fails to load a model with no weight files there.
    Found live (2026-09-19). Symlinks (not copies) keep local disk usage unchanged.
    """
    weight_files = list(run_dir.glob("model-*.safetensors"))
    if not weight_files:
        return
    for ckpt_dir in run_dir.glob("checkpoint-*"):
        if not ckpt_dir.is_dir():
            continue
        for wf in weight_files:
            link = ckpt_dir / wf.name
            if not link.exists():                 # exists() follows symlinks; skip if already there
                link.symlink_to(Path("..") / wf.name)


def run(config: dict, state, plugin) -> Path:
    """DOWNLOADING stage entry point: fetch, verify, and extract to the final local path."""
    retry_max = int(config["training"]["connect_retry_max"])
    _, profile = pc.resolve_model(config, state.profile)
    # No live Pegasus session here (this stage only downloads+extracts locally) --
    # prepare_dataset(..., s=None) skips the reuse-check and just resolves the plugin's
    # own dataset path, same as training_monitor.stop_run does for the same reason.
    dataset_path = plugin.prepare_dataset(profile["dataset_key"], profile, s=None)
    cfg = build_finetune_cfg(config, profile, plugin, state.get("gpu_id") or 0, dataset_path)
    info = info_from_state(cfg, state)             # reconstructed from pipeline state
    s = connect_with_retry(config)
    local_path = Path(cfg["local_dir"]) / info["zip_name"]
    try:
        total = int(rf.read_text(s, f"{info['state_rel']}/zip.size"))
    except Exception:                              # noqa: BLE001
        total = None

    # Side thread reports live download % by watching the growing partial file (rf.download
    # has no progress hook; this avoids modifying it).
    stop = threading.Event()

    def _feeder():
        t_last, b_last = time.time(), _size(local_path)
        while not stop.is_set():
            cur, now = _size(local_path), time.time()
            rate = (cur - b_last) / (now - t_last) if now > t_last else 0.0
            t_last, b_last = now, cur
            pp.update("download", done=cur, total=total,
                      pct=(round(100 * cur / total, 1) if total else None),
                      rate_mbps=round(rate / 1e6, 1),
                      eta_sec=(round((total - cur) / rate) if total and rate > 0 else None))
            stop.wait(1.5)

    th = threading.Thread(target=_feeder, daemon=True)
    th.start()

    last = None
    try:
        for attempt in range(1, retry_max + 1):
            try:
                got = rf.download(s, cfg, info)     # resumable + size + sha256 verified
                size = _size(Path(got))
                state.record_outputs(zip_local=str(got), zip_size=size)
                pp.update("download", done=size, total=total or size, pct=100,
                          rate_mbps=0, eta_sec=0)
                log.info("Downloaded + verified %s (%d bytes).", got, size)
                extracted = extract_to_checkpoint_dir(Path(got), plugin.checkpoint_output_dir)
                state.record_outputs(checkpoint_local=str(extracted))
                log.info("Extracted checkpoint to %s (final local location).", extracted)
                return extracted
            except SystemExit as e:                 # verification/status error
                last = e
                log.warning("download attempt %d/%d failed: %s", attempt, retry_max, e)
                time.sleep(10)
            except Exception as e:                  # noqa: BLE001 - network etc.: reconnect
                last = e
                log.warning("download attempt %d/%d errored (%s); reconnecting",
                            attempt, retry_max, type(e).__name__)
                s = connect_with_retry(config)
                time.sleep(10)
        raise RuntimeError(f"download failed after {retry_max} attempts: {last}")
    finally:
        stop.set()
        th.join(timeout=2)
