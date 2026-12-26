"""Numbers of the Isaac Lab 3.1 report (isaaclab31.html), from the recorded episodes: writes isaaclab31_data.js next to it.

Parts: explorer (three re-picks beside the tray, planned for every turn x shift), picks (fingertip gap against what the bag did
in the hand), sweep (24 forced grasps), replan (88 picks planned again), clips (step series of the video pairs), rim (8114 at the
tray gate), smoke (12 scenes per planner version), admission (150 episodes on 3.1), admission30 (slides in the 3.0 admission), faults (12 scenes).
Run from agents/openarm-agentbot with the packing venv: PYTHONPATH=. python docs/milestones/packing/report/isaaclab31_data.py [part ...]
"""
import contextlib, io, json, os, sys
from multiprocessing import Pool
from pathlib import Path

os.environ.setdefault("OMP_NUM_THREADS", "1")
import numpy as np
from scipy.spatial import ConvexHull  # noqa: F401
from scipy.spatial.transform import Rotation as R

HERE = Path(__file__).resolve().parent
AG = HERE.parents[3]
RUN = AG / "var/runs/packing/lab31_official"
sys.path[:0] = [str(RUN / "offline")]
from openarm_agent.runtime import quat, skill_overrides  # noqa: E402

OUT = HERE / "isaaclab31_data.js"
SATA = "pick.pouch.sata_cable.v2"
TABLE = 0.5964
YAWS, SHIFTS = (-30, -20, -10, 0, 10, 20, 30), tuple(range(-28, 29, 4))
SCENES = [("8113", "port/1/episodes/1_8113.json", 2, [["原本的規劃", 0, 0], ["新的規劃", -10, -28]]),
          ("8112", "port/1/episodes/1_8112.json", 2, [["原本的規劃", 0, 0], ["新的規劃", 0, -16]]),
          ("8116", "rim_a/1/episodes/1_8116.json", 2, [["原本的規劃", 0, 0], ["第一版修正", -20, -20], ["新的規劃", -10, -28]])]


def load(p):
    p = RUN / p
    return json.loads(p.read_text()), np.load(str(p)[:-5] + ".npz", allow_pickle=True)


def picks_of(d):
    return [q for q in d["graph_run"]["plans"] if q["flow"][0] != "home"]


def rect(pose, w, l, c):
    """Corners [0.1 mm] of a w x l rectangle at a simulator pose, relative to the point c."""
    p = np.asarray(pose, float); k = np.array([[-w, -l, 0], [w, -l, 0], [w, l, 0], [-w, l, 0]]) / 2
    return (((quat.to_rotation(p[3:7]).apply(k) + p[:3])[:, :2] - c) * 1e4).round().astype(int).tolist()


def outlines(fk, arm, hand, c):
    import pinocchio as pin
    from openarm_agent.verify import pad_clearance as pc
    pin.framesForwardKinematics(fk.model, fk.data, fk._q(arm, hand)); out = []
    a = np.arange(8) * np.pi / 4; dirs = np.c_[np.cos(a), np.sin(a)]
    for f in ("index", "middle", "thumb"):
        m = fk.data.oMf[fk.model.getFrameId(f"R_{f}_distal")]; pts = m.translation + pc.BASE_POS + pc.tip_meshes()[f][0] @ m.rotation.T
        xy = (pts[:, :2] - c) * 1e4; v = xy[np.argmax(xy @ dirs.T, axis=0)].round().astype(int)
        out.append([int(round((pts[:, 2].min() - TABLE) * 1000)), *v.ravel().tolist()])
    return out


def explore(args):
    from openarm_agent.runtime.motion_variants import MotionChoice
    from openarm_agent.verify import pad_clearance as pc, packing_reach as pr
    from openarm_agent.verify.ik_replay import ArmIK
    path, k, yaw = args
    d, z = load(path); q = picks_of(d)[k - 1]; s = q["start_step"] - 1; ik, fk = ArmIK(), pc.hand_fk(); q0 = np.asarray(z["joint_pos"][s][:14], float)
    eef = {f"{h}_eef_{x}": np.asarray(z[f"{h}_eef_{x}"][s], float) for h in ("left", "right") for x in ("pos", "quat")}
    obs = pr.make_obs(q["perceived"]["pouch"], q["perceived"]["plate"], eef); true = z["plate_pose"][s + 1]; c = true[:2]; top = float(true[2]) - pc.TRAY_WALL / 2 + pc.TRAY_HEIGHT
    rows = []
    with skill_overrides.applied(skill_overrides.from_registry(AG / "registry/registry.json", [SATA])), contextlib.redirect_stdout(io.StringIO()):
        for a in SHIFTS:
            ch = MotionChoice(**{**q["motion"], "yaw_offset_deg": float(yaw), "approach_path": "collector", "along_m": a / 1000})
            pv = pr.preview(ik, q0, obs, q["flow"], d["dr"]["pose_offsets"], ch, pouch="sata_cable", plate_key="plate_pose")
            act, w, lab = pr.flow_actions(obs, q["flow"], d["dr"]["pose_offsets"], ch); act = np.asarray(act); jq = ik.replay(act, q0); hand = act[:, pc.RIGHT_HAND_ACTION]
            i0, i1 = pc.grasp_window(act, w, lab, q["flow"][0]); _, b = pc.descent_window(act, w, lab, q["flow"][0])
            low = next(i for i in range(i0, i1) if min(o[0] for o in outlines(fk, jq[i], hand[i], c)) < 45)
            full = b + int(np.flatnonzero(np.abs(hand[b:i1] - hand[i1 - 1]).max(1) < 1e-3)[0])
            fr = [low, (low + b) // 2, b - 1, b + (full - b) // 3, b + 2 * (full - b) // 3, full]
            g = [min(pc.wall_gap(fk.tip_points(jq[i], hand[i], top), true) * 1000, 99) for i in fr]
            ok = pr.is_tracked(pv) and pv["j1_margin_rad"] >= pr.FEASIBLE["j1_margin_rad"]
            rows.append({"y": yaw, "a": a, "seen": round(min(pv["tray_gap_mm"], 99), 1), "true": round(min(pc.tray_gap_mm(jq, act, w, lab, q["flow"][0], true, fk), 99), 1),
                         "pad": round(min(pv["pad_clear_mm"], 99), 1), "ok": bool(ok), "g": [round(x, 1) for x in g], "f": [outlines(fk, jq[i], hand[i], c) for i in fr]})
    return rows


def explorer(pool):
    jobs = [(p, k, y) for _, p, k, _ in SCENES for y in YAWS]; res = pool.map(explore, jobs, chunksize=1); out = []
    for i, (seed, p, k, marks) in enumerate(SCENES):
        d, z = load(p); q = picks_of(d)[k - 1]; s = q["start_step"]; c = z["plate_pose"][s][:2]
        out.append({"seed": seed, "marks": marks, "tray": rect(z["plate_pose"][s], .125, .125, c), "trayIn": rect(z["plate_pose"][s], .121, .121, c), "traySeen": rect(q["perceived"]["plate"], .125, .125, c),
                    "bag": rect(z["pouch_pose"][s], .041, .119, c), "bagSeen": rect(q["perceived"]["pouch"], .041, .119, c),
                    "cells": [r for rows in res[i * len(YAWS):(i + 1) * len(YAWS)] for r in rows]})
    return out


def in_hand(z, t0, t1):
    """Bag motion in the hand between two steps (mm, deg)."""
    E = [R.from_quat(z["right_eef_quat"][t]) for t in (t0, t1)]; B = [R.from_quat(z["pouch_pose"][t][3:7]) for t in (t0, t1)]
    p = [E[i].inv().apply(z["pouch_pose"][t][:3] - z["right_eef_pos"][t]) for i, t in enumerate((t0, t1))]
    return float(np.linalg.norm(p[1] - p[0]) * 1000), float(np.degrees(((E[0].inv() * B[0]).inv() * (E[1].inv() * B[1])).magnitude()))


def released(z, t0):
    hand = z["action"][:, 20:26]; T = len(z["pouch_pose"])
    return next((t for t in range(t0, T) if np.abs(hand[t] - hand[t0]).max() > 0.03), T - 1) - 1


def pinch_gap(z, q, h, close):
    """Planned fingertip gap [mm] to the true tray wall from the start of the pinch until the hand is told to rise."""
    import tips
    from openarm_agent.verify.ik_replay import ArmIK
    a = q["start_step"]; act = z["action"][a:h["step"]]; c = z["plate_pose"][a, :2] * 1000; qs = ArmIK().replay(list(act), z["joint_pos"][max(a - 1, 0)][:14]); fk = tips.pc.hand_fk()
    up = next((i for i in range(close, len(act)) if act[i, 9] > act[close, 9] + 1e-3), len(act))
    return min([g for i in range(close, up) for g in tips.tip_gap(fk, qs[i], act[i, 20:26], c).values()] + [99.0])


VERSIONS = [("原本的規劃", ["port", "../port_asus/multi", "../lab31/multi", "../lab31/multi_dark", "../lab31/repeat/lab30_1", "../lab31/repeat/lab30_2", "../lab31/repeat/lab31_1", "../lab31/repeat/lab31_2"]),
            ("只檢查下降", ["tray_a", "tray_b"]), ("下降＋閉合", ["tray2_a", "tray2_b", "tray2_c", "rim_a"]), ("新的規劃", ["fin_a", "fin_b"])]


def episode_picks(args):
    import tips
    v, run, p = args; rows = []
    d, z = load(p); ev = d["graph_run"]["events"]; holds = [e for e in ev if e["node"] == "hold_check"]
    for t, q, h in zip(tips.episode(str(RUN / p)), picks_of(d), holds):
        car = next((e for e in ev if e["node"] == "carry" and e["step"] > h["step"]), None)
        if (q.get("faults") or {}).get("pick_delta") or q.get("pick_delta") or (car and car.get("injected_drop_step")): continue
        m = lambda x: min([g for g in x.values() if g is not None] or [99.0])
        lifted = t["rise_mm"] >= 15; mv, rot = in_hand(z, h["step"], released(z, h["step"])) if lifted else (None, None)
        lost = not lifted or (car or {}).get("outcome") == "dropped"
        mo = q["motion"]
        rows.append({"v": v, "run": run, "lab": "3.0" if "lab30" in run or "port_asus" in run else "3.1", "seed": d["seed"], "k": t["pick"], "yaw": mo.get("yaw_offset_deg", 0), "along": round((mo.get("along_m") or 0) * 1000),
                     "down": round(min(m(t["plan"]), 99), 1), "all": round(min(m(t["plan"]), pinch_gap(z, q, h, t["close"]), 99), 1), "push": t["push_mm"], "move": None if mv is None else round(mv, 1), "rot": None if rot is None else round(rot, 1), "lost": bool(lost)})
    return rows


def picks(pool):
    jobs = [(i, r, str(p.relative_to(RUN)) if p.is_relative_to(RUN) else os.path.relpath(p, RUN)) for i, (_, rs) in enumerate(VERSIONS) for r in rs for p in sorted((RUN / r / "1/episodes").glob("1_*.json"))]
    return {"versions": [v for v, _ in VERSIONS], "rows": [x for rows in pool.map(episode_picks, jobs, chunksize=2) for x in rows]}


def sweep(_):
    out = []
    for r in range(3):
        for p in sorted((RUN / f"sweep_{r}/episodes").glob("1_*.json")):
            d, z = load(p.relative_to(RUN)); q = picks_of(d)[0]; pd = (q.get("faults") or {}).get("pick_delta") or q["pick_delta"]; h = next(e for e in d["graph_run"]["events"] if e["node"] == "hold_check"); mv, rot = in_hand(z, h["step"], released(z, h["step"]))
            out.append({"seed": d["seed"], "yaw": round(pd["dyaw"]), "along": round(pd["dy"] * 1000), "move": round(mv, 1), "rot": round(rot, 1)})
    return out


def replan(_):
    f = lambda n: [{"run": "/".join(r["ep"].split("/")[-5:-3]), "seed": r["seed"], "task": r["task"], "k": r["pick"], "old": r["old"][0], "new": [r["new"][0], r["new"][2]], "a": min(r["true_gap_old"], 99), "b": min(r["true_gap_new"], 99)} for r in json.loads((RUN / "offline" / n).read_text())]
    return {"scenes": f("redo_slip4.json"), "admission": f("redo_adm4.json")}


CLIPS = [("8113", [("before", "port", 2), ("after", "fin_a", 2)]), ("8116", [("before", "rim_a", 2), ("after", "fin_b", 2)])]


def series(args):
    import tips
    seed, side, run, k = args; d, z = load(f"{run}/1/episodes/1_{seed}.json"); q = picks_of(d)[k - 1]; s = q["start_step"]; fk = tips.pc.hand_fk(); hand = z["action"][:, 20:26]
    low = s + 60 + int(np.argmin(z["action"][s + 60:s + 400, 9])); close = low + int(np.flatnonzero(np.abs(hand[low:] - hand[low]).max(1) > 1e-3)[0]); a, n = close - 60, 420
    hold = next(e["step"] for e in d["graph_run"]["events"] if e["node"] == "hold_check" and e["step"] > s); rel = released(z, hold); c = z["plate_pose"][s, :2] * 1000; gap, height, rot = [], [], []
    for t in range(a, min(a + n, len(z["pouch_pose"])), 3):
        g = [v for v in tips.tip_gap(fk, z["joint_pos"][t][:14], hand[t], c).values() if np.isfinite(v)] if t < hold - 25 else []
        gap.append(round(min(g + [40.0]), 1)); height.append(round((float(z["pouch_pose"][t][2]) - TABLE) * 1000, 1))
        rot.append(round(in_hand(z, hold, t)[1], 1) if hold <= t <= rel else None)
    mo = q["motion"]
    return {"side": side, "run": run, "first": a, "n": n, "close": 60, "hold": hold - a, "release": rel - a, "yaw": mo.get("yaw_offset_deg", 0), "along": round((mo.get("along_m") or 0) * 1000), "gap": gap, "height": height, "rot": rot}


def clips(pool):
    r = pool.map(series, [(s, side, run, k) for s, v in CLIPS for side, run, k in v], chunksize=1)
    return {s: r[2 * i:2 * i + 2] for i, (s, _) in enumerate(CLIPS)}


def rim(_):
    d, z = load("tray2_c/1/episodes/1_8114.json"); t = next(e["step"] for e in d["graph_run"]["events"] if e["node"] == "tray_gate") - 1; c = z["plate_pose"][t][:2]
    return {"tray": rect(z["plate_pose"][t], .125, .125, c), "bag": rect(z["pouch_pose"][t], .041, .119, c), "h": round((float(z["pouch_pose"][t][2]) - TABLE) * 1000, 1), "centre": ((z["pouch_pose"][t][:2] - c) * 1000).round(1).tolist()}


def smoke(_):
    out = []
    for v, runs in enumerate((["port"], ["tray_a", "tray_b"], ["tray2_a", "tray2_b", "tray2_c"], ["rim_a"], ["fin_a", "fin_b"])):
        for r in runs:
            for p in sorted((RUN / r / "1/episodes").glob("1_*.json")):
                d, _ = load(p.relative_to(RUN)); g = d["graph_run"]
                out.append({"v": v, "run": r, "seed": d["seed"], "ok": bool(d["success"]), "end": g["reason"] or g["end"], "steps": d["trace_steps"], "picks": [[q["motion"].get("yaw_offset_deg", 0), round((q["motion"].get("along_m") or 0) * 1000)] for q in picks_of(d)],
                            "path": [[e["node"], e["outcome"]] for e in g["events"] if e["node"] in ("hold_check", "carry", "tray_gate", "repick")]})
    return out


def adm_row(p):
    """One admission episode. wrong = decisions against the simulator, scored like the formal analysis (m3b_perception/analyze_perceived.py):
    a bag that leaves the hand and lands in the tray is the tray check's call. slip = largest slide in the hand from the hold check until the
    hand opens; early = more than 25 mm of it while the hand is lowered over the tray."""
    d, z = load(p); ev, wrong = d["graph_run"]["events"], []
    for i, e in enumerate(ev):
        g = e.get("_diag") or {}
        if e["node"] == "tray_gate" and (e["outcome"] == "in_tray") != bool(g.get("in_tray")): wrong.append("托盤檢查")
        if e["node"] == "hold_check" and "rise_mm" in g and (e["outcome"] == "held") != (g["rise_mm"] >= 10): wrong.append("夾持檢查")
        if e["node"] == "carry" and "max_growth_mm" in g and e["outcome"] in ("carried", "dropped"):
            gate = next((x for x in ev[i + 1:] if x["node"] in ("tray_gate", "pick")), {})
            truth = g["max_growth_mm"] > 30 and not (gate.get("node") == "tray_gate" and (gate.get("_diag") or {}).get("in_tray"))
            if (e["outcome"] == "dropped") != truth: wrong.append("搬運檢查")
    slip = early = None; hold = [e for e in ev if e["node"] == "hold_check"][-1]; car = [e for e in ev if e["node"] == "carry"]
    if hold["outcome"] == "held" and car and car[-1]["step"] > hold["step"]:
        h, c = hold["step"], car[-1]["step"]; mv = [in_hand(z, h, t)[0] for t in range(h, released(z, h) + 1)]
        slip, early = round(max(mv), 1), max(mv[c - h:] or [0]) > 25
    gate = [e for e in ev if e["node"] == "tray_gate"]
    return {"task": d["task_index"], "seed": d["seed"], "ok": bool(d["success"]), "wrong": wrong, "end": d["graph_run"]["reason"] or "", "steps": d["trace_steps"], "slip": slip, "early": early,
            "centre": (gate[-1].get("_diag") or {}).get("tray_cheb_mm") if gate else None,
            "picks": [[q["motion"].get("yaw_offset_deg", 0), round((q["motion"].get("along_m") or 0) * 1000)] for q in picks_of(d)],
            "path": [[e["node"], e["outcome"]] for e in ev if e["node"] in ("hold_check", "carry", "tray_gate", "repick")]}


def admission(pool):
    return pool.map(adm_row, sorted(p for t in "012" for p in (RUN / f"adm/{t}/episodes").glob(f"{t}_????.json")))


def admission30(pool):
    """The same measure for the admission on Isaac Lab 3.0 (round 3, 9800-9949)."""
    r = AG / "var/runs/packing/m3_skills/pouch_admission_v3r3/run"
    return [{k: x[k] for k in ("task", "seed", "ok", "slip", "early")} for x in pool.map(adm_row, sorted(p for t in "012" for p in (r / t / "episodes").glob(f"{t}_????.json")))]


def faults(pool):
    """Fault seeds per bag: two nominal, one first pick 6 cm beside the bag, one drop in the carry (SATA: the smoke of the same code)."""
    return pool.map(adm_row, [RUN / f"{r}/{t}/episodes/{t}_{8010 + 100 * t + i}.json" for r, t in (("adm_faults", 0), ("fin_a", 1), ("adm_faults", 2)) for i in range(4)])


EARLY = AG / "var/runs/packing/lab31_early"
EARLY_CLIPS = [("sata", 1, 6387, "sata_old"), ("tie", 2, 6447, "tie_old")]


def early_row(p):
    r = adm_row(p); return {k: r[k] for k in ("task", "seed", "ok", "wrong", "end", "steps", "slip", "early", "centre", "picks", "path")}


def early_side(run, t, seed, sec):
    """Bag slide in the hand per step, from 60 steps before the hold check; sec = the replayed cross-section between the pads."""
    d, z = load(run / f"adm/{t}/episodes/{t}_{seed}.json" if (run / "adm").exists() and run == RUN else run / f"{t}/episodes/{t}_{seed}.json"); ev = d["graph_run"]["events"]
    hold = [e for e in ev if e["node"] == "hold_check"][-1]["step"]; car = [e for e in ev if e["node"] == "carry"][-1]["step"]; rel = released(z, hold)
    half = lambda q: [int(round(v / 5)) for v in q]
    return {"first": hold - 60, "carry": car - hold + 60, "release": rel - hold + 60, "slide": [round(in_hand(z, hold, t)[0], 1) for t in range(hold, rel + 1, 2)],
            "film": [half(q[:-1]) for q in sec["film"]], "table": [int(round(q[-1] / 5)) for q in sec["film"]], "thumb": [half(q) for q in sec["pads"]["thumb"]], "index": [half(q) for q in sec["pads"]["index"]], "at": 60 - 2 * sec["hold"]}


def early(pool):
    """Bags that slid out while the hand was lowered: two picks before / after, and the fresh seeds of graph v4 (Q-Latch did not change)."""
    sec = json.loads((EARLY / "section.json").read_text())
    clips = {n: {"seed": s, "before": early_side(RUN, t, s, sec[f"{t}_{s}"]["old"]), "after": early_side(EARLY / after, t, s, sec[f"{t}_{s}"]["new"])} for n, t, s, after in EARLY_CLIPS}
    return {"clips": clips, "again": pool.map(early_row, sorted(p for r, t in (("sata_old", 1), ("tie_old", 2)) for p in (EARLY / f"{r}/{t}/episodes").glob(f"{t}_????.json"))),
            "fresh": pool.map(early_row, sorted(p for t in "12" for p in (EARLY / f"adm/{t}/episodes").glob(f"{t}_????.json")))}


LEAN_OLD, LEAN_NEW = ("adm_faults", "adm_drops", "lean50_old"), ("lean_faults", "lean_drops", "lean_new", "lean50_new")


def lean_row(p):
    """A SATA fault run and its second picks: height of the bag above its flat height at the plan (simulator, and the rule on the camera
    estimate), height the grasp was planned at, slide and turn in the hand."""
    from openarm_agent.perception.pouch import LYING_CENTROID_DZ, TABLE_TOP_Z, leaning
    d, z = load(p); ev = d["graph_run"]["events"]; Q = picks_of(d); flat = TABLE_TOP_Z + LYING_CENTROID_DZ["sata_cable"]; out = []; r0 = adm_row(p)
    for k, q in enumerate(Q[1:], 2):
        s = q["start_step"]; b, t = z["pouch_pose"][s + 40], z["plate_pose"][s]; yaw = lambda v: 2 * np.arctan2(v[5], v[6]); v, c, m = q["perceived"]["pouch"], q["perceived"]["plate"], q["motion"]
        true, cam = leaning("sata_cable", b[:2], yaw(b), t[:2])[0], leaning("sata_cable", v[:2], yaw(v), c[:2])[0]; al = m.get("along_m") or 0.0
        row = {"k": k, "sim": round(float(b[2] - flat) * 1000, 1), "true": round(true * 1000, 1), "cam": round(cam * 1000, 1), "up": round((v[2] - flat + m.get("lean", 0.0) * al) * 1000, 1), "along": round(al * 1000)}
        h = next((e for e in ev if e["node"] == "hold_check" and e["step"] > s), None)
        if h and h["outcome"] == "held":
            mv = [in_hand(z, h["step"], i) for i in range(h["step"], released(z, h["step"]) + 1)]; row |= {"slide": round(max(x[0] for x in mv), 1), "turn": round(max(x[1] for x in mv))}
        out.append(row)
    return {"seed": d["seed"], "run": p.parents[2].name, "ok": bool(d["success"]), "wrong": r0["wrong"], "path": r0["path"], "again": out}


def lean(pool):
    """Dropped SATA bags with one end on the tray wall: fault runs before and after the height rule."""
    get = lambda runs: pool.map(lean_row, [p for r in runs for p in sorted((EARLY / r / "1/episodes").glob("1_????.json"))])
    old, new = get(LEAN_OLD), get(LEAN_NEW); had = [q for q in pool.map(lean_picks, sorted(p for r in RUN.parent.glob("lab31_*") for p in r.glob("**/1/episodes/1_????.json"))) if q]
    picks = [x for q in had for x in q]
    return {"old": old, "new": new, "n": len(picks), "picks": [x for x in picks if x[1] > 3 or x[2] > 0]}


def lean_picks(p):
    """[seed, height above flat in the simulator, height by the rule from the camera estimate] of every SATA pick planned from the cameras."""
    from openarm_agent.perception.pouch import LYING_CENTROID_DZ, TABLE_TOP_Z, leaning
    d, z = load(p); out = []
    for q in picks_of(d) if "graph_run" in d else []:
        if not q.get("perceived"): continue
        v, c, b = q["perceived"]["pouch"], q["perceived"]["plate"], z["pouch_pose"][min(q["start_step"] + 40, len(z["pouch_pose"]) - 1)]
        out.append([d["seed"], round(float(b[2] - TABLE_TOP_Z - LYING_CENTROID_DZ["sata_cable"]) * 1000, 1), round(leaning("sata_cable", v[:2], 2 * np.arctan2(v[5], v[6]), c[:2])[0] * 1000, 1)])
    return out


PARTS = {"admission": admission, "admission30": admission30, "faults": faults, "explorer": explorer, "picks": picks, "sweep": sweep, "replan": replan, "clips": clips, "rim": rim, "smoke": smoke, "early": early, "lean": lean}

if __name__ == "__main__":
    import openarm_agent.tests.packing.conftest  # noqa: F401  (stub of the simulator's carb module)
    data = json.loads(OUT.read_text().split("=", 1)[1].rstrip().rstrip(";")) if OUT.exists() else {}
    with Pool(8) as pool:
        for name in sys.argv[1:] or PARTS:
            data[name] = PARTS[name](pool); print(name, len(json.dumps(data[name])))
    OUT.write_text("window.D=" + json.dumps(data, ensure_ascii=False, separators=(",", ":")) + ";\n")
    print(OUT.name, OUT.stat().st_size)
