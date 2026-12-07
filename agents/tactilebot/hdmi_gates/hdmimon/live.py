"""Live view: find the newest running episode from batch chain.log files and tail its run.log.

chain.log rows (JSON lines) seen in the HDMI batches:
  {"launch": cond, "attempt", "command": [..., "--out", DIR, ...], "launcher_pid"}
  {"progress": cond, "elapsed_s", "last_step": [step, running_s]}
  {"finished": cond, "rc", "runtime_s"}   (and {"finished": cond, "summary", "control"})
  {"checked": DIR, "outcome", "ticks"}
  fh_f2_creep style: {"episode": name, "pid", "command"} then {"episode": name, "returncode"}.
run.log progress lines: "Step  4498(   N/A%), ..., Running  284.88s" (carriage-return separated) and
"[vision_entry] <event> ..." lines. Only the tail of run.log is read.
"""
from __future__ import annotations

import json
import os
import re
import time
from pathlib import Path
from typing import List, Optional

from .data import DT_DEFAULT, RUNNING_STALE_S, mtime, phase_node

STEP_RE = re.compile(r"Step\s+(\d+)\([^)]*\)[^\r\n]*?Running\s+([\d.]+)s")
EVENT_RE = re.compile(r"\[vision_entry\][^\r\n]*")
PHASE_IN_EVENT_RE = re.compile(r'"phase"\s*:\s*"([a-z_]+)"|phase=([a-z_]+)')
TAIL_BYTES = 512 * 1024

EVENT_NODE = (  # (keyword in the latest event, node the episode is now in)
    ("observation accepted", "N1"), ("wrist label", "N0"), ("pre_descent_tare", "N3"), ("descent_load", "N3"),
    ("r6 entry", "N4/N5"), ("free_descent", "N4/N5"), ("descent jam", "N3"), ("retry_lift", "N3"),
    ("seat_check", "N6"), ("unload", "N6"), ("cap phase=fh_withdraw", "N7"), ("withdraw", "N7"),
)


def _out_dir(command) -> Optional[str]:
    if isinstance(command, list) and "--out" in command:
        i = command.index("--out")
        if i + 1 < len(command):
            return str(command[i + 1])
    return None


def parse_chain(path: Path) -> List[dict]:
    """Launch records in order, each with its progress rows and finish row (None while running)."""
    launches: List[dict] = []
    try:
        with open(path, encoding="utf-8", errors="replace") as f:
            lines = f.readlines()
    except OSError:
        return launches
    for line in lines:
        try:
            row = json.loads(line)
        except ValueError:
            continue
        if not isinstance(row, dict):
            continue
        if "launch" in row:
            launches.append(dict(name=row["launch"], attempt=row.get("attempt"), out=_out_dir(row.get("command")),
                                 pid=row.get("launcher_pid"), progress=[], finished=None, checked=None))
        elif "episode" in row and "command" in row and "returncode" not in row and "pid" in row:
            launches.append(dict(name=row["episode"], attempt=None, out=_out_dir(row.get("command")),
                                 pid=row.get("pid"), progress=[], finished=None, checked=None))
        elif "episode" in row and "returncode" in row:
            for la in reversed(launches):
                if la["name"] == row["episode"] and la["finished"] is None:
                    la["finished"] = dict(rc=row.get("returncode"))
                    break
        elif "progress" in row:
            for la in reversed(launches):
                if la["name"] == row["progress"]:
                    step = row.get("last_step") or [None, None]
                    la["progress"].append(dict(elapsed_s=row.get("elapsed_s"),
                                               step=_num(step[0]), running_s=_num(step[1] if len(step) > 1 else None)))
                    break
        elif "finished" in row and "rc" in row:
            for la in reversed(launches):
                if la["name"] == row["finished"] and la["finished"] is None:
                    la["finished"] = dict(rc=row.get("rc"), runtime_s=row.get("runtime_s"))
                    break
        elif "checked" in row:
            for la in reversed(launches):
                if la["out"] and str(row["checked"]) in la["out"]:
                    la["checked"] = dict(outcome=row.get("outcome"), ticks=row.get("ticks"))
                    break
    return launches


def _num(x):
    try:
        return float(x)
    except (TypeError, ValueError):
        return None


def tail_text(path: Path, nbytes: int = TAIL_BYTES) -> str:
    try:
        with open(path, "rb") as f:
            f.seek(0, os.SEEK_END)
            size = f.tell()
            f.seek(max(0, size - nbytes))
            return f.read().decode("utf-8", errors="replace")
    except OSError:
        return ""


def run_log_progress(path: Path) -> dict:
    text = tail_text(path)
    steps = STEP_RE.findall(text)
    events = [e.strip()[:240] for e in EVENT_RE.findall(text)]
    out = dict(step=None, sim_s=None, wall_running_s=None, events=events[-10:], node=None, last_phase=None)
    if steps:
        st, run = steps[-1]
        out.update(step=int(st), sim_s=round(int(st) * DT_DEFAULT, 2), wall_running_s=float(run))
    if events:
        last = events[-1]
        for kw, node in EVENT_NODE:
            if kw in last:
                out["node"] = node
                break
        for e in reversed(events):
            m = PHASE_IN_EVENT_RE.search(e)
            if m:
                out["last_phase"] = m.group(1) or m.group(2)
                break
        if out["node"] is None and out["last_phase"]:
            out["node"] = phase_node(out["last_phase"])
    return out


def resolve_out(root: Path, batch: str, launch: dict) -> Optional[Path]:
    if launch.get("out"):
        return Path(launch["out"])
    return None


def live_state(root: Path, batches: List[str], now: Optional[float] = None) -> dict:
    """Running episodes (newest first) and the most recently finished launch, across batches."""
    now = time.time() if now is None else now
    root = Path(root)
    running, finished = [], []
    for b in batches:
        chain = root / b / "chain.log"
        if not chain.exists():
            continue
        chain_t = mtime(chain) or 0
        launches = parse_chain(chain)
        n_fin = sum(1 for la in launches if la["finished"] is not None)
        for idx, la in enumerate(launches):
            out = resolve_out(root, b, la)
            log = out / "run.log" if out else None
            log_t = mtime(log) if log else None
            rec = dict(batch=b, name=la["name"], attempt=la["attempt"], out=str(out) if out else None,
                       pid=la["pid"], progress=la["progress"][-60:], finished=la["finished"], checked=la["checked"],
                       run_log_mtime=log_t, chain_mtime=chain_t, launches=len(launches), launches_finished=n_fin,
                       index=idx)
            try:
                rec["id"] = Path(out).resolve().relative_to(root.resolve()).as_posix() if out else None
            except ValueError:
                rec["id"] = None
            if la["finished"] is None:
                fresh = max(chain_t, log_t or 0)
                if now - fresh < RUNNING_STALE_S:
                    rec["run"] = run_log_progress(log) if log else {}
                    running.append(rec)
            else:
                rec["finished_t"] = log_t or chain_t
                finished.append(rec)
    running.sort(key=lambda r: -(r["run_log_mtime"] or r["chain_mtime"] or 0))
    finished.sort(key=lambda r: -(r.get("finished_t") or 0))
    return dict(now=now, running=running, recent=finished[:8])
