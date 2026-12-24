"""Key event steps of one simulated episode, read from its trace (no replay). Used to place video callouts.

Usage: python episode_events.py <run_dir> <task_index>_<seed> [...]
Prints JSON per episode: close (pinch command starts closing), closed, lift, cross (pouch enters tray zone),
release, home, drop (pouch leaves the hand while the pinch is still closed), stall (wrist >= 20 mm from the
pick target when the pinch closes), min_clear (pouch bottom over the tray wall top, mm).
"""
import json, sys
from pathlib import Path
import numpy as np
from scipy.spatial.transform import Rotation

CLOSED, ZONE, WALL_TOP = 0.84, 0.130, 0.018


def events(run, key):
    s = json.loads((run / "episodes" / f"{key}.json").read_text()); t = np.load(run / "episodes" / f"{key}.npz")
    act, pouch, plate, epos, equat = t["action"], t["pouch_pose"], t["plate_pose"], t["right_eef_pos"], t["right_eef_quat"]
    a = act[:, 20]; n = len(a)
    closed = np.where(a >= a.max() - 0.01)[0]                    # pinch plateau (closure level varies with dclose)
    ev = {"key": key, "steps": n, "success": s["success"]}
    if len(closed):
        c0, c1 = int(closed[0]), int(closed[-1]); ev["closed"], ev["release"] = c0, c1 + 1
        k = c0
        while k > 0 and a[k - 1] < a[k] - 1e-5: k -= 1
        ev["close"] = int(k)
        z0 = pouch[c0, 2]; up = np.where(pouch[c0:, 2] > z0 + 0.02)[0]
        if len(up): ev["lift"] = int(c0 + up[0])
        rel = Rotation.from_quat(equat[c0:c1]).inv().apply(pouch[c0:c1, :3] - epos[c0:c1])
        d = np.linalg.norm(rel - rel[min(30, len(rel) - 1)], axis=1)
        far = np.where(d > 0.03)[0]
        if len(far) and far[0] > 30: ev["drop"] = int(c0 + far[0])
        tgt = s["skill_phase_poses"]["right_m2_qlatch_pinch"]["right"]["poses"]["target"][:3] if "right_m2_qlatch_pinch" in s["skill_phase_poses"] else None
        if tgt is not None:
            ev["grip_err_mm"] = round(float(np.linalg.norm(epos[c0] - np.array(tgt))) * 1000, 1)
    cheb = np.max(np.abs(pouch[:, :2] - plate[:, :2]), axis=1)
    inz = np.where(cheb < ZONE)[0]
    if len(inz):
        ev["cross"] = int(inz[0])
        zc = act[:, 9]; c, r = int(inz[0]), ev.get("release", n)
        top = c + int(np.argmax(zc[c:r] >= zc[c:r].max() - 1e-4)); top_end = top
        while top_end + 1 < r and zc[top_end + 1] >= zc[top] - 0.005: top_end += 1
        if top_end + 1 < r: ev["descend"] = top_end + 1                  # commanded wrist z starts the final descent
        arr = np.where(np.linalg.norm(epos[c:top_end + 1] - act[c:top_end + 1, 7:10], axis=1) < 0.02)[0]
        if len(arr): ev["arrive"] = int(c + arr[0])                       # wrist within 20 mm of the command
    ev["final_cheb_mm"] = round(float(cheb[-1]) * 1000, 1)
    return ev


if __name__ == "__main__":
    run = Path(sys.argv[1])
    for k in sys.argv[2:]:
        print(json.dumps(events(run, k)))


NODE_ZH = {"plan": "規劃", "pick": "夾取", "hold_check": "夾持檢查", "carry": "搬運", "place": "放置",
           "tray_gate": "托盤檢查", "home": "回家", "regrasp": "重抓", "recover_drop": "掉落處理", "repick": "重新撿起",
           "relook": "回 home 再看"}


def graph_events(run, key):
    """Packing M3a graph episodes: step of every node outcome (sidecar graph_run.events; step = env steps so far,
    the video frame is step - 1). Keys: '<node>:<outcome>' (first occurrence) and '<node>:<outcome>#<k>' (k-th),
    plus 'inject' (the injected drop) and phase spans [(start, end, label)] for the step line."""
    s = json.loads((run / "episodes" / f"{key}.json").read_text())
    g = s["graph_run"]
    ev = {"key": key, "steps": s["trace_steps"], "success": s["success"], "phases": []}
    seen, per_node, prev = {}, {}, 0
    for e in g["events"]:
        name = f"{e['node']}:{e['outcome']}"
        seen[name] = seen.get(name, 0) + 1
        per_node[e["node"]] = per_node.get(e["node"], 0) + 1
        ev.setdefault(name, e["step"] - 1)
        ev[f"{name}#{seen[name]}"] = e["step"] - 1
        if e.get("injected_drop_step") is not None:
            ev["inject"] = e["injected_drop_step"] - 1
        # graph v2 (perceived) logs the simulator values under _diag (tray distance as tray_cheb_mm)
        vals = {**e, **{("cheb_mm" if k == "tray_cheb_mm" else k): v for k, v in (e.get("_diag") or {}).items()}}
        for k in ("rise_mm", "max_growth_mm", "cheb_mm"):
            if k in vals:  # value keys count per node: hold_check_rise_mm#2 = the second hold check
                ev.setdefault(f"{e['node']}_{k}", vals[k])
                ev[f"{e['node']}_{k}#{per_node[e['node']]}"] = vals[k]
        if e["node"] != "plan":
            ev["phases"].append((prev, e["step"] - 1, NODE_ZH.get(e["node"], e["node"])))
        prev = e["step"]
    ev["phases"].append((prev, ev["steps"], "結束"))
    return ev
