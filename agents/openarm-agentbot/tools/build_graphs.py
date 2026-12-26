"""Write graph v2, the two approach bench graphs and the v4 candidate, then check them.

    python -m openarm_agent build-graphs            # graphs
    python -m openarm_agent build-registry          # registry (reads graph v2)
    python -m openarm_agent build-graphs --check    # check + impact
(agents/openarm-agentbot on PYTHONPATH)

graph.pour_water.v2   = v1 + approach_pick {clear_m: 0.03, component motion.approach_clear.v1} (look-back to idle kept);
                        a proprio miss -> approach_pick_direct (back to idle, v1 straight line) -> vla_pick.
graph.bench_approach.direct / .clear: approach_pick -> end (non-deployable), for the no-VLA bench. "clear_m" is in the
approach args of both (null = the v1 straight path), so both record diag_gt at the handoff.
graph.pour_water.v4   = v3 + pour_gate {pour_targets: perception, component perception.bottle_cyl.v1}, with
                        policy.vla_n17_150k.v2 (retrained 150k weights) in place of v1.

    python -m openarm_agent build-graphs --packing  # Packing M3a: graph.collect.packing.v1 (runtime/packing_graph.py)
"""
import argparse
import json
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
sys.path.insert(0, str(ROOT))
from tools.graph_m3 import N, graph as graph_m3  # noqa: E402
from openarm_agent.graph.exec_graph import bom_of, check_graph  # noqa: E402
from openarm_agent.registry.skill_registry import Registry  # noqa: E402

OUT = ROOT / "registry"
APPROACH = "motion.approach_clear.v1"
CLEAR_M = 0.03
VLA_V1, VLA_V2 = "policy.vla_n17_150k.v1", "policy.vla_n17_150k.v2"


def graph_v2():
    g = graph_m3(1, "verifier.placed_g5.v1")
    g["id"] = "graph.pour_water.v2"
    pick = next(n for n in g["nodes"] if n["id"] == "approach_pick")
    pick["args"]["clear_m"] = CLEAR_M
    pick["component"].append(APPROACH)
    pick["outcomes"] = ["done", "missed"]
    # proprio miss (FK vs commanded > 10 mm / 5 deg: the arm hit the joint1 limit) -> v1 straight line from idle
    g["nodes"].insert(1, N("approach_pick_direct", "skill_approach", ["motion.skills.v1", "perception.sam3.v2"],
                           skill="pick", continuation=False, from_idle=True, clear_m=None))
    g["edges"][1:1] = [{"src": "approach_pick", "on": "missed", "dst": "approach_pick_direct", "verifier": APPROACH,
                        "gt": False},
                       {"src": "approach_pick_direct", "on": "done", "dst": "vla_pick", "verifier": None, "gt": False}]
    return g


def graph_v4():
    g = json.loads((OUT / "graph_pour_water_v3.json").read_text())
    g["id"] = "graph.pour_water.v4"
    pour = next(n for n in g["nodes"] if n["id"] == "pour_gate")
    pour["args"]["pour_targets"] = "perception"
    pour["component"].append("perception.bottle_cyl.v1")
    for n in g["nodes"]:  # retrained weights (2026-12-16): the v1 checkpoint was deleted 2026-12-04
        n["component"] = [VLA_V2 if c == VLA_V1 else c for c in n["component"]]
    return g


def bench(kind):
    """approach -> end; the clear bench has graph v2's proprio-miss fallback too."""
    clear = kind == "clear"
    comp = ["motion.skills.v1", "perception.sam3.v2"]
    nodes = [N("approach_pick", "skill_approach", comp + ([APPROACH] if clear else []),
               ("done", "missed") if clear else ("done",), skill="pick", continuation=False,
               clear_m=CLEAR_M if clear else None),
             N("end", "end", outcomes=(), result="harness", reason="bench: approach only")]
    edges = [{"src": "approach_pick", "on": "done", "dst": "end", "verifier": None, "gt": False}]
    if clear:
        nodes.insert(1, N("approach_pick_direct", "skill_approach", comp, skill="pick", continuation=False,
                          from_idle=True, clear_m=None))
        edges += [{"src": "approach_pick", "on": "missed", "dst": "approach_pick_direct", "verifier": APPROACH,
                   "gt": False},
                  {"src": "approach_pick_direct", "on": "done", "dst": "end", "verifier": None, "gt": False}]
    return {"id": f"graph.bench_approach.{kind}", "deployable": False, "start": "approach_pick",
            "nodes": nodes, "edges": edges}


def name(g):
    return OUT / f"{g['id'].replace('graph.', 'graph_').replace('.', '_')}.json"


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--check", action="store_true", help="check against the registry and print Registry.impact")
    ap.add_argument("--packing", action="store_true", help="write and check only the Packing graph")
    a = ap.parse_args()
    if a.packing:
        from openarm_agent.runtime.packing_graph import POUCH_SKILLS, graph_for, graph_versions

        reg = Registry(OUT / "registry.json")
        for g in (graph_for(p, v) for p in POUCH_SKILLS for v in graph_versions(p)):
            name(g).write_text(json.dumps(g, indent=1))
            print(name(g).name, len(g["nodes"]), "nodes", len(g["edges"]), "edges;", check_graph(g) or "ok",
                  "| registry BOM:", check_graph(g, reg) or "ok")
        return
    graphs = [graph_v2(), bench("direct"), bench("clear"), graph_v4()]
    reg = Registry(OUT / "registry.json") if a.check else None
    for g in graphs:
        if not a.check:
            name(g).write_text(json.dumps(g, indent=1))
        issues = check_graph(g, reg)
        print(name(g).name, len(g["nodes"]), "nodes", len(g["edges"]), "edges;", issues or "ok")
    if a.check:
        bom = ["pipeline.pour_water.v2"] + bom_of(graphs[0])
        print("BOM", sorted(set(bom_of(graphs[0]))) == sorted(set(reg.nodes["pipeline.pour_water.v2"]["components"])))
        print(json.dumps(reg.impact(APPROACH, bom), indent=1))


if __name__ == "__main__":
    main()
