"""Export HDMI sim episodes into ForceHarness fhmon's run-folder layout.

<out>/<batch>/<condition with '/' -> '__'>__<attemptN>/episode.json      (record version free_task/1)
<out>/<batch>/<...>/action_NN.json                                        (one primitive report per call)
<out>/index.json                                                          (what was exported, from where)

Layout reference: third_party/forceharness_fhmon/fhmon/episodes.py (FreeAdapter). episode.json keeps
fhmon's fields (version, task_id, condition, mode, model, started, ended, finished, scored, outcome,
actions[{name, args, termination, receipt{text}}], duration_s, peak_force_N, instruction) and adds an
"hdmi" block with the HDMI panel data (nodes, call sources, escalation, R13, contact time).
action_NN.json carries primitive/params/termination/t_start/t_end/wrench_rows [t, Fx, Fy, Fz, Tx, Ty, Tz]
(N and N·m, tared, controller frame H, t in s since motion start) when diagnostic.npz exists.
Never writes inside episode folders.
"""
from __future__ import annotations

import argparse
import json
import os
import time
from pathlib import Path
from typing import List, Optional

from . import __version__
from .data import (DEFAULT_SKILL_ROOT, MONITOR_DIR, SummaryCache, artifact_dir, find_episode_dirs, list_batches,
                   read_json, signature)

DEFAULT_EXPORT_DIR = MONITOR_DIR / "exports"
MAX_WRENCH_ROWS = 400


def slug(ep_id: str) -> str:
    parts = ep_id.split("/")
    return "__".join(parts[1:]) or parts[0]


def _receipt(c: dict) -> str:
    txt = f"{c['name']}: {c.get('termination')}"
    if c.get("duration_s") is not None:
        txt += f" after {c['duration_s']:.1f} s"
    if c.get("flags"):
        txt += " flags=" + ",".join(map(str, c["flags"]))
    if c.get("text"):
        txt = str(c["text"])
    return txt


def _wrench_windows(ep_dir: Path, calls: List[dict]) -> dict:
    """{call n: [[t, fx, fy, fz, tx, ty, tz], ...]} from diagnostic.npz (torque N·mm -> N·m)."""
    art = artifact_dir(ep_dir)
    path = art / "diagnostic.npz" if art else None
    if path is None or not path.exists():
        return {}
    import numpy as np
    with np.load(path, allow_pickle=False) as z:
        tick = z["tick"]
        ms = int(z["motion_start_tick"])
        dt = float(z["dt_s"])
        w = z["tared_wrench"]
    t = (tick - ms) * dt
    out = {}
    for c in calls:
        if c.get("t0") is None or c.get("t1") is None or c.get("layer") != "L0":
            continue
        sel = np.flatnonzero((t >= c["t0"] - 1e-9) & (t <= c["t1"] + 1e-9))
        if sel.size == 0:
            continue
        if sel.size > MAX_WRENCH_ROWS:
            sel = sel[np.linspace(0, sel.size - 1, MAX_WRENCH_ROWS).astype(int)]
        rows = np.column_stack([t[sel], w[sel, :3], w[sel, 3:6] / 1000.0])
        rows = np.where(np.isfinite(rows), rows, 0.0)
        out[c["n"]] = [[round(float(v), 5) for v in r] for r in rows]
    return out


def build_record(summary: dict) -> dict:
    calls = summary.get("calls") or []
    peaks = [summary.get(k) for k in ("rim_peak_n", "in_hole_peak_n", "withdraw_peak_n")]
    peaks = [p for p in peaks if isinstance(p, (int, float))]
    layer = (summary.get("escalation") or {}).get("current")
    seated = summary.get("truth_seated")
    status = summary.get("status")
    ended = status in ("finished", "error", "failed")
    model = "relay" if layer == "L2" else f"{summary.get('program') or 'vision_entry'} (code skill)"
    hdmi_keys = ("id", "batch", "condition", "attempt", "kind", "program", "outcome", "truth_seated", "truth_depth_mm",
                 "rim_peak_n", "in_hole_peak_n", "withdraw_peak_n", "loaded_peak_inhand_deg", "contact_s", "r13_deg",
                 "r13_source", "rot_to_end_deg", "unload_result", "withdraw_result", "seat_check", "sim_s", "dt_s",
                 "t_first_contact", "nodes_visited", "escalation", "notes", "status", "setup", "oracle",
                 "runner_logs", "peak_axial_n", "peak_lateral_n", "peak_moment_nmm")
    return dict(
        version="free_task/1", task_id="free", mode="sim", condition=summary["condition"],
        instruction=f"Insert HDMI (UniVTAC sim, {summary['batch']}) · {summary['condition']}",
        model=model, model_name="ForceHarness agent" if layer == "L2" else None,
        started=summary.get("start_utc"), ended=ended, finished=status == "finished",
        scored=seated is not None, outcome=("success" if seated else "failure") if seated is not None else None,
        model_success=None, valid_episode=status == "finished",
        duration_s=summary.get("sim_s"), peak_force_N=max(peaks) if peaks else None,
        actions=[dict(name=c["name"], args=c.get("params") or {}, termination=c.get("termination"),
                      receipt=dict(text=_receipt(c)), source=c.get("source"), layer=c.get("layer"),
                      node=c.get("node")) for c in calls],
        hdmi=dict({k: summary.get(k) for k in hdmi_keys}, exporter=f"hdmimon {__version__}",
                  calls=[{k: c.get(k) for k in ("n", "name", "source", "layer", "node", "termination", "duration_s",
                                                 "t0", "t1", "retry")} for c in calls]))


def build_action(c: dict, rows: Optional[list]) -> dict:
    import math
    peak_f = peak_t = None
    if rows:
        peak_f = round(max(math.sqrt(r[1] ** 2 + r[2] ** 2 + r[3] ** 2) for r in rows), 4)
        peak_t = round(max(math.sqrt(r[4] ** 2 + r[5] ** 2 + r[6] ** 2) for r in rows), 6)
    q = c.get("quantities") or {}
    quantities = [dict(name=k, **(v if isinstance(v, dict) else {"value": v})) for k, v in q.items()]
    return dict(primitive=c["name"], params=c.get("params") or {}, termination=c.get("termination"),
                t_start=c.get("t0"), t_end=c.get("t1"), wrench_rows=rows or [], peak_force=peak_f, peak_torque=peak_t,
                events=c.get("events") or [], n_steps=len(rows or []), quantities=quantities,
                derived=dict(source=c.get("source"), layer=c.get("layer"), node=c.get("node"),
                             duration_s=c.get("duration_s"), timing="approx_from_phases" if c.get("layer") == "L0"
                             else "runner_sim_time", torque_unit="N·m (from N·mm)"),
                flags=c.get("flags") or [])


def _write_json(path: Path, obj) -> None:
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_text(json.dumps(obj, ensure_ascii=False, indent=1, default=str))
    os.replace(tmp, path)


def export_episode(cache: SummaryCache, ep_dir: Path, out_root: Path, force: bool = False) -> dict:
    ep_dir = Path(ep_dir).resolve()
    out_root = Path(out_root).resolve()
    if out_root == ep_dir or ep_dir in out_root.parents:
        raise ValueError("refusing to export inside an episode folder")
    summary = cache.get(ep_dir)
    dest = out_root / summary["batch"] / slug(summary["id"])
    sig = json.loads(json.dumps(signature(ep_dir)))
    old = read_json(dest / "episode.json")
    if (not force and isinstance(old, dict) and (old.get("hdmi") or {}).get("source_signature") == sig
            and (old.get("hdmi") or {}).get("status") == summary.get("status")):
        return dict(id=summary["id"], dest=str(dest), skipped=True, actions=len(old.get("actions") or []))
    dest.mkdir(parents=True, exist_ok=True)
    record = build_record(summary)
    record["hdmi"]["source_signature"] = sig
    record["hdmi"]["source_dir"] = str(ep_dir)
    windows = _wrench_windows(ep_dir, summary.get("calls") or [])
    for old_action in dest.glob("action_*.json"):
        old_action.unlink()
    for c in summary.get("calls") or []:
        _write_json(dest / f"action_{c['n']:02d}.json", build_action(c, windows.get(c["n"])))
    _write_json(dest / "episode.json", record)
    return dict(id=summary["id"], dest=str(dest), skipped=False, actions=len(record["actions"]))


def export_all(root: Path = DEFAULT_SKILL_ROOT, out_root: Path = DEFAULT_EXPORT_DIR, pattern: str = "fh_*",
               cache: Optional[SummaryCache] = None, force: bool = False, log=print) -> List[dict]:
    root = Path(root).resolve()
    out_root = Path(out_root).resolve()
    if out_root == root or root in out_root.parents:
        # exports must not land inside the skill tree (episode folders live there)
        raise ValueError(f"export dir {out_root} is inside the data root {root}")
    cache = cache or SummaryCache(root)
    done = []
    for b in list_batches(root, pattern):
        for ep in find_episode_dirs(root / b):
            try:
                done.append(export_episode(cache, ep, out_root, force=force))
            except Exception as exc:  # keep going; report the failure in the index
                done.append(dict(id=str(ep), error=f"{type(exc).__name__}: {exc}"))
    out_root.mkdir(parents=True, exist_ok=True)
    _write_json(out_root / "index.json", dict(generated=time.strftime("%Y-%m-%dT%H:%M:%S%z"), root=str(root),
                                              pattern=pattern, exporter=f"hdmimon {__version__}", episodes=done))
    if log:
        n_new = sum(1 for d in done if not d.get("skipped") and not d.get("error"))
        n_err = sum(1 for d in done if d.get("error"))
        log(f"exported {len(done)} episodes to {out_root} ({n_new} written, {len(done) - n_new - n_err} unchanged, "
            f"{n_err} errors)")
    return done


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(prog="hdmimon export", description=__doc__.split("\n")[0])
    ap.add_argument("--root", type=Path, default=DEFAULT_SKILL_ROOT)
    ap.add_argument("--out", type=Path, default=DEFAULT_EXPORT_DIR)
    ap.add_argument("--batch", default="fh_*", help="batch folder glob under --root")
    ap.add_argument("--force", action="store_true")
    a = ap.parse_args(argv)
    done = export_all(a.root, a.out, a.batch, force=a.force)
    return 1 if any(d.get("error") for d in done) and not any(not d.get("error") for d in done) else 0


if __name__ == "__main__":
    raise SystemExit(main())
