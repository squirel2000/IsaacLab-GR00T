"""Writes the per-episode simulator data block of index.html (between /*SIM*/ and /*END*/).
Each run: {seed: [crossing_mm, slip_mm, final_cheb_mm, success, steps, carry_lag_max_mm]} from <step>/place_sim_stats.json
(made by var/runs/packing/m2_sim_prior/failure_analysis/place_sim_stats.py), and the pick sweep block (between /*SW*/ and
/*END*/) from <sweep>/analysis.json (pick_tolerance/analyze.py), and the pinch-window block (between /*PW*/ and /*END*/)
from pinch_window/pinch_window.json: [run, seed, ok, index-tip x in the pouch frame, index-tip height above the table] [mm].
Usage: python sim_data.py"""
import json, re
from pathlib import Path
HERE = Path(__file__).parent
RUNS = HERE.parents[3] / "var/runs/packing/m2_sim_prior"
KEYS = {"b": "dwell_select", "c": "place_carry", "d": "close056_nominal"}   # b = M2.3b, c = M2.3c, d = M2.3d
data = {}
for k, step in KEYS.items():
    eps = json.loads((RUNS / step / "place_sim_stats.json").read_text())["episodes"]
    data[k] = {s: [e["cross_mm"] if e["cross_mm"] == e["cross_mm"] else None, e["slip_mm"], e["final_cheb_mm"], e["ok"], e["steps"],
                   e["carry_lag_max_mm"]] for s, e in eps.items()}
# pick tolerance sweeps: {round: [[seed, dx, dy, dz (mm), droll, dpitch, dyaw (deg), dclose, class, lift_mm], ...]}
SWEEPS = {"r6": "pick_tolerance", "r7": "pick_close056", "r8": "pick_half056", "r9": "pick_planar056"}
sw = {}
for k, step in SWEEPS.items():
    f = RUNS / step / "analysis.json"
    if f.exists():
        sw[k] = [[e["seed"], *[round(e[a], 3) for a in ("dx", "dy", "dz", "droll", "dpitch", "dyaw", "dclose")], e["cls"],
                  e.get("lift_mm")] for e in json.loads(f.read_text())["episodes"]]
HALF_THICK = 3.75   # Q-Latch tet mesh is 7.5 mm thick; the pouch frame origin is its node centroid
pw = [[e["run"], e["seed"], int(e["ok"]), round(e["index"][0], 1), round(e["index"][2] + HALF_THICK, 1)]
      for e in json.loads((RUNS / "pinch_window/pinch_window.json").read_text())["episodes"] if e["run"] in ("r7", "r8a", "r8b", "r9")]
# Packing M3a (R10): offline check signals on the M2 traces + the graph rounds
# sig: [run, seed, cls (ok / no_lift / drop), hold rise mm, carry growth mm (graph window), tray distance mm]
# eps: [seed, kind, ok, steps, pick attempts, place attempts, [[node, outcome, step, value]...]]
M3 = HERE.parents[3] / "var/runs/packing/m3_skills/m3a_graph"
m3a = {"sig": [], "eps": []}
sig_file = M3 / "offline/check_signals.json"
if sig_file.exists():
    for e in json.loads(sig_file.read_text()):
        cls = "ok" if e["ok"] else ("drop" if e.get("rise_mm", -1) >= 10.0 else "no_lift")
        m3a["sig"].append([e["tag"], e["seed"], cls, round(e.get("rise_mm", 0.0), 1), round(e.get("carry_growth_mm", 0.0), 1),
                           round(e["tray_cheb_mm"], 1)])
VAL = {"hold_check": "rise_mm", "carry": "max_growth_mm", "tray_gate": "cheb_mm", "recover_drop": "cheb_mm"}
for rnd in ("m3a_graph/round1", "m3a_graph/round1b", "m3b_perception/data1"):  # data1 = the fault set again, gentle drop
    res = M3.parent / rnd / "run" / "results.jsonl"
    if not res.exists():
        continue
    for line in res.read_text().splitlines():
        r = json.loads(line)
        g = json.loads((M3.parent / rnd / "run" / "episodes" / f"0_{r['seed']}.json").read_text())["graph_run"]
        f = g.get("faults") or {}
        kind = ("F1" if "pick_delta" in f else "F2" if "after_hold_steps" in f.get("drop", {}) else "F3" if "drop" in f
                else "F4" if "place_shift" in f else "N")
        m3a["eps"].append([r["seed"], kind, int(r["success"]), r["steps"], g["pick_attempts"], g["place_attempts"],
                           [[e["node"], e["outcome"], e["step"], e.get(VAL.get(e["node"], ""), None)] for e in g["events"]],
                           {"m3a_graph/round1": "a", "m3a_graph/round1b": "n", "m3b_perception/data1": "b"}[rnd]])
page = HERE / "index.html"
html = page.read_text()
html = re.sub(r"/\*SIM\*/.*?/\*END\*/", lambda m: "/*SIM*/" + json.dumps(data, separators=(",", ":")) + "/*END*/", html, flags=re.S)
html = re.sub(r"/\*SW\*/.*?/\*END\*/", lambda m: "/*SW*/" + json.dumps(sw, separators=(",", ":")) + "/*END*/", html, flags=re.S)
html = re.sub(r"/\*PW\*/.*?/\*END\*/", lambda m: "/*PW*/" + json.dumps(pw, separators=(",", ":")) + "/*END*/", html, flags=re.S)
html = re.sub(r"/\*M3A\*/.*?/\*END\*/", lambda m: "/*M3A*/" + json.dumps(m3a, separators=(",", ":")) + "/*END*/", html, flags=re.S)
page.write_text(html)
print({k: len(v) for k, v in data.items()}, {k: len(v) for k, v in sw.items()}, "pw", len(pw), "m3a", {k: len(v) for k, v in m3a.items()})
