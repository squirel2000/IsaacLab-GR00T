"""Static admission planning only: this module never launches verification jobs."""
from copy import deepcopy
import ast
import json
from pathlib import Path
import re

from openarm_agent.graph.exec_graph import bom_of, check_graph
from openarm_agent.registry.skill_registry import DEP_EDGES, Registry
from openarm_agent.graph.edit.ops import apply


def _handler_arg_keys():
    """Read the runtime contract without importing the simulator entry point."""
    tree = ast.parse((Path(__file__).resolve().parents[2] / "runtime" / "runner.py").read_text())
    factory = next(n for n in tree.body if isinstance(n, ast.FunctionDef) and n.name == "graph_handlers")
    handlers = {n.name: n for n in factory.body if isinstance(n, ast.FunctionDef)}
    returned = next(n.value.elts[0] for n in factory.body if isinstance(n, ast.Return))
    contracts = {}

    def is_args(expr):
        return (isinstance(expr, ast.Subscript) and isinstance(expr.value, ast.Name)
                and expr.value.id == "node" and isinstance(expr.slice, ast.Constant)
                and expr.slice.value == "args")

    for key, handler in zip(returned.keys, returned.values):
        keys = set()
        for expr in ast.walk(handlers[handler.id]):
            if isinstance(expr, ast.Subscript) and is_args(expr.value):
                arg = expr.slice
            elif (isinstance(expr, ast.Call) and isinstance(expr.func, ast.Attribute)
                  and expr.func.attr == "get" and is_args(expr.func.value) and expr.args):
                arg = expr.args[0]
            else:
                continue
            if isinstance(arg, ast.Constant) and isinstance(arg.value, str):
                keys.add(arg.value)
        contracts[key.value] = keys
    contracts["end"] = {"result", "reason"}
    # The runner reads this before an episode to schedule live perception.
    contracts["pour_gate"].add("pour_targets")
    for op, keys in DOC_ONLY_ARGS.items():
        contracts[op] = contracts[op] | keys
    return contracts


# Args that graphs carry as documentation only: no handler reads them (M3 graphs: retract {"skills": "rest"};
# run_skills always plays the subtask's remaining skills). Listed explicitly so nothing else slips through.
DOC_ONLY_ARGS = {"run_skills": {"skills"}}


ARG_KEYS = _handler_arg_keys()
KNOWN_OPS = frozenset(ARG_KEYS)


def _behaviour(graph):
    result = deepcopy(graph)
    result.pop("id", None)
    for node in result["nodes"]:
        node.pop("component", None)
    return result


def evaluate(graph, ops, registry, stubs=(), *, kinematics=None):
    """Overlay candidate stubs in memory. Optional graph.pipeline_id joins the BOM.

    Runnable means structurally ready for verification, not admitted or successful.
    Episode cost deduplicates evidence runs across all impact reports.
    An optional kinematics callback supplies structural issues for the edited graph.
    """
    result = {"verdict": "rejected", "issues": [], "structural_issues": [], "impact": [],
              "episodes": 0, "graph": None, "bom": []}
    try:
        new = apply(graph, ops)
        result["graph"] = new
        stubs = deepcopy(list(stubs))
        if len({n["id"] for n in stubs}) != len(stubs):
            raise ValueError("duplicate stub ids")
        if any(n["status"] != "candidate" for n in stubs):
            raise ValueError("stub status must be candidate")
        issues = []
        if not ops or _behaviour(new) == _behaviour(graph):
            issues.append("edit changes no behaviour: only component labels or the graph id differ")
        coupled_slots = {e[side] for e in registry.edges if e["type"] in DEP_EDGES
                         for side in ("src", "dst")}
        for stub in stubs:
            sid, slot = stub["id"], stub["slot"]
            if sid in registry.nodes:
                issues.append(f"stub {sid} shadows an existing registry node")
            if stub.get("evidence") != [] or stub.get("legacy_evidence"):
                issues.append(f"stub {sid} carries evidence")
            if slot not in coupled_slots:
                issues.append(f"stub {sid}: slot {slot} has no registry couplings; "
                              "a human must register them before this edit can be costed")
        if any(i.startswith("stub ") for i in issues):
            result.update(issues=issues, structural_issues=list(issues))
            return result
        for node in new["nodes"]:
            op = node["op"]
            if op not in KNOWN_OPS:
                issues.append(f"node {node['id']}: unknown op {op}")
            else:
                extra = node["args"].keys() - ARG_KEYS[op]
                if extra:
                    issues.append(f"node {node['id']}: op {op} unknown arg keys {sorted(extra)}")
        nodes = deepcopy(registry.nodes)
        nodes.update({n["id"]: n for n in stubs})
        reg = Registry(data={"nodes": list(nodes.values()), "edges": deepcopy(registry.edges)})
        bom = ([new["pipeline_id"]] if new.get("pipeline_id") else []) + bom_of(new)
        result["bom"] = bom
        issues += check_graph(new, reg)
        if new.get("pipeline_id"):
            issues += [i for i in reg.bom_check(bom, deployable=new.get("deployable", True)) if i not in issues]
        base_errors = set(registry.validate())  # pre-existing registry problems are not the edit's
        issues += [e for e in reg.validate() if e not in base_errors]
        stub_ids = {n["id"] for n in stubs}

        def allowed(issue):
            if any(issue == f"{i}: status candidate" for i in stub_ids):
                return True
            pair = re.match(r"^uncovered (?:COUPLED_WITH|VERIFIED_BY) (\S+) - (\S+) \(via ", issue)
            return bool(pair and stub_ids.intersection(pair.groups()))

        structural = [i for i in issues if not allowed(i)]
        if kinematics is not None:
            kinematic_issues = kinematics(new)
            issues.extend(kinematic_issues)
            structural.extend(kinematic_issues)
        result.update(issues=issues, structural_issues=structural)
        if structural:
            return result
        slots = {reg.nodes[i]["slot"] for i in bom}
        impact = [reg.impact(n["id"], bom) for n in stubs if n["slot"] in slots]
        runs = {j["run"]: j["n"] for report in impact for j in report["jobs"] if j["run"]}
        result.update(verdict="runnable", impact=impact, episodes=sum(runs.values()))
    except (ValueError, KeyError, TypeError) as exc:
        result["issues"] = result["structural_issues"] = [str(exc)]
    return result


def write_proposal(path, result, proposal):
    """Write a reviewable proposal.json; no registry writes or job execution."""
    path = Path(path)
    if path.suffix != ".json":
        path = path / "proposal.json"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps({"proposal": proposal, **result}, indent=2, allow_nan=False) + "\n")
