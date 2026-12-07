"""Episode discovery, HDMI metrics (R13 own rotation, contact time) and a summary cache.

Everything here only reads episode folders. The disk cache lives under the monitor folder
(default ROOT/var/hdmi_gates/monitor/cache), keyed by the source files' mtime and size.

Episode layout (per attempt folder <batch>/<condition>[/control]/attemptN):
  results.json, launch.json, run.log,
  vision_entry_s1/{vision.json, motion.json, rotation.npz, diagnostic.npz (optional)},
  optional tool-runner JSONL (hdmi_gates/fh_agent_runner.py, one row per primitive call).
"""
from __future__ import annotations

import hashlib
import json
import math
import os
import re
import threading
import time
from pathlib import Path
from typing import Any, Dict, Iterable, List, Optional, Tuple

ROOT = Path(__file__).resolve().parents[2]
DEFAULT_SKILL_ROOT = ROOT / "var" / "hdmi_gates" / "skill"
MONITOR_DIR = ROOT / "var" / "hdmi_gates" / "monitor"
DEFAULT_CACHE_DIR = MONITOR_DIR / "cache"
SUMMARY_VERSION = 4

DT_DEFAULT = 1.0 / 120.0
R13_LIMIT_DEG = 0.3           # R13 sim gate (relaxed 2026-11-25 by the user): own rotation < 0.3 deg
CONTACT_TARGET_S = 11.0       # ... achieved by contact time <= ~11 s
CREEP_DEG_S = 0.018           # sim grasp creep (IPC smoothed friction, eps 1e-3)
FORCE_CAPS_N = (3.0, 5.0)     # rim cap / in-hole primitive cap
RUNNING_STALE_S = 600.0       # run.log untouched this long -> not running
MAX_POINTS = 700

NODES = (("N0", "視覺定位"), ("N1", "接近"), ("N2", "手中姿態"), ("N3", "孔口"),
         ("N4/N5", "推入／孔內"), ("N6", "到底／卸載"), ("N7", "退出"))
LANES = (("S", "準備（grasp/tare）"),) + NODES

PHASE_NODE = {
    "fh_grasp_settle": "S", "fh_zero": "S",
    "fh_observation_rise": "N0", "fh_observation_transfer": "N0", "fh_observation_lower": "N0",
    "fh_observe_hold": "N0",
    "fh_align_above": "N1", "fh_approach": "N1", "fh_pre_descent_hold": "N1",
    "fh_vertical_entry": "N3",
    "fh_insert": "N4/N5",
    "fh_unload": "N6",
    "fh_withdraw": "N7", "fh_withdraw_hold": "N7",
}

CALL_NODE = {
    "observe": "N0", "align_above": "N1", "pre_descent_tare": "N1", "free_air_retry": "N1",
    "check_inhand": "N2",
    "r6": "N3", "descent": "N3", "free_descent": "N3", "descend_entry": "N3", "retry_lift": "N3",
    "move_until_contact": "N3", "search": "N3",
    "insert": "N4/N5", "pivot_about_tip": "N4/N5", "wiggle": "N4/N5",
    "seat_check": "N6", "unload": "N6",
    "withdraw": "N7", "retreat": "N7",
}

# Phases a fixed-program call (vision.json) spans; used to place calls on the time axis.
CALL_PHASES = {
    "observe": ("fh_observation_rise", "fh_observation_transfer", "fh_observation_lower", "fh_observe_hold"),
    "pre_descent_tare": ("fh_align_above", "fh_approach", "fh_pre_descent_hold"),
    "align_above": ("fh_align_above", "fh_approach", "fh_pre_descent_hold"),
    "r6": ("fh_vertical_entry",), "descent": ("fh_vertical_entry",), "free_descent": ("fh_vertical_entry",),
    "descend_entry": ("fh_vertical_entry",),
    "seat_check": ("fh_insert",), "insert": ("fh_insert",),
    "unload": ("fh_unload",),
    "withdraw": ("fh_withdraw", "fh_withdraw_hold"),
}

# Calls that the L0 code skill issues as its own built-in retry (still layer L0).
L0_RETRY_CALLS = {"retry_lift", "free_air_retry"}


def phase_node(name: str) -> str:
    if name in PHASE_NODE:
        return PHASE_NODE[name]
    n = (name or "").lower()
    for key, node in (("observ", "N0"), ("align", "N1"), ("approach", "N1"), ("pre_descent", "N1"),
                      ("entry", "N3"), ("descent", "N3"), ("insert", "N4/N5"), ("unload", "N6"),
                      ("withdraw", "N7"), ("grasp", "S"), ("zero", "S")):
        if key in n:
            return node
    return "?"


def call_node(name: str) -> str:
    return CALL_NODE.get(name, "?")


# --------------------------------------------------------------------------- small IO helpers
def read_json(path: Path) -> Any:
    try:
        with open(path, encoding="utf-8") as f:
            return json.load(f)
    except (OSError, ValueError):
        return None


def read_jsonl(path: Path) -> List[dict]:
    rows = []
    try:
        with open(path, encoding="utf-8") as f:
            for line in f:
                line = line.strip()
                if not line:
                    continue
                try:
                    row = json.loads(line)
                except ValueError:
                    continue
                if isinstance(row, dict):
                    rows.append(row)
    except OSError:
        pass
    return rows


def file_sig(path: Path) -> Optional[Tuple[int, int]]:
    try:
        st = os.stat(path)
    except OSError:
        return None
    return (st.st_mtime_ns, st.st_size)


def mtime(path: Path) -> Optional[float]:
    try:
        return os.stat(path).st_mtime
    except OSError:
        return None


def finite(x) -> Optional[float]:
    try:
        v = float(x)
    except (TypeError, ValueError):
        return None
    return v if math.isfinite(v) else None


def rnd(x, nd=4):
    v = finite(x)
    return None if v is None else round(v, nd)


# --------------------------------------------------------------------------- discovery
ATTEMPT_RE = re.compile(r"^attempt\d+$")
EPISODE_MARKERS = ("results.json", "run.log", "launch.json")
SKIP_DIRS = {"_task", "source", "__pycache__"}


def list_batches(root: Path, pattern: str = "fh_*") -> List[str]:
    root = Path(root)
    try:
        names = sorted(p.name for p in root.glob(pattern) if p.is_dir())
    except OSError:
        return []
    return names


def find_episode_dirs(batch_dir: Path, max_depth: int = 4) -> List[Path]:
    out: List[Path] = []
    batch_dir = Path(batch_dir)

    def walk(d: Path, depth: int):
        try:
            entries = sorted(e for e in d.iterdir() if e.is_dir())
        except OSError:
            return
        for e in entries:
            if e.name in SKIP_DIRS or e.name.startswith("source") or e.name.startswith("vision_entry"):
                continue
            if ATTEMPT_RE.match(e.name):
                if is_episode_dir(e):
                    out.append(e)
            elif depth < max_depth:
                walk(e, depth + 1)

    walk(batch_dir, 1)
    return out


def is_episode_dir(p: Path) -> bool:
    p = Path(p)
    return bool(ATTEMPT_RE.match(p.name)) and any((p / m).exists() for m in EPISODE_MARKERS)


def episode_id(root: Path, ep_dir: Path) -> str:
    return Path(ep_dir).resolve().relative_to(Path(root).resolve()).as_posix()


def resolve_episode(root: Path, ep_id: str) -> Optional[Path]:
    """Map an id like 'fh_f2_r7_smoke/o0.5_d0_t0/attempt1' to a folder inside root (no traversal)."""
    if not ep_id or "\x00" in ep_id:
        return None
    root = Path(root).resolve()
    p = (root / ep_id).resolve()
    try:
        p.relative_to(root)
    except ValueError:
        return None
    return p if p.is_dir() else None


def artifact_dir(ep_dir: Path) -> Optional[Path]:
    cands = sorted(p for p in Path(ep_dir).glob("vision_entry_s*") if p.is_dir())
    return cands[0] if cands else None


def runner_logs(ep_dir: Path) -> List[Path]:
    """Tool-runner JSONL files (fh_agent_runner.run_episode log_path) inside the attempt folder."""
    ep_dir = Path(ep_dir)
    found = list(ep_dir.glob("*.jsonl"))
    art = artifact_dir(ep_dir)
    if art is not None:
        found += list(art.glob("*.jsonl"))
    return sorted(set(found))


# --------------------------------------------------------------------------- results normalisation
def normalise_results(raw: Any) -> dict:
    """results.json is a one-element list for vision_entry runs, a dict for fh_f1 (episodes[...])."""
    if isinstance(raw, list):
        r = raw[0] if raw and isinstance(raw[0], dict) else {}
    elif isinstance(raw, dict):
        r = raw
    else:
        return {}
    if "episodes" in r and isinstance(r["episodes"], list) and r["episodes"]:
        e = r["episodes"][0] or {}
        v = e.get("verdict") or {}
        return dict(program=r.get("program") or "fh_f1", outcome=e.get("outcome") or v.get("outcome"),
                    truth_seated=v.get("seated_new"),
                    truth_depth_mm=v.get("final_min_tip_depth_mm", v.get("final_depth_mm")))
    if "error" in r and "outcome" not in r:
        return dict(outcome="error", error=str(r.get("error"))[-400:])
    return r


# --------------------------------------------------------------------------- rotation math (numpy)
def _np():
    import numpy as np  # local: the server starts without numpy, npz panels then show "n/a"
    return np


def quat_rel_angle_deg(qa, qb):
    """Angle (deg) of the SO(3) change qa^-1 * qb for wxyz unit quaternions (broadcasts over rows)."""
    np = _np()
    qa = np.asarray(qa, dtype=float)
    qb = np.asarray(qb, dtype=float)
    qa = qa / np.linalg.norm(qa, axis=-1, keepdims=True)
    qb = qb / np.linalg.norm(qb, axis=-1, keepdims=True)
    w1, x1, y1, z1 = np.moveaxis(qa, -1, 0)
    w2, x2, y2, z2 = np.moveaxis(qb, -1, 0)
    # conj(qa) * qb
    w = w1 * w2 + x1 * x2 + y1 * y2 + z1 * z2
    x = w1 * x2 - x1 * w2 - y1 * z2 + z1 * y2
    y = w1 * y2 + x1 * z2 - y1 * w2 - z1 * x2
    z = w1 * z2 - x1 * y2 + y1 * x2 - z1 * w2
    return np.degrees(2.0 * np.arctan2(np.sqrt(x * x + y * y + z * z), np.abs(w)))


def rotvec_deg_to_quat(rv):
    np = _np()
    rv = np.radians(np.asarray(rv, dtype=float))
    ang = np.linalg.norm(rv, axis=-1, keepdims=True)
    half = ang / 2.0
    with np.errstate(invalid="ignore", divide="ignore"):
        k = np.where(ang > 1e-12, np.sin(half) / np.where(ang > 1e-12, ang, 1.0), 0.5)
    return np.concatenate([np.cos(half), rv * k], axis=-1)


def r13_from_diag(tick, phase, phase_names, plug_in_hand_wxyz, socket_peak_n, motion_start_tick, dt_s) -> dict:
    """R13 (user, 2026-11-25): the episode's own SO(3) change of plug-in-hand from the tick BEFORE first
    socket contact (first tick at/after motion_start with socket_primitive_peak_N > 0) to the last fh_unload
    tick. Contact time = (last unload tick - first contact tick) * dt_s."""
    np = _np()
    tick = np.asarray(tick)
    phase = np.asarray(phase)
    names = [str(n) for n in phase_names]
    peak = np.asarray(socket_peak_n, dtype=float)
    q = np.asarray(plug_in_hand_wxyz, dtype=float)[:, 3:7]
    dt = float(dt_s)
    out = dict(source="diagnostic", first_contact_index=None, first_contact_tick=None, ref_index=None,
               last_unload_index=None, last_unload_tick=None, contact_s=None, r13_deg=None,
               rot_to_end_deg=None, dt_s=dt)
    with np.errstate(invalid="ignore"):
        hits = np.flatnonzero((tick >= int(motion_start_tick)) & (peak > 0))
    if hits.size == 0:
        return out
    fc = int(hits[0])
    ref = max(fc - 1, 0)
    out.update(first_contact_index=fc, first_contact_tick=int(tick[fc]), ref_index=ref)
    out["rot_to_end_deg"] = float(quat_rel_angle_deg(q[ref], q[-1]))
    if "fh_unload" in names:
        un = np.flatnonzero(phase == names.index("fh_unload"))
        if un.size and int(un[-1]) >= fc:
            lu = int(un[-1])
            out.update(last_unload_index=lu, last_unload_tick=int(tick[lu]),
                       contact_s=float((int(tick[lu]) - int(tick[fc])) * dt),
                       r13_deg=float(quat_rel_angle_deg(q[ref], q[lu])))
    return out


def r13_from_rotation(inhand_deg, contact, unload_end_k: Optional[int], dt_s: float) -> dict:
    """Proxy for episodes without diagnostic.npz: rotation.npz has plug-in-hand rotvecs per motion tick k
    (k=0 is the motion-start baseline) and a contact flag that turns on at the start of fh_vertical_entry,
    not at socket contact; the proxy therefore starts earlier and over-states R13 and contact time."""
    np = _np()
    inhand = np.asarray(inhand_deg, dtype=float)
    c = np.asarray(contact, dtype=bool)
    out = dict(source="rotation_proxy", first_contact_index=None, ref_index=None, last_unload_index=None,
               contact_s=None, r13_deg=None, rot_to_end_deg=None, dt_s=float(dt_s))
    hits = np.flatnonzero(c[1:]) + 1
    if hits.size == 0:
        return out
    fc = int(hits[0])
    ref = fc - 1
    q = rotvec_deg_to_quat(inhand)
    out.update(first_contact_index=fc, ref_index=ref, rot_to_end_deg=float(quat_rel_angle_deg(q[ref], q[-1])))
    if unload_end_k is not None and fc <= unload_end_k < len(q):
        out.update(last_unload_index=int(unload_end_k), contact_s=float((unload_end_k - fc) * dt_s),
                   r13_deg=float(quat_rel_angle_deg(q[ref], q[unload_end_k])))
    return out


# --------------------------------------------------------------------------- series helpers
def envelope(t, y, max_points: int = MAX_POINTS) -> List[List[float]]:
    """Downsample keeping each bucket's min and max (peaks survive)."""
    np = _np()
    t = np.asarray(t, dtype=float)
    y = np.asarray(y, dtype=float)
    ok = np.isfinite(t) & np.isfinite(y)
    t, y = t[ok], y[ok]
    n = len(t)
    if n == 0:
        return []
    if n <= max_points:
        idx = np.arange(n)
    else:
        buckets = max_points // 2
        edges = np.linspace(0, n, buckets + 1).astype(int)
        sel = []
        for a, b in zip(edges[:-1], edges[1:]):
            if b <= a:
                continue
            seg = y[a:b]
            i, j = a + int(np.argmin(seg)), a + int(np.argmax(seg))
            sel.extend(sorted({i, j}))
        idx = np.asarray(sel)
    return [[round(float(t[i]), 3), round(float(y[i]), 4)] for i in idx]


def segments_from_phase(phase, names, t) -> List[list]:
    segs: List[list] = []
    if len(phase) == 0:
        return segs
    start = 0
    for i in range(1, len(phase) + 1):
        if i == len(phase) or phase[i] != phase[start]:
            segs.append([str(names[int(phase[start])]), round(float(t[start]), 3), round(float(t[i - 1]), 3)])
            start = i
    return segs


def segments_from_motion(motion: dict, dt: float) -> Tuple[List[list], Dict[str, int], int]:
    """(segments [phase, t0, t1] in s since motion start, phase end offsets in ticks, total ticks)."""
    cmds = (motion or {}).get("commands") or []
    if not cmds:
        return [], {}, 0
    origin = cmds[0].get("step", 0)
    end = origin
    segs: List[list] = []
    ends: Dict[str, int] = {}
    for c in cmds:
        steps = c.get("steps") if isinstance(c.get("steps"), int) else 0
        s0 = end - origin
        end += steps
        s1 = end - origin
        ph = str(c.get("phase"))
        ends[ph] = s1
        if segs and segs[-1][0] == ph and abs(segs[-1][2] - s0 * dt) < 1e-9:
            segs[-1][2] = s1 * dt
        else:
            segs.append([ph, s0 * dt, s1 * dt])
    segs = [[p, round(a, 3), round(b, 3)] for p, a, b in segs]
    return segs, ends, end - origin


def place_calls(calls: List[dict], segs: List[list]) -> None:
    """Give fixed-program calls approximate [t0, t1] by walking the phase segments in order."""
    cursor = 0
    t_prev = segs[0][1] if segs else 0.0
    for call in calls:
        want = CALL_PHASES.get(call.get("name"))
        call["t0"] = call["t1"] = None
        if not want or not segs:
            call["t0"] = call["t1"] = t_prev
            continue
        i = cursor
        while i < len(segs) and segs[i][0] not in want:
            i += 1
        if i >= len(segs):
            call["t0"] = call["t1"] = t_prev
            continue
        j = i
        while j + 1 < len(segs) and segs[j + 1][0] in want:
            j += 1
        call["t0"], call["t1"] = segs[i][1], segs[j][2]
        t_prev = segs[j][2]
        cursor = j + 1


# --------------------------------------------------------------------------- calls (source tags)
def calls_from_vision(vision: Any) -> List[dict]:
    out = []
    for i, c in enumerate((vision or {}).get("calls") or []):
        name = str(c.get("name"))
        out.append(dict(n=i, name=name, params=c.get("params") or {}, termination=c.get("termination"),
                        duration_s=finite(c.get("duration_s")), flags=c.get("flags") or [],
                        quantities=c.get("quantities") or {}, events=c.get("events") or [],
                        source="skill", layer="L0", node=call_node(name),
                        retry=name in L0_RETRY_CALLS, text=None))
    return out


def calls_from_runner(rows: Iterable[dict], offset: int = 0) -> List[dict]:
    """fh_agent_runner JSONL rows: {call_index, sim_time_s, call:{name, arguments}, report:{...}, text}.
    A row may carry "source": "skill" | "recovery" | "agent" (default agent -> L2)."""
    out = []
    for k, row in enumerate(rows):
        call = row.get("call") or {}
        rep = row.get("report") or {}
        name = str(call.get("name") or rep.get("name") or "?")
        src = str(row.get("source") or "agent")
        layer = {"skill": "L0", "code": "L0", "recovery": "L1", "agent": "L2"}.get(src, "L2")
        sim_t = finite(row.get("sim_time_s"))
        dur = finite(rep.get("duration_s"))
        out.append(dict(n=offset + k, name=name, params=call.get("arguments") or {},
                        termination=rep.get("termination"), duration_s=dur, flags=rep.get("flags") or [],
                        quantities=rep.get("quantities") or {}, events=rep.get("events") or [],
                        source=src, layer=layer, node=call_node(name), retry=False, text=row.get("text"),
                        call_index=row.get("call_index"),
                        t0=(sim_t - dur) if (sim_t is not None and dur is not None) else None, t1=sim_t))
    return out


def escalation(calls: List[dict]) -> dict:
    counts = {"L0": 0, "L1": 0, "L2": 0}
    for c in calls:
        counts[c.get("layer", "L0")] = counts.get(c.get("layer", "L0"), 0) + 1
    current = "L2" if counts["L2"] else ("L1" if counts["L1"] else ("L0" if counts["L0"] else None))
    return dict(counts=counts, current=current,
                retries=sum(1 for c in calls if c.get("retry")))


# --------------------------------------------------------------------------- summary
def _sources(ep_dir: Path) -> Dict[str, Path]:
    art = artifact_dir(ep_dir)
    src = {"results": ep_dir / "results.json", "launch": ep_dir / "launch.json",
           "selected": ep_dir.parent / "selected_attempt.json"}
    if art is not None:
        for key, name in (("vision", "vision.json"), ("motion", "motion.json"), ("rotation", "rotation.npz"),
                          ("diagnostic", "diagnostic.npz")):
            src[key] = art / name
    for i, p in enumerate(runner_logs(ep_dir)):
        src[f"runner{i}"] = p
    return src


def signature(ep_dir: Path) -> list:
    return [SUMMARY_VERSION] + [[k, file_sig(p)] for k, p in sorted(_sources(ep_dir).items())]


def episode_status(ep_dir: Path, results: dict, now: Optional[float] = None) -> str:
    now = time.time() if now is None else now
    if results:
        return "error" if results.get("outcome") == "error" else "finished"
    log_t = mtime(ep_dir / "run.log")
    launch = read_json(ep_dir / "launch.json") or {}
    if log_t is not None and now - log_t < RUNNING_STALE_S:
        return "running"
    if launch.get("returncode") not in (None, 0):
        return "failed"
    return "incomplete"


def build_summary(root: Path, ep_dir: Path, with_series: bool = True) -> dict:
    """Compute the episode summary (metrics + panel series). Pure read of the episode folder."""
    ep_dir = Path(ep_dir)
    root = Path(root)
    rel = episode_id(root, ep_dir)
    parts = rel.split("/")
    batch = parts[0]
    condition = "/".join(parts[1:-1]) or parts[-1]
    src = _sources(ep_dir)
    results = normalise_results(read_json(src["results"]))
    launch = read_json(src["launch"]) or {}
    selected = read_json(src["selected"]) or {}
    vision = read_json(src["vision"]) if "vision" in src else None
    program = results.get("program") or ""
    kind = "control" if ("control" in parts[1:-1] or program.endswith("_replay")) else "insert"
    s: Dict[str, Any] = dict(
        id=rel, batch=batch, condition=condition, attempt=parts[-1], kind=kind, program=program or None,
        outcome=results.get("outcome"), truth_seated=results.get("truth_seated"),
        truth_depth_mm=rnd(results.get("truth_depth_mm")), rim_peak_n=rnd(results.get("peak_entry_n")),
        in_hole_peak_n=rnd(results.get("peak_in_hole_n")), withdraw_peak_n=rnd(results.get("peak_withdraw_n")),
        loaded_peak_inhand_deg=rnd(results.get("loaded_peak_inhand_deg")), error=results.get("error"),
        setup=results.get("setup"), oracle=launch.get("oracle") or selected.get("oracle"),
        start_epoch=finite(launch.get("start_epoch") or selected.get("start_epoch")),
        start_utc=launch.get("start_utc") or selected.get("start_utc"),
        runtime_s=rnd(launch.get("runtime_s") or selected.get("runtime_s"), 1),
        returncode=launch.get("returncode"),
        has_diag="diagnostic" in src and src["diagnostic"].exists(),
        has_rotation="rotation" in src and src["rotation"].exists(),
        has_vision=vision is not None, contact_s=None, r13_deg=None, r13_source=None, rot_to_end_deg=None,
        unload_result=None, withdraw_result=None, seat_check=None, sim_s=None, dt_s=DT_DEFAULT,
        segments=[], series={}, notes=[])
    if "replay" in program and results.get("min_clearance_mm") is not None:
        s["notes"].append(f"空中對照 replay：min clearance {results.get('min_clearance_mm'):.2f} mm")

    calls = calls_from_vision(vision) if vision else []
    for c in calls:
        if c["name"] == "unload":
            s["unload_result"] = c["termination"]
        elif c["name"] == "withdraw":
            s["withdraw_result"] = c["termination"]
        elif c["name"] == "seat_check":
            s["seat_check"] = c["termination"]
    rlogs = [p for k, p in src.items() if k.startswith("runner")]
    agent_calls: List[dict] = []
    for p in rlogs:
        agent_calls += calls_from_runner(read_jsonl(p), offset=len(calls) + len(agent_calls))
    s["runner_logs"] = [p.name for p in rlogs]

    motion = read_json(src["motion"]) if "motion" in src and src["motion"].exists() else None
    dt = finite((motion or {}).get("dt_s")) or DT_DEFAULT
    segs, phase_ends, ticks = segments_from_motion(motion, dt) if motion else ([], {}, 0)
    if ticks:
        s["sim_s"] = round(ticks * dt, 2)
    s["dt_s"] = dt

    try:
        if s["has_diag"]:
            _from_diag(s, src["diagnostic"], with_series)
        elif s["has_rotation"]:
            _from_rotation(s, src["rotation"], phase_ends.get("fh_unload"), dt, segs, with_series)
            if kind == "insert":
                s["notes"].append("無 diagnostic.npz：R13 與接觸時間用 rotation.npz 代理"
                                  "（自 vertical_entry 起點，偏大）；無力曲線。")
    except Exception as exc:  # corrupt / partially written npz while a run is writing it
        s["notes"].append(f"npz 讀取失敗：{type(exc).__name__}: {exc}")
    if not s["segments"]:
        s["segments"] = segs
    place_calls(calls, s["segments"])
    s["calls"] = calls + agent_calls
    s["escalation"] = escalation(s["calls"])
    s["nodes_visited"] = sorted({phase_node(seg[0]) for seg in s["segments"]})
    if s["r13_deg"] is not None:
        s["r13_ok"] = s["r13_deg"] < R13_LIMIT_DEG
    if s["contact_s"] is not None:
        s["contact_ok"] = s["contact_s"] <= CONTACT_TARGET_S
    if not with_series:
        s["series"] = {}
    return s


def _from_diag(s: dict, path: Path, with_series: bool) -> None:
    np = _np()
    with np.load(path, allow_pickle=False) as z:
        tick = z["tick"]
        phase = z["phase"]
        names = [str(n) for n in z["phase_names"]]
        q = z["plug_in_hand_m_wxyz"]
        peak = z["socket_primitive_peak_N"]
        ms = int(z["motion_start_tick"])
        dt = float(z["dt_s"])
        wrench = z["tared_wrench"] if "tared_wrench" in z.files else None
    m = r13_from_diag(tick, phase, names, q, peak, ms, dt)
    s.update(dt_s=dt, contact_s=rnd(m["contact_s"], 3), r13_deg=rnd(m["r13_deg"], 4), r13_source="diagnostic",
             rot_to_end_deg=rnd(m["rot_to_end_deg"], 4), first_contact_tick=m["first_contact_tick"],
             last_unload_tick=m["last_unload_tick"], motion_start_tick=ms)
    t_motion = (tick - ms) * dt
    s["segments"] = segments_from_phase(phase, names, t_motion)
    s["sim_s"] = round(float(t_motion[-1]), 2)
    fc = m["first_contact_index"]
    s["t_first_contact"] = round(float(t_motion[fc]), 3) if fc is not None else None
    if not with_series:
        return
    series: Dict[str, Any] = {}
    if fc is not None:
        ref = m["ref_index"]
        t_rel = (tick - tick[fc]) * dt
        ang = quat_rel_angle_deg(q[ref, 3:7][None, :], q[ref:, 3:7])
        series["rotation"] = envelope(t_rel[ref:], ang)
        series["t_unload_end"] = (round(float(t_rel[m["last_unload_index"]]), 3)
                                  if m["last_unload_index"] is not None else None)
    else:  # no socket contact (free-air replay): show rotation since motion start
        k0 = int(np.searchsorted(tick, ms))
        if k0 < len(tick):
            ang = quat_rel_angle_deg(q[k0, 3:7][None, :], q[k0:, 3:7])
            series.update(rotation=envelope(t_motion[k0:], ang), t_unload_end=None, air=True)
            s["rot_to_end_deg"] = rnd(ang[-1], 4)
    t0 = s["t_first_contact"] or 0.0
    series["t_zero_motion"] = t0     # x axis of the force panel is time since first contact
    if wrench is not None:
        # start at vertical_entry (after the pre-descent tare): earlier samples carry the untared offset
        seg_start = next((a for p, a, b in s["segments"] if p == "fh_vertical_entry"), None)
        lo = (seg_start - 0.25) if seg_start is not None else (t0 - 3.0)
        sel = t_motion >= lo
        tr = t_motion[sel] - t0
        w = wrench[sel]
        series["axial"] = envelope(tr, w[:, 2])
        series["lateral"] = envelope(tr, np.hypot(w[:, 0], w[:, 1]))
        series["moment"] = envelope(tr, np.linalg.norm(w[:, 3:6], axis=1))
        series["force_segments"] = [[p, round(a - t0, 3), round(b - t0, 3)] for p, a, b in s["segments"]
                                    if b >= lo]
        with np.errstate(invalid="ignore"):
            s["peak_axial_n"] = rnd(np.nanmax(np.abs(w[:, 2])) if len(w) else None, 3)
            s["peak_lateral_n"] = rnd(np.nanmax(np.hypot(w[:, 0], w[:, 1])) if len(w) else None, 3)
            s["peak_moment_nmm"] = rnd(np.nanmax(np.linalg.norm(w[:, 3:6], axis=1)) if len(w) else None, 2)
    s["series"] = series


def _from_rotation(s: dict, path: Path, unload_end_k, dt, segs, with_series: bool) -> None:
    np = _np()
    with np.load(path, allow_pickle=False) as z:
        inhand = z["inhand_deg"]
        contact = z["contact"] if "contact" in z.files else None
    if contact is None:  # free-air replay (control): no contact flag, show the air creep from k=0
        q = rotvec_deg_to_quat(inhand)
        ang = quat_rel_angle_deg(q[0][None, :], q)
        s["rot_to_end_deg"] = rnd(ang[-1], 4)
        if with_series:
            s["series"] = dict(rotation=envelope(np.arange(len(q)) * dt, ang), t_unload_end=None,
                               t_zero_motion=0.0, air=True)
        return
    m = r13_from_rotation(inhand, contact, unload_end_k, dt)
    s.update(contact_s=rnd(m["contact_s"], 3), r13_deg=rnd(m["r13_deg"], 4), r13_source="rotation_proxy",
             rot_to_end_deg=rnd(m["rot_to_end_deg"], 4))
    fc = m["first_contact_index"]
    s["t_first_contact"] = round(fc * dt, 3) if fc is not None else None
    if not with_series or fc is None:
        return
    q = rotvec_deg_to_quat(inhand)
    ref = m["ref_index"]
    k = np.arange(len(q))
    ang = quat_rel_angle_deg(q[ref][None, :], q[ref:])
    s["series"] = dict(rotation=envelope((k[ref:] - fc) * dt, ang),
                       t_unload_end=(round((m["last_unload_index"] - fc) * dt, 3)
                                     if m["last_unload_index"] is not None else None),
                       t_zero_motion=s["t_first_contact"])


# --------------------------------------------------------------------------- cache
class SummaryCache:
    """Memory + disk cache of build_summary, keyed by the source files' (mtime_ns, size)."""

    def __init__(self, root: Path, cache_dir: Optional[Path] = DEFAULT_CACHE_DIR, memory_items: int = 512):
        self.root = Path(root).resolve()
        self.cache_dir = Path(cache_dir) if cache_dir else None
        self.mem: Dict[str, Tuple[list, dict]] = {}
        self.lock = threading.Lock()
        self.memory_items = memory_items
        self.hits = self.misses = 0

    def _disk_path(self, ep_id: str) -> Optional[Path]:
        if not self.cache_dir:
            return None
        h = hashlib.sha1(f"{self.root}|{ep_id}".encode()).hexdigest()[:20]
        return self.cache_dir / f"{h}.json"

    def get(self, ep_dir: Path) -> dict:
        ep_dir = Path(ep_dir).resolve()
        ep_id = episode_id(self.root, ep_dir)
        sig = signature(ep_dir)
        with self.lock:
            hit = self.mem.get(ep_id)
        if hit and hit[0] == sig:
            self.hits += 1
            return self._live(ep_dir, hit[1])
        disk = self._disk_path(ep_id)
        if disk is not None:
            cached = read_json(disk)
            if isinstance(cached, dict) and cached.get("sig") == json.loads(json.dumps(sig)):
                self.hits += 1
                with self.lock:
                    self.mem[ep_id] = (sig, cached["summary"])
                return self._live(ep_dir, cached["summary"])
        self.misses += 1
        summary = build_summary(self.root, ep_dir)
        with self.lock:
            if len(self.mem) >= self.memory_items:
                self.mem.pop(next(iter(self.mem)))
            self.mem[ep_id] = (sig, summary)
        if disk is not None:
            try:
                disk.parent.mkdir(parents=True, exist_ok=True)
                tmp = disk.with_suffix(".tmp")
                tmp.write_text(json.dumps(dict(sig=sig, summary=summary), allow_nan=False, default=str))
                os.replace(tmp, disk)
            except (OSError, ValueError):
                pass
        return self._live(ep_dir, summary)

    def _live(self, ep_dir: Path, summary: dict) -> dict:
        out = dict(summary)
        res = normalise_results(read_json(ep_dir / "results.json"))
        out["status"] = episode_status(ep_dir, res)
        out["run_log_mtime"] = mtime(ep_dir / "run.log")
        return out

    def records(self, batches: Iterable[str]) -> List[dict]:
        rows = []
        for b in batches:
            for ep in find_episode_dirs(self.root / b):
                s = self.get(ep)
                rows.append({k: v for k, v in s.items() if k not in ("series", "segments", "calls")}
                            | {"n_calls": len(s.get("calls") or []), "layer": (s.get("escalation") or {}).get("current")})
        return rows


# --------------------------------------------------------------------------- batch statistics
def median(vals) -> Optional[float]:
    v = sorted(x for x in vals if isinstance(x, (int, float)) and math.isfinite(x))
    if not v:
        return None
    n = len(v)
    return v[n // 2] if n % 2 else 0.5 * (v[n // 2 - 1] + v[n // 2])


def batch_stats(rows: List[dict]) -> dict:
    ins = [r for r in rows if r.get("kind") == "insert"]
    fin = [r for r in ins if r.get("status") == "finished"]
    outcomes: Dict[str, int] = {}
    for r in ins:
        outcomes[str(r.get("outcome"))] = outcomes.get(str(r.get("outcome")), 0) + 1
    r13 = [r["r13_deg"] for r in fin if r.get("r13_deg") is not None]
    ct = [r["contact_s"] for r in fin if r.get("contact_s") is not None]
    rim = [r["rim_peak_n"] for r in fin if r.get("rim_peak_n") is not None]
    hole = [r["in_hole_peak_n"] for r in fin if r.get("in_hole_peak_n") is not None]
    srcs = sorted({r.get("r13_source") for r in fin if r.get("r13_source")})
    return dict(
        episodes=len(ins), finished=len(fin), running=sum(1 for r in ins if r.get("status") == "running"),
        controls=sum(1 for r in rows if r.get("kind") == "control"),
        seated=sum(1 for r in fin if r.get("truth_seated") is True), outcomes=outcomes,
        rim_median=median(rim), rim_max=max(rim) if rim else None,
        rim_over_3=sum(1 for x in rim if x > FORCE_CAPS_N[0]),
        hole_median=median(hole), hole_max=max(hole) if hole else None,
        hole_over_5=sum(1 for x in hole if x > FORCE_CAPS_N[1]),
        contact_median=median(ct), contact_n=len(ct), contact_ok=sum(1 for x in ct if x <= CONTACT_TARGET_S),
        r13_median=median(r13), r13_max=max(r13) if r13 else None, r13_n=len(r13),
        r13_ok=sum(1 for x in r13 if x < R13_LIMIT_DEG), r13_sources=srcs,
        unload_ok=sum(1 for r in fin if r.get("unload_result") == "unloaded"),
        withdraw_clear=sum(1 for r in fin if r.get("withdraw_result") == "clear"))
