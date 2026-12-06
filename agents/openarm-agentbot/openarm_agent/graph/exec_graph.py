"""M3: execution graph for the hybrid pipeline (GaP-style: skills as nodes, verifier outcomes as edges).

Graph file (JSON): {"id", "deployable": bool, "start": node id,
  "nodes": [{"id", "op", "component": [registry id], "args": {...}, "outcomes": [label]}],
  "edges": [{"src", "on": label, "dst", "verifier": registry id | None, "gt": bool}]}

An "end" node returns no outcome; its args say {"result": "success" | "failure" | "harness", "reason"}.
Handlers are op -> f(node, ctx) -> outcome label; runner binds them to the robo API and RepairTools.
"""

import json
from pathlib import Path

MAX_STEPS = 64


def load(path) -> dict:
    return json.loads(Path(path).read_text())


def _index(graph):
    nodes = {n["id"]: n for n in graph["nodes"]}
    out = {}
    for e in graph["edges"]:
        out.setdefault(e["src"], {}).setdefault(e["on"], []).append(e)
    return nodes, out


def check_graph(graph, registry=None) -> list[str]:
    """Static problems (empty when the graph is runnable); with a registry, also its component BOM and verifiers."""
    issues = []
    nodes, out = _index(graph)
    if len(nodes) != len(graph["nodes"]):
        issues.append("duplicate node ids")
    if graph["start"] not in nodes:
        return issues + [f"start {graph['start']!r} is not a node"]
    for e in graph["edges"]:
        if e["src"] not in nodes or e["dst"] not in nodes:
            issues.append(f"edge {e['src']} -{e['on']}-> {e['dst']}: unknown node")
        elif e["on"] not in nodes[e["src"]].get("outcomes", []):
            issues.append(f"edge {e['src']} -{e['on']}->: {e['on']!r} is not an outcome of {e['src']}")
        if graph.get("deployable", True) and e.get("gt"):
            issues.append(f"deployable graph has a GT edge {e['src']} -{e['on']}-> {e['dst']}")
    for n in graph["nodes"]:
        if n["op"] == "end":
            if n.get("outcomes"):
                issues.append(f"end node {n['id']} has outcomes")
            continue
        if not n.get("outcomes"):
            issues.append(f"{n['id']} has no outcomes")
        for label in n.get("outcomes", []):
            k = len(out.get(n["id"], {}).get(label, []))
            if k != 1:
                issues.append(f"{n['id']} outcome {label!r} has {k} edges")
    seen, frontier = {graph["start"]}, [graph["start"]]
    while frontier:
        nxt = [e["dst"] for i in frontier for es in out.get(i, {}).values() for e in es if e["dst"] not in seen]
        seen |= set(nxt)
        frontier = nxt
    issues += [f"{i} is unreachable" for i in nodes if i not in seen]
    # every node must reach an end node
    ends = {i for i, n in nodes.items() if n["op"] == "end"}
    reach_end = set(ends)
    changed = True
    while changed:
        changed = False
        for i in nodes:
            if i not in reach_end and any(e["dst"] in reach_end for es in out.get(i, {}).values() for e in es):
                reach_end.add(i)
                changed = True
    issues += [f"{i} never reaches an end node" for i in nodes if i not in reach_end]
    if registry is not None:
        bom = bom_of(graph)
        issues += registry.bom_check(bom, deployable=graph.get("deployable", True))
        issues += [f"edge {e['src']} -{e['on']}->: verifier {e['verifier']} not in the graph's components"
                   for e in graph["edges"] if e.get("verifier") and e["verifier"] not in bom]
    return issues


def bom_of(graph) -> list[str]:
    """Registry ids the graph's nodes use, in first-use order."""
    bom = []
    for n in graph["nodes"]:
        for c in n.get("component", []):
            if c not in bom:
                bom.append(c)
    return bom


def run(graph, handlers, ctx, max_steps=MAX_STEPS) -> dict:
    """Walk the graph from start. Returns {"end": node id, "result", "reason", "trace": [{node, op, outcome, edge}]}."""
    nodes, out = _index(graph)
    trace = []
    node = nodes[graph["start"]]
    for _ in range(max_steps):
        if node["op"] == "end":
            trace.append({"node": node["id"], "op": "end"})
            return {"end": node["id"], "result": node["args"]["result"], "reason": node["args"].get("reason", ""),
                    "trace": trace}
        outcome = handlers[node["op"]](node, ctx)
        edges = out.get(node["id"], {}).get(outcome, [])
        if outcome not in node["outcomes"] or len(edges) != 1:
            raise RuntimeError(f"{node['id']}: outcome {outcome!r} has no single edge")
        edge = edges[0]
        trace.append({"node": node["id"], "op": node["op"], "outcome": outcome,
                      **({"verifier": edge["verifier"]} if edge.get("verifier") else {}),
                      **({"gt": True} if edge.get("gt") else {})})
        node = nodes[edge["dst"]]
    raise RuntimeError(f"graph {graph.get('id')} exceeded {max_steps} steps")
