"""Shared dataset reuse-check, mirroring engines/vla/Isaac-GR00T/scripts/auto_finetune's
own convention (its docs/README.md section 5.1): check whether the named dataset already
exists under a fixed Pegasus-side datasets directory first, and only pull it from OneDrive
via rclone if it's missing. Both model plugins call this before their own model-specific
format conversion (GR00T needs no further conversion; dm05 converts the result to JSONL).
"""
from __future__ import annotations

import shlex

import pegasus as pg


def ensure_dataset_on_pegasus(s, dataset_key: str, model_cfg: dict, config: dict) -> str:
    """Return the confirmed-present absolute Pegasus path for `dataset_key`.

    `model_cfg["h100_datasets_dir"]` is the fixed reuse directory (e.g.
    `/data/VLA/datasets`, matching auto_finetune's own convention); `config["onedrive"]`
    provides `base` (the rclone remote:path prefix) for the fallback pull.

    NOTE for whoever wires this in: this function needs a live Pegasus session (`s`),
    which neither plugin's `prepare_dataset` has access to at this point in the plan —
    `gr00t_n17`'s (Task 3) and `dm05`'s (Task 9) `prepare_dataset` methods are both called
    before a session is threaded through. Task 10 restructures `training_monitor.py::run`
    to obtain the session earlier and pass it into `prepare_dataset(..., s=s)` for exactly
    this reason — Task 10 is where BOTH plugins' `prepare_dataset` actually start calling
    this function, not this task. Do not consider this function "integrated" until Task 10
    Step 3/5 land; this task only builds and unit-tests the function itself.
    """
    base_dir = str(model_cfg["h100_datasets_dir"]).rstrip("/")
    remote_path = f"{base_dir}/{dataset_key}"
    out, _ = pg.sh(s, f"test -d {shlex.quote(remote_path)} && echo EXISTS || echo MISSING",
                   timeout=60)
    if "EXISTS" in out:
        return remote_path

    onedrive_base = str((config.get("onedrive") or {}).get("base") or "").rstrip("/")
    if not onedrive_base:
        raise SystemExit(
            f"dataset '{dataset_key}' not found at {remote_path} on Pegasus, and no "
            f"config.onedrive.base is set to pull it from — nothing to fall back to.")
    onedrive_src = f"{onedrive_base}/{dataset_key}"
    pg.sh(s, f"mkdir -p {shlex.quote(remote_path)} && "
             f"rclone copy {shlex.quote(onedrive_src)} {shlex.quote(remote_path)} --progress",
          timeout=3600)
    return remote_path
