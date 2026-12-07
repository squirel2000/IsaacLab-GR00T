"""Closed JSON edit language. Validation and application never mutate the input."""
from copy import deepcopy
import json


SCHEMA = {
    "set_arg": (["node", "key", "value"], []),
    "add_component": (["node", "id"], []),
    "add_outcome": (["node", "label"], []),
    "insert_node": (["node", "index"], []),
    "add_edge": (["src", "on", "dst"], ["verifier", "index"]),
    "redirect": (["src", "on", "dst"], []),
    "set_id": (["new_id"], []),
}


def _text(value):
    return isinstance(value, str) and bool(value)


def validate(ops):
    """Validate reply syntax independently of graph-dependent preconditions."""
    if not isinstance(ops, list):
        raise ValueError("ops must be a list")
    for i, op in enumerate(ops):
        try:
            if not isinstance(op, dict) or not isinstance(op.get("op"), str) or op["op"] not in SCHEMA:
                raise ValueError("unknown op")
            required, optional = SCHEMA[op["op"]]
            if not set(required) <= op.keys() or op.keys() - {"op", *required, *optional}:
                raise ValueError("incorrect op fields")
            for key in required:
                if key not in ("node", "index", "value") and not _text(op[key]):
                    raise ValueError(f"{key} must be a nonempty string")
            if "index" in op and op["index"] is not None and type(op["index"]) is not int:
                raise ValueError("bad index")
            if "verifier" in op and op["verifier"] is not None and not _text(op["verifier"]):
                raise ValueError("invalid verifier")
            if op["op"] == "insert_node":
                n = op["node"]
                if (not isinstance(n, dict) or set(n) != {"id", "op", "component", "args", "outcomes"}
                        or not _text(n["id"]) or not _text(n["op"]) or not isinstance(n["args"], dict)
                        or any(not isinstance(n[k], list) or not all(_text(v) for v in n[k])
                               for k in ("component", "outcomes")) or type(op["index"]) is not int):
                    raise ValueError("invalid inserted node or index")
            elif "node" in op and not _text(op["node"]):
                raise ValueError("node must be a nonempty string")
            json.dumps(op, allow_nan=False)
        except (ValueError, TypeError) as exc:
            raise ValueError(f"op {i}: {exc}") from exc


def apply(graph, ops):
    validate(ops)
    result = deepcopy(graph)
    for i, op in enumerate(deepcopy(ops)):
        try:
            nodes = {n["id"]: n for n in result["nodes"]}
            kind = op["op"]
            if "node" in op and kind != "insert_node" and op["node"] not in nodes:
                raise ValueError(f"unknown node {op['node']}")
            if kind == "set_arg":
                nodes[op["node"]]["args"][op["key"]] = op["value"]
            elif kind in ("add_component", "add_outcome"):
                field, key = ("component", "id") if kind == "add_component" else ("outcomes", "label")
                values = nodes[op["node"]][field]
                if op[key] in values:
                    raise ValueError(f"duplicate {field}")
                values.append(op[key])
            elif kind == "insert_node":
                if op["node"]["id"] in nodes:
                    raise ValueError("duplicate node id")
                if not 0 <= op["index"] <= len(result["nodes"]):
                    raise ValueError("bad index")
                result["nodes"].insert(op["index"], op["node"])
            elif kind in ("add_edge", "redirect"):
                if op["src"] not in nodes or op["dst"] not in nodes:
                    raise ValueError("unknown node in edge")
                if op["on"] not in nodes[op["src"]]["outcomes"]:
                    raise ValueError("unknown outcome")
                if kind == "redirect":
                    edges = [e for e in result["edges"] if (e["src"], e["on"]) == (op["src"], op["on"])]
                    if len(edges) != 1:
                        raise ValueError("redirect needs exactly one edge")
                    edges[0]["dst"] = op["dst"]
                else:
                    index = op.get("index")
                    index = len(result["edges"]) if index is None else index
                    if not 0 <= index <= len(result["edges"]):
                        raise ValueError("bad index")
                    result["edges"].insert(index, {k: op[k] for k in ("src", "on", "dst")} |
                                           {"verifier": op.get("verifier"), "gt": False})
            elif kind == "set_id":
                result["id"] = op["new_id"]
        except (ValueError, KeyError, TypeError) as exc:
            raise ValueError(f"op {i}: {exc}") from exc
    return result
