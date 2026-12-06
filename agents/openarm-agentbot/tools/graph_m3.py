"""M3: write the Pour-Water execution graphs and check them against the M2 registry.

    ~/miniforge3/envs/env_isaaclab/bin/python agents/openarm-agentbot/tools/graph_m3.py

v0 = M1-5 as it ran (run_hybrid_deploy + main's recovery call), including the post-pour recovery that main starts
     from the harness task_done (simulator truth): not deployable.
v1 = deployable: the episode ends after the perceived-gated pour.
--g5 v2 writes the same graphs with the candidate G5 (verifier.placed_g5.v2).
"""
import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from openarm_agent.graph.exec_graph import check_graph  # noqa: E402
from openarm_agent.registry.skill_registry import Registry  # noqa: E402

OUT = ROOT / "registry"

MOTION, PERC, GRASP, PLACE = "motion.skills.v1", "perception.sam3.v2", "grasp.mug_r2.v2", "place.mat_measure.v1"
G1, G3 = "verifier.holding_g1.v1", "verifier.upright_g3.v1"
VLA, STOP = "policy.vla_n17_150k.v1", "stop.vla_proprio.v1"
RECOVER = ["recover.mug_near_mat.v1", "recover.mug_on_table.v4", "recover.bottle_knocked.v1", "recover.mug_tipped.v1"]


def N(id_, op, component=(), outcomes=("done",), **args):
    return {"id": id_, "op": op, "component": list(component), "args": args, "outcomes": list(outcomes)}


def E(src, on, dst, verifier=None, gt=False):
    return {"src": src, "on": on, "dst": dst, "verifier": verifier, "gt": gt}


def graph(version, g5):
    recover = lambda id_, reason: N(id_, "recover", [GRASP, PLACE, PERC, G1, G3, g5] + RECOVER, reason=reason)  # noqa: E731
    nodes = [
        N("approach_pick", "skill_approach", [MOTION, PERC], skill="pick", continuation=False),
        N("vla_pick", "vla_segment", [VLA, STOP, G1], ("lifted", "released", "none"), segment="pick"),
        N("grasp_carry", "set_grasp", [MOTION], pattern="mug_grasp"),
        N("approach_place", "skill_approach", [MOTION, PERC], skill="place", continuation=True),
        N("vla_place", "vla_segment", [VLA, STOP, G1], ("released", "none"), segment="place"),
        N("open_hand", "open_hand"),
        N("retract", "run_skills", [MOTION], skills="rest"),
        N("pour_gate", "pour_gate", [g5, G3, MOTION], ("poured", "refused")),
        recover("recover_pick", "vla_pick_failed"),
        recover("recover_place", "vla_place_unconfirmed"),
        N("end", "end", outcomes=(), result="harness"),
    ]
    edges = [
        E("approach_pick", "done", "vla_pick"),
        E("vla_pick", "lifted", "grasp_carry", STOP), E("vla_pick", "released", "open_hand", STOP),
        E("vla_pick", "none", "recover_pick", STOP),
        E("grasp_carry", "done", "approach_place"), E("approach_place", "done", "vla_place"),
        E("vla_place", "released", "open_hand", STOP), E("vla_place", "none", "open_hand", STOP),
        E("open_hand", "done", "retract"), E("retract", "done", "pour_gate"),
        E("pour_gate", "refused", "recover_place", g5),
        E("recover_pick", "done", "end"), E("recover_place", "done", "end"),
    ]
    if version == 0:
        nodes += [N("harness_check", "harness_task_done", outcomes=("done", "not_done")),
                  recover("recover_pour", "POUR_BOTTLE_failed")]
        edges += [E("pour_gate", "poured", "harness_check", g5),
                  E("harness_check", "done", "end", gt=True), E("harness_check", "not_done", "recover_pour", gt=True),
                  E("recover_pour", "done", "end")]
    else:
        edges.append(E("pour_gate", "poured", "end", g5))
    return {"id": f"graph.pour_water.v{version}" + ("" if g5.endswith("v1") else "_g5v2"), "deployable": version == 1,
            "start": "approach_pick", "nodes": nodes, "edges": edges}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--g5", default="v1", choices=["v1", "v2"])
    a = ap.parse_args()
    g5 = f"verifier.placed_g5.{a.g5}"
    reg = Registry(OUT / "registry.json")
    for version in (0, 1):
        g = graph(version, g5)
        issues = check_graph(g, reg if g5 in reg.nodes else None)
        name = OUT / f"{g['id'].replace('graph.', 'graph_').replace('.', '_')}.json"
        name.write_text(json.dumps(g, indent=1))
        print(name.name, len(g["nodes"]), "nodes", len(g["edges"]), "edges;", issues or "ok")


if __name__ == "__main__":
    main()
