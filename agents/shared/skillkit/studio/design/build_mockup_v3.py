"""Build mockup_v3.html (S0-S7 analysis views + comment drawer) from mockup_v2.html's tokens and icons and real
Packing data. Run from anywhere: python build_mockup_v3.py. Reads gitignored run data under
agents/openarm-agentbot/var/runs/packing; the generated HTML embeds the numbers it needs."""
import json
import math
import subprocess
import sys
from pathlib import Path

import numpy as np
import yaml

HERE = Path(__file__).resolve().parent
ROOT = next(p for p in HERE.parents if (p / "workspace.yaml").is_file())
AGENT = ROOT / "agents/openarm-agentbot"
RUNS = AGENT / "var/runs/packing"

v2 = (HERE / "mockup_v2.html").read_text()
css = v2[v2.index("<style>") + 7:v2.index("</style>")]
icons = v2[v2.index("const IC={"):v2.index("\n};", v2.index("const IC={")) + 3]

graph = json.loads((AGENT / "registry/graph_collect_packing_v2.json").read_text())
design = json.loads((RUNS / "m2_sim_prior/failure_analysis/place_design_check.json").read_text())
rounds = json.loads((RUNS / "m3_skills/pouch_rounds/analysis.json").read_text())
sweep = json.loads((RUNS / "m2_sim_prior/pick_tolerance/analysis.json").read_text())

edges = {}
for ep in rounds["episodes"]:
    path = ep["path"]
    for a, b in zip(path, path[1:]):
        key = f"{a}>{b.split(':')[0]}"
        edges[key] = edges.get(key, 0) + 1
    if path:
        key = f"{path[-1]}>END"
        edges[key] = edges.get(key, 0) + 1

data = dict(
    graph=dict(nodes=[{k: n.get(k) for k in ("id", "op", "component", "outcomes")} for n in graph["nodes"]],
               edges=[{k: e.get(k) for k in ("src", "on", "dst", "verifier")} for e in graph["edges"]],
               traversals=edges, n_episodes=len(rounds["episodes"])),
    design={k: {s: round(v["cross_mm"], 1) for s, v in rows.items() if v["cross_mm"] == v["cross_mm"]}
            for k, rows in design.items() if k.startswith("real60/")},
    design_rows={k: {s: rows[s] for s in ("2017", "2025", "2005")} for k, rows in design.items()
                 if k in ("real60/as_run", "real60/all")},
    rounds=[{k: ep[k] for k in ("task", "seed", "kind", "success", "path", "wrong_decisions", "steps")}
            for ep in rounds["episodes"]],
    sweep=dict(n=sweep["n"], success=sweep["success"], classes={k: len(v) for k, v in sweep["classes"].items()},
               axes={k: {"rb": v["rank_biserial"], "p": v["p"], "terciles": v["success_by_tercile"]}
                     for k, v in sweep["axes"].items()}),
)

# S0/S1: cards, readiness output and the 303 successful Q-Latch episodes collected in M4
KIT = ROOT / "agents/shared/skillkit"
CASE = KIT / "examples/packing_m2_pouch"


def kit(*args):
    out = subprocess.run([sys.executable, KIT / "tools/skillkit.py", *args, "--json"], capture_output=True, text=True)
    return json.loads(out.stdout)


card = yaml.safe_load((CASE / "task_card.yaml").read_text())
body = yaml.safe_load((ROOT / "agents/shared/commons/embodiments/openarm_o6.yaml").read_text())
pre = yaml.safe_load((CASE / "s1_preflight.yaml").read_text())
lo, hi, pouch, tray, secs = np.full(14, np.inf), np.full(14, -np.inf), [], [], []
for f in sorted((RUNS / "m4_collect/collect/run/episodes").glob("0_*.json")):
    ep = json.loads(f.read_text())
    if not ep["success"]:
        continue
    q = np.load(f.with_suffix(".npz"))["joint_pos"][:, :14]
    lo, hi = np.minimum(lo, q.min(0)), np.maximum(hi, q.max(0))
    pouch.append([round(v, 3) for v in ep["objects_at_start"]["pouch"][:2]])
    tray.append([round(v, 3) for v in ep["objects_at_start"]["plate"][:2]])
    secs.append(round(ep["steps"] / body["control"]["policy_rate_hz"], 1))
limits = [lim for arm in body["arms"] for lim in arm["joint_limits_rad"]]
data["s0"] = dict(
    ready=kit("ready", str(CASE)), pouch=pouch, tray=tray, secs=secs,
    joints=[dict(lim=[round(math.degrees(v), 1) for v in lim], use=[round(math.degrees(v), 1) for v in (a, b)])
            for lim, a, b in zip(limits, lo.tolist(), hi.tolist())],
    demo_missing=not (ROOT / card["demo"]["sources"][0]["path"]).exists(),
    phases=[dict(id=p["id"], intent=p["intent"], post=p["post"]["v"], timeout=p["timeout_s"]["v"],
                 obs=[o["signal"] for o in p["required_obs"]],
                 steps=[[s["effector"], s["action"], s["object"]] for s in p["steps"]]) for p in card["phases"]])
data["s1"] = dict(state=kit("check-preflight", str(CASE / "s1_preflight.yaml")),
                  checks=[dict(id=c["id"], title=c["title"], learned=c["learned_from"], method=c["method"],
                               pass_if=c["pass_if"]["v"], src=c["pass_if"]["src"], status=c["status"],
                               n=len(c["inputs"])) for c in pre["checks"]])


# S0 demo annotation: signals and draft boundaries of one simulated episode, and each end condition measured on all
# 303 episodes. The fingertip is taken 38 mm along the index distal link (pad centre 28 mm + half pad 10 mm).
def rotate(q, v):
    u, w = q[:, :3], q[:, 3:]
    return v + 2 * np.cross(u, np.cross(u, v) + w * v)


TABLE, TRAY_BOTTOM, TRAY_H, TRAY_OPEN = 0.596, 0.5974, 0.020, 60.5
seeds, cond = [], dict(tip=[], rise=[], clear=[], off=[], speed=[])
for n, f in enumerate(sorted((RUNS / "m4_collect/collect/run/episodes").glob("0_*.json"))):
    ep, z = json.loads(f.read_text()), np.load(f.with_suffix(".npz"))
    if not ep["success"]:
        continue
    q, pouch_z, k = z["joint_pos"], z["pouch_pose"][:, 2], list(z["hand_body_names"]).index("R_index_distal")
    close, T = q[:, 20], len(q)
    tip = (z["hand_body_pos"][:, k] + rotate(z["hand_body_quat"][:, k], np.tile([[0, 0, 0.038]], (T, 1))))[:, 2]
    off = np.abs(z["pouch_pose"][:, :2] - z["plate_pose"][:, :2]).max(1) * 1000
    speed = np.r_[0, np.abs(np.diff(q[:, 7:14], axis=0)).max(1) * 30]
    events = {e["node"]: e for e in ep["graph_run"]["events"]}
    closed = int(np.argmax(close > 0.85))
    onset = closed - int(np.argmax(close[:closed][::-1] < 0.54))
    lifted = int(np.argmax(pouch_z - pouch_z[0] > 0.02))
    over = int(np.argmax((off < TRAY_OPEN) & (np.arange(T) > lifted)))
    falling = over + int(np.argmax(close[over:] < 0.85))
    opened = over + int(np.argmax(close[over:] < 0.56))
    home = events["home"]["step"]
    seeds.append(int(f.stem.split("_")[1]))
    for key, value in dict(tip=(tip[onset] - TABLE) * 1000, rise=events["hold_check"]["_diag"]["rise_mm"],
                           clear=(pouch_z[over] - TRAY_BOTTOM - TRAY_H) * 1000, off=off[opened],
                           speed=speed[home:home + 10].max()).items():
        cond[key].append(round(float(value), 2))
    if n == 0:
        xy = z["right_eef_pos"][:, :2]
        near = int(np.argmax(np.linalg.norm(xy - xy[onset], axis=1) < 0.01))
        top = lifted + int(np.argmax(pouch_z[lifted:over] > pouch_z[lifted:over].max() - 0.005))
        lower = falling - int(np.argmax(pouch_z[over:falling][::-1] > pouch_z[over:falling].max() - 0.01))
        away = opened + int(np.argmax(z["right_eef_pos"][opened:, 2] > z["right_eef_pos"][opened:, 2].max() - 0.01))
        demo = dict(n=T, cut=[0, near, onset, closed, lifted, top, lower, falling, opened, away, home],
                    mark=[onset, int(np.argmax(pouch_z - pouch_z[0] > 0.005)), over, opened],
                    close=[round(float(v), 2) for v in close[::3]],
                    height=[round(float(v - pouch_z[0]) * 1000, 1) for v in pouch_z[::3]],
                    speed=[round(float(v), 2) for v in np.convolve(speed, np.ones(5) / 5, "same")[::3]])
data["ann"] = dict(demo=demo, seeds=seeds, cond=cond)

page = (HERE / "mockup_v3.src.html").read_text()
page = page.replace("/*V2CSS*/", css).replace("/*V2ICONS*/", icons)
page = page.replace("/*DATA*/", "const D=" + json.dumps(data, separators=(",", ":")) + ";")
(HERE / "mockup_v3.html").write_text(page)
print("mockup_v3.html", len(page), "bytes")
