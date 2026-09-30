#!/usr/bin/env python3
"""Read-only live web dashboard for the automation pipeline.

Serves a single auto-refreshing page that polls ``/api/status`` (built from
``pipeline_state.json`` + ``logs/progress.json`` + ``logs/metrics.jsonl``) and shows the
stage timeline, the active phase's %/rate/ETA, a live loss chart, and run outputs.

    python dashboard.py                 # http://localhost:8770  (and LAN IP for phones)
    python dashboard.py --port 9000 --host 127.0.0.1

Read-only: it never writes pipeline state and never exposes secrets (the config password
is not part of the status payload).
"""
from __future__ import annotations

import argparse
import datetime
import json
import re
import shlex
import socket
import threading
import time
from concurrent.futures import ThreadPoolExecutor, TimeoutError as FutureTimeoutError
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import gpu_monitor
import pegasus as pg
import pipeline_config as pc
import pipeline_progress as pp
import report_generator as rg
import training_plugin as tplug
from pipeline_state import ORDER
from pipeline_paths import STATE_PATH, METRICS_PATH, CHARTJS_PATH, DASHBOARD_HTML, REPO_ROOT

_MAX_POINTS = 400


# --------------------------------------------------------------------------- #
#  Status assembly (pure — unit-tested)
# --------------------------------------------------------------------------- #
def _downsample(seq: list, limit: int = _MAX_POINTS) -> list:
    if len(seq) <= limit:
        return seq
    k = len(seq) // limit + 1
    return seq[::k] + [seq[-1]]


def _series(metrics: list, key: str) -> dict:
    """{steps, vals, segs} for one metric, keeping only records that have it (downsampled).

    ``segs`` is the per-point resume-segment index (0 = first launch, 1+ = after each
    ``--resume`` relaunch) so the dashboard can color the curve at resume boundaries.
    """
    pts = [(m.get("step"), m[key], m.get("seg", 0)) for m in metrics if m.get(key) is not None]
    return {"steps": _downsample([s for s, _, _ in pts]),
            "vals": _downsample([v for _, v, _ in pts]),
            "segs": _downsample([g for _, _, g in pts])}


def _series_from_pairs(pairs: list) -> dict:
    """``[[step, value], ...] -> {steps, vals}``: ``_series``'s shape without ``segs`` (FluxVLA's
    jsonl is not resume-segmented), downsampled to the same ``_MAX_POINTS`` cap."""
    pairs = _downsample(list(pairs or []))
    return {"steps": [p[0] for p in pairs], "vals": [p[1] for p in pairs]}


def build_status(state_dict: dict, progress: dict, metrics: list,
                 partial_bytes: int | None = None, fluxvla_loss: dict | None = None) -> dict:
    """Assemble the JSON the dashboard polls (pure)."""
    data = state_dict.get("data", {})
    stages = state_dict.get("stages", {})
    current = state_dict.get("current", "IDLE")
    stage_list = [{"name": s.value, **stages.get(s.value, {"status": "pending"})}
                  for s in ORDER]
    if current == "DONE":                        # terminal stage has no record of its own
        for s in stage_list:
            if s["name"] == "DONE":
                s["status"] = "done"
    train_loss = _series(metrics, "loss")
    fluxvla_loss = fluxvla_loss or {}
    return {
        "current": current,
        "model": state_dict.get("model", state_dict.get("profile")),
        "stages": stage_list,
        "data": data,
        "progress": progress,
        "loss": train_loss,                       # back-compat: training-loss curve
        "series": {                               # per-metric series for the dashboard plots
            "train_loss": train_loss,
            "eval_loss": _series(metrics, "eval_loss"),
            "lr": _series(metrics, "lr"),
            "grad_norm": _series(metrics, "grad_norm"),
            # FluxVLA loss components, sampled from Pegasus by _PegasusHwCache (empty for
            # models whose jsonl has no Action/Future Video Loss keys).
            "action_loss": _series_from_pairs(fluxvla_loss.get("action_loss")),
            "video_loss": _series_from_pairs(fluxvla_loss.get("video_loss")),
        },
        "partial_download_bytes": partial_bytes,
        "updated_at": progress.get("updated_at"),
    }


# --------------------------------------------------------------------------- #
#  Live data gathering
# --------------------------------------------------------------------------- #
_metrics_cache: dict = {"key": None, "data": []}


def _cached_metrics() -> list:
    """Parse metrics.jsonl via report_generator.load_metrics, cached by (mtime, size).

    The dashboard is polled ~every 1.5s by every client; re-parsing the whole (growing)
    file each time is the one cost that scales with run length, so we only re-parse when
    the file actually changes.
    """
    try:
        st = METRICS_PATH.stat()
        key = (st.st_mtime_ns, st.st_size)
    except OSError:
        return []
    if key != _metrics_cache["key"]:
        _metrics_cache["key"] = key
        _metrics_cache["data"] = rg.load_metrics(METRICS_PATH)
    return _metrics_cache["data"]


def _status_payload(config: dict, fluxvla_loss: dict | None = None) -> dict:
    state_dict = json.loads(STATE_PATH.read_text(encoding="utf-8")) if STATE_PATH.exists() else {}
    progress = pp.read()
    metrics = _cached_metrics()
    # Live partial-download size (works even for an in-flight run that predates progress.json).
    partial = None
    try:
        if state_dict.get("current") == "DOWNLOADING":
            zip_name = state_dict.get("data", {}).get("zip_name")
            if zip_name:
                # Per-model staging dir (matches training_monitor.build_finetune_cfg's own
                # local_dir), NOT the old flat config["local"]["download_dir"] -- that always
                # pointed at .../checkpoints/gr00t/ regardless of which model was actually
                # downloading (found alongside the same bug in training_monitor.py,
                # 2026-09-25). Falls back to the old flat value if plugin resolution fails,
                # matching this function's existing best-effort/no-crash contract.
                model_name = state_dict.get("model")
                try:
                    plugin = tplug.load_plugin(model_name or config["active_model"])
                    p = Path(plugin.checkpoint_output_dir)
                    download_dir = p if p.is_absolute() else REPO_ROOT / p
                except Exception:                  # noqa: BLE001
                    download_dir = Path(config["local"]["download_dir"])
                f = download_dir / zip_name
                if f.exists():
                    partial = f.stat().st_size
    except Exception:                            # noqa: BLE001
        partial = None
    return build_status(state_dict, progress, metrics, partial, fluxvla_loss)


# --------------------------------------------------------------------------- #
#  FluxVLA Action/Future-Video loss (sampled from Pegasus, not the local metrics.jsonl)
# --------------------------------------------------------------------------- #
def parse_fluxvla_loss_components(text: str) -> dict:
    """Parse ``_fluxvla_loss_cmd``'s ``step action_loss video_loss`` lines into
    ``{"action_loss": [[step, v], ...], "video_loss": [[step, v], ...]}``. Any line that is not
    exactly ``<int> <float> <float>`` (partial write, stderr noise) is skipped, never raised."""
    action: list = []
    video: list = []
    for raw in (text or "").splitlines():
        parts = raw.split()
        if len(parts) != 3:
            continue
        try:
            step = int(parts[0])
            action_loss = float(parts[1])
            video_loss = float(parts[2])
        except ValueError:
            continue
        action.append([step, action_loss])
        video.append([step, video_loss])
    return {"action_loss": action, "video_loss": video}


def _fluxvla_model_name(config: dict, state_dict: dict) -> str | None:
    """The active model (``state["model"]``, else the older ``state["profile"]``, else
    ``active_model``) if it is a ``fluxvla*`` model, else None."""
    model_name = state_dict.get("model", state_dict.get("profile")) or config.get("active_model")
    if not model_name or not str(model_name).startswith("fluxvla"):
        return None
    return model_name


def _resolve_fluxvla_run_dir(config: dict, state_dict: dict) -> str | None:
    """The active ``fluxvla*`` model's run dir (None for any other model, so no remote probe is
    spent on it). The ``output_dir`` TRAINING recorded in ``state["data"]`` wins over the static
    config value, so a relaunch into a fresh directory is picked up."""
    model_name = _fluxvla_model_name(config, state_dict)
    if model_name is None:
        return None
    model_cfg = (config.get("models") or {}).get(model_name) or {}
    run_dir = (state_dict.get("data") or {}).get("output_dir") or model_cfg.get("output_dir")
    return str(run_dir) if run_dir else None


def _resolve_fluxvla_run_dir_reloading(config: dict, state_dict: dict, loader) -> tuple:
    """``_resolve_fluxvla_run_dir``, re-reading config.yaml (via ``loader``) when the active
    ``fluxvla*`` model is missing from the current config, so a model block added after the
    dashboard started still gets its panel. Returns ``(config, run_dir)``; a failed reload
    keeps the old config."""
    run_dir = _resolve_fluxvla_run_dir(config, state_dict)
    model_name = _fluxvla_model_name(config, state_dict)
    if run_dir or model_name is None or model_name in (config.get("models") or {}):
        return config, run_dir
    try:
        fresh = loader()
    except Exception:                              # noqa: BLE001
        return config, run_dir
    return fresh, _resolve_fluxvla_run_dir(fresh, state_dict)


_FLUXVLA_LOSS_MAX_POINTS = 2000

# Remote stdlib-only python3 probe: reads every non-`run-metrics.jsonl` file in the run dir in
# name order (each `--resume` starts a new `<config>_<timestamp>.jsonl`; a later file's value
# for a re-run step wins), keeps rows with both Action and Future Video Loss, downsamples to
# ~_FLUXVLA_LOSS_MAX_POINTS plus the latest row and prints `step action_loss video_loss`.
# Vanished files and partial lines are skipped.
_FLUXVLA_LOSS_SCRIPT = f"""
import glob, json, os
run_dir = os.environ["FLUXVLA_RUN_DIR"]
files = sorted(
    p for p in glob.glob(os.path.join(run_dir, "*.jsonl"))
    if os.path.basename(p) != "run-metrics.jsonl"
)
rows = {{}}
for fp in files:
    try:
        fh = open(fp, "r", errors="replace")
    except OSError:
        continue
    with fh:
        for line in fh:
            line = line.strip()
            if not line:
                continue
            try:
                d = json.loads(line)
            except Exception:
                continue
            step = d.get("VLA Train/Step")
            al = d.get("VLA Train/Action Loss")
            vl = d.get("VLA Train/Future Video Loss")
            if step is None or al is None or vl is None:
                continue
            rows[int(step)] = (float(al), float(vl))
steps = sorted(rows)
n = len(steps)
stride = max(1, n // {_FLUXVLA_LOSS_MAX_POINTS} + 1)
last = steps[-1] if steps else None
for st in steps:
    if st % stride == 0 or st == last:
        al, vl = rows[st]
        print(st, al, vl)
"""


def _fluxvla_loss_cmd(run_dir: str) -> str:
    """The remote command that runs ``_FLUXVLA_LOSS_SCRIPT`` for ``run_dir``. ``run_dir`` is
    passed via the environment (one layer of shell quoting, none in the python text), and the
    output is ASCII-sanitized for the Jupyter channel."""
    return (f"export FLUXVLA_RUN_DIR={shlex.quote(run_dir)}; "
            f"python3 <<'PYEOF' | LC_ALL=C tr -cd '[:print:]\\n'\n{_FLUXVLA_LOSS_SCRIPT}\nPYEOF")


# --------------------------------------------------------------------------- #
#  Pegasus GPU/CPU snapshot (mirrors auto_finetune/webui.py's Server tab query)
# --------------------------------------------------------------------------- #
_HW_QUERY_CMD_BASE = (
    "echo ===GPU===; "
    "nvidia-smi --query-gpu=index,uuid,name,utilization.gpu,memory.used,memory.total,temperature.gpu "
    "--format=csv,noheader,nounits; "
    "echo ===APPS===; "
    "nvidia-smi --query-compute-apps=gpu_uuid,pid,process_name,used_memory --format=csv,noheader,nounits; "
    "echo ===CPU===; "
    "nproc; cat /proc/loadavg; free -m | awk 'NR==2{print $2, $3}'; "
)

# nvidia-smi's compute-app PIDs are host-namespace and unmappable to the container's own
# process tree (process_name comes back "[Not Found]" -- verified 2026-09-25), but the
# container's own /proc IS readable (same user), so find candidate GPU-using processes by
# matching python/torchrun with train/serve/eval in their command line, or by having
# CUDA_VISIBLE_DEVICES set, instead of going through nvidia-smi's PID list.
#
# This is deliberately narrowed *before* the per-process loop (fix for a review finding,
# 2026-09-26): the first cut (candidate-finding) forks a fixed, small number of processes
# regardless of box size (one `ps`, one `grep`), but the per-process loop below forks ~5
# processes per candidate, and Pegasus is shared with other users who between them can have
# 60-100+ python processes running (verified live) -- unfiltered, that loop alone was ~300+
# forks every poll. Narrowing to args that actually look like training/inference, or
# processes with CUDA_VISIBLE_DEVICES set, cuts the candidate count by an order of magnitude
# before any per-pid work happens, and a `head -n 80` hard-caps the remainder; the number of
# candidates dropped by the cap is reported back as ===PROCS_TRUNCATED=== so the UI/caller
# knows when the box is busy enough that the cap actually bit.
# `<defunct>` zombies match the args grep but have no real environ/cwd (reading them errors
# out) and aren't running anything -- excluded up front.
# Caps ``$allpids`` (expected: one pid per line, already produced by the caller) to 80 and
# reports how many were dropped as ``$trunc``, leaving the capped list in ``$pids``. Factored
# out of ``_PROCS_PROBE_CMD`` so a test can run *this exact snippet* (not a hand-written
# stand-in) against a synthetic ``$allpids`` via ``bash -c`` and check ``$trunc`` directly --
# see ``ProcsCapSnippetTests`` in test_dashboard.py, added after a review finding (round 2)
# that both counts here used to silently always be 0 (grep BRE vs ERE bug, see comment below).
_PROCS_CAP_SNIPPET = (
    # Both counts MUST use `-E` (extended regex): in POSIX basic regex (grep's default) `+`
    # is a literal character, not "one or more", so `grep -c '^[0-9]+$'` never matches a bare
    # digit string. That bug shipped once already -- confirmed locally with 100 synthetic
    # pids capped at 80: printed `total=0 kept=0 trunc=0` instead of `trunc=20`.
    "total=$(printf '%s\\n' \"$allpids\" | grep -cE '^[0-9]+$'); "
    "pids=$(printf '%s\\n' \"$allpids\" | head -n 80); "
    "kept=$(printf '%s\\n' \"$pids\" | grep -cE '^[0-9]+$'); "
    "trunc=$((total - kept)); [ \"$trunc\" -lt 0 ] && trunc=0; "
)

_PROCS_PROBE_CMD = (
    "echo ===PROCS===; "
    "argpids=$(ps -eo pid=,args= | grep -v defunct | "
    "grep -E '(torchrun|torch\\.distributed\\.run|python[0-9.]*).*\\b(train|serve|eval)\\b' | "
    "awk '{print $1}'); "
    "cvdpids=$(grep -al 'CUDA_VISIBLE_DEVICES=' /proc/[0-9]*/environ 2>/dev/null | "
    "sed -E 's#/proc/([0-9]+)/environ#\\1#'); "
    "allpids=$(printf '%s\\n%s\\n' \"$argpids\" \"$cvdpids\" | grep -E '^[0-9]+$' | sort -un); "
    + _PROCS_CAP_SNIPPET +
    # One combined `ps -o pid=,ppid=,user=,etime=,args=` per candidate (not four separate
    # `ps -o X= -p $pid` calls) -- halves the per-candidate fork count on top of the
    # candidate-set narrowing above.
    "for pid in $pids; do "
    "read -r _ ppid user etime args <<< \"$(ps -o pid=,ppid=,user=,etime=,args= -p $pid 2>/dev/null)\"; "
    "[ -z \"$args\" ] && continue; "            # candidate pid exited between selection and here
    "cwd=$(readlink /proc/$pid/cwd 2>/dev/null); "
    # The stderr redirect must precede the input redirect: bash opens `< file` itself (not
    # `tr`) and, on a permission error, writes the "Permission denied" diagnostic to the
    # then-still-live stderr *before* a trailing `2>/dev/null` would take effect -- verified
    # live on Pegasus 2026-09-25, where it spliced mid-record into the tab-separated stdout
    # and corrupted parsing. Put `2>/dev/null` first so it's already in effect when the
    # `< /proc/$pid/environ` open is attempted.
    "cvd=$(tr '\\0' '\\n' 2>/dev/null < /proc/$pid/environ | sed -n 's/^CUDA_VISIBLE_DEVICES=//p'); "
    "args300=$(printf '%s' \"$args\" | cut -c1-300); "
    "printf '%s\\t%s\\t%s\\t%s\\t%s\\t%s\\t%s\\n' \"$pid\" \"$ppid\" \"$user\" \"$etime\" \"$cvd\" \"$cwd\" \"$args300\"; "
    "done | LC_ALL=C tr -cd '[:print:]\\n\\t'; "
    "echo ===PROCS_TRUNCATED===; echo \"$trunc\""
)

# Cheap stand-in for ticks where the (expensive) process probe isn't due -- see
# ``_PegasusHwCache._PROCS_EVERY_N_TICKS``. Keeps the same ``===PROCS===``/
# ``===PROCS_TRUNCATED===`` markers so ``parse_pegasus_hw`` doesn't need two code paths.
_PROCS_SKIP_CMD = "echo ===PROCS===; echo ===PROCS_TRUNCATED===; echo 0"

# Full probe (used every Nth tick) vs. the light one used the rest of the time.
_HW_QUERY_CMD = _HW_QUERY_CMD_BASE + _PROCS_PROBE_CMD
_HW_QUERY_CMD_LIGHT = _HW_QUERY_CMD_BASE + _PROCS_SKIP_CMD

# Own runs live under this prefix on Pegasus (see task-13 brief); mark them distinctly in the UI.
_OWN_RUN_PREFIX = "/data/VLA/tingying/"


def _to_int(s: str) -> int | None:
    try:
        return int(float(s))
    except ValueError:
        return None


def _sections(text: str, names: tuple[str, ...]) -> dict[str, list[str]]:
    """Split ``echo ===NAME===``-delimited command output into named line-lists.

    A marker not in ``names`` (e.g. ``===PROCS===`` when a caller only wants ``("GPU",)``)
    resets the current section to "none" rather than letting its lines leak into whatever
    section came before it.
    """
    sections: dict[str, list[str]] = {n: [] for n in names}
    cur = None
    for raw in text.splitlines():
        ln = raw.strip()
        if ln.startswith("===") and ln.endswith("==="):
            name = ln.strip("=")
            cur = name if name in names else None
            continue
        if cur and ln:
            sections[cur].append(ln)
    return sections


def _procs_truncated(text: str) -> int:
    """Parse the ``===PROCS_TRUNCATED===`` count ``_PROCS_PROBE_CMD``/``_PROCS_SKIP_CMD``
    always emit -- how many candidate processes the remote ``head -n 80`` cap dropped this
    probe (0 when under the cap, or when the process probe didn't run this tick)."""
    lines = _sections(text, ("PROCS_TRUNCATED",))["PROCS_TRUNCATED"]
    if not lines:
        return 0
    return _to_int(lines[0]) or 0


def parse_pegasus_hw(text: str) -> dict:
    """Parse ``_HW_QUERY_CMD``'s output into
    ``{gpus: [{index,name,util,mem_used_mb,mem_total_mb,temp_c,procs,jobs}],
       apps: [{gpu_index,pid,name,mem_mb}], cpu: {...} | None,
       procs: [...], procs_truncated: int, jobs: [...]}`` (pure — unit-tested).

    Compute-app rows only carry the GPU's uuid, not its index, so the GPU section's own
    uuid->index mapping (parsed first) resolves ``apps[i]["gpu_index"]`` and each process's
    ``CUDA_VISIBLE_DEVICES`` (see ``parse_pegasus_procs``/``_cvd_to_gpus``).

    ``apps`` is kept for compatibility (some callers/tests still read it) but the dashboard no
    longer renders it (round-3 user-feedback fix, 2026-09-26): it only ever shows nvidia-smi's
    own host-namespace PIDs with ``process_name`` = "[Not Found]", which was never actionable.
    ``jobs`` (from ``group_pegasus_jobs``) is what the UI renders instead of raw ``procs``.
    """
    sections = _sections(text, ("GPU", "APPS", "CPU"))

    uuid_to_index: dict[str, int] = {}
    gpus = []
    for ln in sections["GPU"]:
        parts = [p.strip() for p in ln.split(",")]
        if len(parts) < 7:
            continue
        idx = _to_int(parts[0])
        if idx is None:
            continue
        uuid_to_index[parts[1]] = idx
        gpus.append({"index": idx, "name": parts[2], "util": _to_int(parts[3]),
                     "mem_used_mb": _to_int(parts[4]), "mem_total_mb": _to_int(parts[5]),
                     "temp_c": _to_int(parts[6])})

    apps = []
    for ln in sections["APPS"]:
        parts = [p.strip() for p in ln.split(",")]
        if len(parts) < 4:
            continue
        apps.append({"gpu_index": uuid_to_index.get(parts[0]), "pid": _to_int(parts[1]),
                     "name": parts[2], "mem_mb": _to_int(parts[3])})

    cpu = None
    cl = sections["CPU"]
    if len(cl) >= 3:
        try:
            cores = int(cl[0])
            load1, load5, load15 = (float(x) for x in cl[1].split()[:3])
            mem_total, mem_used = (int(x) for x in cl[2].split()[:2])
            cpu = {"cores": cores, "load1": load1, "load5": load5, "load15": load15,
                   "mem_total_mb": mem_total, "mem_used_mb": mem_used}
        except (ValueError, IndexError):
            cpu = None

    procs = parse_pegasus_procs(text)
    for p in procs:
        p["gpus"] = _cvd_to_gpus(p["cvd"], uuid_to_index)
    jobs = group_pegasus_jobs(procs)
    for g in gpus:
        g["procs"] = [p for p in procs
                     if p["gpus"] == "all" or g["index"] in p["gpus"]]
        g["jobs"] = [j for j in jobs
                    if j["gpus"] == "all" or g["index"] in j["gpus"]]

    return {"gpus": gpus, "apps": apps, "cpu": cpu, "procs": procs,
            "procs_truncated": _procs_truncated(text), "jobs": jobs}


def parse_pegasus_procs(text: str) -> list[dict]:
    """Parse the ``===PROCS===`` section of ``_HW_QUERY_CMD``'s output into
    ``[{pid,ppid,user,etime,cvd,cwd,args,mine}]`` (pure — unit-tested).

    Each line is ``pid\\tppid\\tuser\\tetime\\tcvd\\tcwd\\targs`` (tab-separated; ``args`` is
    everything after the 6th tab, truncated to ~300 chars remotely). ``cvd`` is the raw
    ``CUDA_VISIBLE_DEVICES`` value (may be empty/unset, an index list, or a uuid list) --
    resolving it to GPU indices is ``_cvd_to_gpus``'s job, not this function's, so this parser
    stays independent of any particular ``nvidia-smi`` snapshot's uuid->index mapping.

    This is the raw, *uncollapsed* candidate list -- every matched process, one row each,
    parent/child links (``ppid``) intact. An earlier version collapsed a torchrun parent into
    its child here; that's superseded by ``group_pegasus_jobs``, which needs the full,
    unflattened tree to build a job's whole launch chain (shell wrapper -> torchrun -> rank
    script), not just its immediate parent (round-3 user-feedback fix, 2026-09-26: users don't
    want one row per process at all, they want one row per *job*).
    """
    procs = []
    for ln in _sections(text, ("PROCS",))["PROCS"]:
        parts = ln.split("\t")
        if len(parts) < 7:
            continue
        pid, ppid, user, etime, cvd, cwd = parts[:6]
        args = "\t".join(parts[6:])
        procs.append({"pid": _to_int(pid), "ppid": _to_int(ppid), "user": user,
                      "etime": etime, "cvd": cvd, "cwd": cwd, "args": args,
                      "mine": _OWN_RUN_PREFIX in cwd or _OWN_RUN_PREFIX in args})
    return procs


def _cvd_to_gpus(cvd: str, uuid_to_index: dict[str, int]) -> "list[int] | str":
    """Resolve a raw ``CUDA_VISIBLE_DEVICES`` value to GPU indices (pure — unit-tested).

    An empty string here is ambiguous by construction, not by nvidia semantics: the remote
    probe's ``sed -n 's/^CUDA_VISIBLE_DEVICES=//p'`` produces the same empty string whether
    the variable was truly unset (nvidia's "all GPUs visible") or explicitly set to the empty
    string ``CUDA_VISIBLE_DEVICES=""`` (which, if it ever happened, would mean "no GPUs") --
    the shell pipeline that built ``cvd`` cannot tell those two apart, so both are treated as
    ``"all"`` (the far more common real-world case; a genuine empty-string CVD is not a
    scenario we've seen on Pegasus). Entries may be plain indices ("0", "0,1") or GPU uuids;
    uuids are resolved via the same GPU-section uuid->index map ``parse_pegasus_hw`` builds
    for ``apps``. A non-empty ``cvd`` whose token(s) don't resolve to any known GPU (e.g. a
    uuid not in this snapshot's GPU list) returns ``[]`` -- distinct from ``"all"`` -- so a
    caller can route it to an "unresolved" bucket instead of silently matching every GPU.
    """
    cvd = (cvd or "").strip()
    if not cvd:
        return "all"
    out = []
    for tok in cvd.split(","):
        tok = tok.strip()
        if not tok:
            continue
        if tok.lstrip("-").isdigit():
            out.append(int(tok))
        elif tok in uuid_to_index:
            out.append(uuid_to_index[tok])
    return out


# --------------------------------------------------------------------------- #
#  Job grouping (Task 13, round 3 -- one row per job, not one row per process)
# --------------------------------------------------------------------------- #
# Children inherit CUDA_VISIBLE_DEVICES (and often duplicate their parent's whole argv, e.g.
# multiprocessing dataloader-worker forks), so a single training job legitimately fans out into
# a wrapper shell script, a `sleep`/`tail` watchdog or two, a torchrun launcher, a rank process,
# several dataloader-worker forks, and a handful of torch compile-worker `__main__.py`
# children -- all candidates by this probe's own rules, and all one job to a human. This groups
# ``parse_pegasus_procs``'s flat, uncollapsed list back into one entry per connected process
# tree ("job"), so the UI shows exactly what a user launched, not what the kernel forked.
_TRIVIAL_HELPER_BASENAMES = {"sleep", "tail", "grep"}
_SHELL_BASENAMES = {"bash", "sh", "-bash", "-sh", "dash"}


def _first_token(args: str) -> str:
    args = (args or "").strip()
    return args.split()[0] if args else ""


def _basename(path: str) -> str:
    return path.rsplit("/", 1)[-1] if path else ""


def _is_trivial_helper(args: str) -> bool:
    """A process that's only ever noise: never its own job, never part of a launch chain --
    counted toward a job's ``n_children`` if it happens to be a descendant of one, otherwise
    dropped outright (never promoted to be a job root on its own)."""
    args = (args or "").strip()
    if not args:
        return True                                 # no info at all -- can't be a real job
    base = _basename(_first_token(args))
    if base in _TRIVIAL_HELPER_BASENAMES:
        return True
    if base in _SHELL_BASENAMES:
        # A *bare* shell (no script/command argument) is noise; `bash run_x.sh` or
        # `bash -c "..."` is a real launch step and stays.
        rest = [t for t in args.split()[1:] if not t.startswith("-")]
        return len(rest) == 0
    return False


def _is_launcher(args: str) -> bool:
    return "torchrun" in args or "torch.distributed.run" in args


def _node_role(args: str) -> str:
    """Classify one process's command line for job-grouping purposes: "launcher" (torchrun),
    "script" (some other python file, e.g. a training/eval script or a torch compile worker),
    or "other" (a shell wrapper, or anything else)."""
    if _is_launcher(args):
        return "launcher"
    if re.search(r"\S*\.py\b", args or ""):
        return "script"
    return "other"


def _chain_label(args: str) -> str:
    """The basename to show for one node in a job's launch chain."""
    if _is_launcher(args):
        return "torchrun"
    m = re.search(r"(\S*\.py)\b", args or "")
    if m:
        return _basename(m.group(1))
    parts = (args or "").strip().split()
    if parts and _basename(parts[0]) in _SHELL_BASENAMES:
        # `bash run_x.sh ...` -> show the script, not the shell binary.
        for tok in parts[1:]:
            if not tok.startswith("-"):
                return _basename(tok)
    return _basename(_first_token(args)) or "(unknown)"


def _job_gpus(tree: list[dict]) -> "list[int] | str":
    """Union of GPUs across a job's whole tree. In practice every member shares the same
    CUDA_VISIBLE_DEVICES (children inherit it), so this is almost always a single value
    repeated; union handles the odd case without extra bookkeeping."""
    gpus: set[int] = set()
    any_all = False
    for p in tree:
        g = p.get("gpus")
        if g == "all":
            any_all = True
        elif isinstance(g, list):
            gpus.update(g)
    if gpus:
        return sorted(gpus)
    return "all" if any_all else []


def group_pegasus_jobs(procs: list[dict]) -> list[dict]:
    """Group ``parse_pegasus_procs``'s flat, uncollapsed candidate list (each dict must also
    carry a resolved ``gpus`` field, as ``parse_pegasus_hw`` attaches via ``_cvd_to_gpus``)
    into one entry per job (pure — unit-tested).

    A job is a connected tree of candidate processes (linked by ``ppid``) whose root is the
    top-most candidate ancestor -- i.e. a process whose own ``ppid`` isn't itself a candidate
    in this list. (Any non-candidate process in between, e.g. one the probe's narrowing
    excluded, breaks that connectivity and starts a new job; that's a known limitation of
    grouping from a candidate-only snapshot, not a bug.) A trivial helper (``sleep``, ``tail``,
    ``grep``, a bare ``bash``/``sh``) is never a job's root on its own -- it's dropped if it
    has no candidate parent, or folded into its job's ``n_children`` count if it does.

    Each returned job is ``{root_pid, chain: [str,...], main_script: {base, full},
    cwd, user, etime, gpus, n_children, mine, pids: [int,...]}``:

    - ``chain``: the root's own script/command basename, then each intermediate launcher's
      basename, down to (and including) ``main_script``'s basename -- e.g.
      ``["run_x.sh", "torchrun", "train.py"]``.
    - ``main_script``: the shallowest node (fewest hops from the root) whose args contain a
      ``.py`` file and aren't a torchrun launcher -- the rank/main process, not a deeper
      dataloader-worker or compile-worker fork (those are always children of it, hence deeper).
      Falls back to the root itself if no tree member looks like a python script.
    - ``mine``: from the *root* only (cwd or args under ``/data/VLA/tingying/``), not any
      descendant -- matches how a user thinks of "is this my job", not "does any subprocess
      happen to live under my path".
    - ``n_children``: tree size minus 1 (the root itself isn't a "child").
    """
    by_pid = {p["pid"]: p for p in procs if p["pid"] is not None}
    children_of: dict[int, list[dict]] = {}
    for p in procs:
        children_of.setdefault(p["ppid"], []).append(p)

    roots = [p for p in procs
            if p["pid"] is not None and p["ppid"] not in by_pid
            and not _is_trivial_helper(p["args"])]

    jobs = []
    for root in roots:
        # BFS the tree, tracking depth (hops from root) as we go.
        tree = [root]
        depth = {root["pid"]: 0}
        frontier = [root]
        while frontier:
            nxt = []
            for cur in frontier:
                for c in children_of.get(cur["pid"], []):
                    if c["pid"] in depth:            # defends against a malformed/cyclic ppid
                        continue
                    depth[c["pid"]] = depth[cur["pid"]] + 1
                    tree.append(c)
                    nxt.append(c)
            frontier = nxt

        script_nodes = [p for p in tree if _node_role(p["args"]) == "script"]
        main = min(script_nodes, key=lambda p: (depth[p["pid"]], p["pid"])) if script_nodes else root

        # Ancestor path from `main` up to `root`, for the launch chain.
        path = [main]
        cur = main
        while cur["pid"] != root["pid"]:
            cur = by_pid.get(cur["ppid"])
            if cur is None:                          # shouldn't happen -- tree came from by_pid
                break
            path.append(cur)
        path.reverse()

        m = re.search(r"\S*\.py\b", main["args"] or "")
        main_full = m.group(0) if m else main["args"]

        jobs.append({
            "root_pid": root["pid"],
            "chain": [_chain_label(p["args"]) for p in path],
            "main_script": {"base": _basename(main_full) or "(unknown)", "full": main_full},
            "cwd": root["cwd"], "user": root["user"], "etime": root["etime"],
            "gpus": _job_gpus(tree),
            "n_children": len(tree) - 1,
            "mine": _OWN_RUN_PREFIX in (root["cwd"] or "") or _OWN_RUN_PREFIX in (root["args"] or ""),
            "pids": [p["pid"] for p in tree],
        })
    return jobs


class _PegasusHwCache:
    """Background-refreshed snapshot of Pegasus GPU/CPU stats.

    A daemon thread refreshes every ``interval`` seconds so HTTP requests never block on
    the network hop (matches this file's own ``_metrics_cache``/never-block philosophy).
    On any failure the session is dropped so the next tick reconnects, and the last error
    is surfaced in the payload instead of going silently stale.

    ``connect_with_retry``/``pg.sh`` use a requests session without a connect/read timeout.
    ``_ITER_TIMEOUT_S`` bounds each refresh so a stuck network call cannot freeze the cache;
    the worker is a daemon and may finish independently.

    The process probe (``_PROCS_PROBE_CMD``) is much more expensive than the GPU/CPU query --
    it forks several processes per candidate on the remote box -- so it only runs every
    ``_PROCS_EVERY_N_TICKS`` ticks (~60s at the default 5s ``interval``, slowed from ~30s per
    a round-3 user-feedback fix, 2026-09-26); GPU util/mem still refreshes every tick, and
    ``procs``/``procs_truncated``/``jobs`` are carried over from the last probe on the ticks
    in between.
    """
    _ITER_TIMEOUT_S = 90.0
    _PROCS_EVERY_N_TICKS = 12

    def __init__(self, config: dict, interval: float = 5.0, start: bool = True):
        self._config = config
        self._interval = interval
        self._session = None
        self._executor = ThreadPoolExecutor(max_workers=1, thread_name_prefix="pegasus-hw")
        self._tick_count = 0
        self._last_procs: list = []
        self._last_procs_truncated = 0
        self._last_jobs: list = []
        self._last_fluxvla_run_dir: str | None = None
        self._last_fluxvla_action_loss: list = []
        self._last_fluxvla_video_loss: list = []
        self.value: dict = {"gpus": [], "apps": [], "cpu": None, "procs": [], "jobs": [],
                            "procs_truncated": 0, "action_loss": [], "video_loss": [],
                            "error": "not fetched yet", "updated_at": None}
        if start:
            threading.Thread(target=self._loop, daemon=True).start()

    def _fetch_once(self) -> dict:
        if self._session is None:
            self._session = gpu_monitor.connect_with_retry(self._config)
        # tick 0 is due so the first fetch ever made always has real process data, not a
        # 30s-long "not fetched yet" gap.
        due = (self._tick_count % self._PROCS_EVERY_N_TICKS) == 0
        self._tick_count += 1
        cmd = _HW_QUERY_CMD if due else _HW_QUERY_CMD_LIGHT
        out, rc = pg.sh(self._session, cmd, timeout=20)
        if rc != 0:
            raise RuntimeError(f"hw query failed (rc={rc}): {out.strip()[:200]}")
        parsed = parse_pegasus_hw(out)
        if due:
            self._last_procs = parsed["procs"]
            self._last_procs_truncated = parsed["procs_truncated"]
            self._last_jobs = parsed["jobs"]
        else:
            # This tick's command didn't run the process probe -- reuse the last one's
            # results, but recompute each GPU's `procs`/`jobs` against the freshly parsed GPU
            # list (util/mem still update every tick even though `procs`/`jobs` don't).
            parsed["procs"] = self._last_procs
            parsed["procs_truncated"] = self._last_procs_truncated
            parsed["jobs"] = self._last_jobs
            for g in parsed["gpus"]:
                g["procs"] = [p for p in self._last_procs
                             if p["gpus"] == "all" or g["index"] in p["gpus"]]
                g["jobs"] = [j for j in self._last_jobs
                            if j["gpus"] == "all" or g["index"] in j["gpus"]]
        if due:
            self._refresh_fluxvla_loss()
        # Use local time to match pipeline_state.py's `_now()` timestamps.
        return {**parsed, "action_loss": self._last_fluxvla_action_loss,
                "video_loss": self._last_fluxvla_video_loss, "error": None,
                "updated_at": datetime.datetime.now().isoformat()}

    def _refresh_fluxvla_loss(self) -> None:
        """Probe FluxVLA's metrics jsonl for Action/Future Video loss on the process probe's
        ~60s cadence. Never raises: a failed probe keeps the last data, but a run-dir change
        clears the old run's points first so they are never shown for the new run."""
        try:
            state_dict = (json.loads(STATE_PATH.read_text(encoding="utf-8"))
                         if STATE_PATH.exists() else {})
        except Exception:                          # noqa: BLE001
            return
        self._config, run_dir = _resolve_fluxvla_run_dir_reloading(
            self._config, state_dict, pc.load_config)
        if run_dir != self._last_fluxvla_run_dir:
            self._last_fluxvla_run_dir = run_dir
            self._last_fluxvla_action_loss = []
            self._last_fluxvla_video_loss = []
        if not run_dir:
            return
        try:
            out, rc = pg.sh(self._session, _fluxvla_loss_cmd(run_dir), timeout=30)
            if rc != 0:
                return                              # keep last good data
            parsed_loss = parse_fluxvla_loss_components(out)
            self._last_fluxvla_action_loss = parsed_loss["action_loss"]
            self._last_fluxvla_video_loss = parsed_loss["video_loss"]
        except Exception:                           # noqa: BLE001 - keep last good data
            pass

    def _tick(self) -> None:
        """One refresh attempt, bounded by ``_ITER_TIMEOUT_S``. Split out from ``_loop``
        (a bare ``while True``) so tests can drive a single iteration deterministically."""
        try:
            self.value = self._executor.submit(self._fetch_once).result(
                timeout=self._ITER_TIMEOUT_S)
        except FutureTimeoutError:
            # The worker thread is still blocked in the network call and will finish
            # (and update self._session) whenever it eventually does -- but this loop
            # gives up waiting on it so a wedged connection can't freeze the whole cache.
            # Force a fresh session/executor slot for the next tick rather than queuing
            # behind the stuck one.
            self._session = None
            self.value = {**self.value, "error": f"hw query timed out after {self._ITER_TIMEOUT_S:.0f}s"}
            self._executor = ThreadPoolExecutor(max_workers=1, thread_name_prefix="pegasus-hw")
        except Exception as e:                    # noqa: BLE001 - never kill the poll thread
            self._session = None                   # force reconnect next tick
            self.value = {**self.value, "error": str(e)}

    def _loop(self) -> None:
        while True:
            self._tick()
            time.sleep(self._interval)


# --------------------------------------------------------------------------- #
#  HTTP server
# --------------------------------------------------------------------------- #
def make_handler(config: dict):
    hw_cache = _PegasusHwCache(config)

    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *_):              # silence per-request console spam
            pass

        def _send(self, body: bytes, ctype: str, cache: bool = False):
            self.send_response(200)
            self.send_header("Content-Type", ctype)
            self.send_header("Content-Length", str(len(body)))
            if cache:
                self.send_header("Cache-Control", "max-age=86400")
            self.end_headers()
            self.wfile.write(body)

        def do_GET(self):
            try:
                if self.path.startswith("/api/status"):
                    payload = json.dumps(_status_payload(config, hw_cache.value)).encode("utf-8")
                    self._send(payload, "application/json")
                elif self.path.startswith("/api/pegasus_hw"):
                    payload = json.dumps(hw_cache.value).encode("utf-8")
                    self._send(payload, "application/json")
                elif self.path.startswith("/vendor/chart"):
                    self._send(CHARTJS_PATH.read_bytes(), "application/javascript", cache=True)
                elif self.path in ("/", "/index.html"):
                    self._send(DASHBOARD_HTML.read_bytes(), "text/html; charset=utf-8")
                else:
                    self.send_error(404)
            except BrokenPipeError:
                pass
            except Exception as e:               # noqa: BLE001 - never crash the server
                self.send_error(500, str(e))

        def do_POST(self):
            try:
                if self.path.startswith("/api/stop"):
                    import training_monitor as tm
                    from pipeline_state import PipelineState
                    state = PipelineState.load()
                    msg = tm.stop_run(config, state)
                    state.stop(state.current)    # mark state so --status is honest (matches --stop)
                    self._send(json.dumps({"ok": True, "message": msg}).encode("utf-8"),
                               "application/json")
                else:
                    self.send_error(404)
            except Exception as e:               # noqa: BLE001
                self._send(json.dumps({"ok": False, "message": str(e)}).encode("utf-8"),
                           "application/json")

    return Handler


def _lan_ip() -> str:
    s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    try:
        s.connect(("8.8.8.8", 80))
        return s.getsockname()[0]
    except Exception:                            # noqa: BLE001 - offline (e.g. on LAN)
        return "127.0.0.1"
    finally:
        s.close()


def serve(host: str = "0.0.0.0", port: int = 8770, config_path: str | None = None) -> None:
    """Start the read-only dashboard server (reused by the CLI and trainbot.py)."""
    config = pc.load_config(config_path)
    httpd = ThreadingHTTPServer((host, port), make_handler(config))
    print(f"Dashboard:  http://localhost:{port}")
    if host == "0.0.0.0":
        print(f"On LAN/phone:  http://{_lan_ip()}:{port}")
    print("Ctrl-C to stop.")
    try:
        httpd.serve_forever()
    except KeyboardInterrupt:
        httpd.shutdown()


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--host", default="0.0.0.0", help="bind host (default 0.0.0.0 for LAN)")
    ap.add_argument("--port", type=int, default=8770)
    ap.add_argument("--config", help="path to config.yaml")
    args = ap.parse_args()
    serve(args.host, args.port, args.config)


if __name__ == "__main__":
    main()
