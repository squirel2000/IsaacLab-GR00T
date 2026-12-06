"""Bounded graph proposals with at most one structural gate-feedback retry."""
import json

from openarm_agent.graph.exec_graph import bom_of
from openarm_agent.graph.edit.ops import SCHEMA, validate
from openarm_agent.graph.edit.gate import ARG_KEYS



STUB_TYPES = {"id": str, "slot": str, "version": int, "kind": str, "status": str,
              "deployable": bool, "config": dict, "artifact": dict, "evidence": list, "note": str}
STUB_SCHEMA = {"id": "nonempty string", "slot": "nonempty string with registered couplings",
               "version": "integer >= 1", "kind": "string", "status": 'string: "candidate"',
               "deployable": "boolean", "config": "object: {}", "artifact": "object: {}",
               "evidence": "array: []", "note": "string"}
HANDLER_CONTRACT = """skill_approach: skill: pick or place selects the subtask's approach waypoint.
  continuation: true passes continuation=True to approach playback; false uses the default.
  clear_m: non-null metres reaches the same approach pose from above via clear_path, avoiding a straight sweep at object height; null uses the straight line.
  from_idle: true first moves the left hand to the episode's look_idle_pose; requires --look_away.
vla_segment: segment: pick selects PickStop; otherwise ReleaseStop; runs VLA for segment_steps or until the stop.
skill_pick: no args; runs the scripted pick and returns held or not_held from G1.
skill_place: no args; runs measured placement with the same skill tools as skill_pick.
set_grasp: pattern: records the left-hand grasp state without motion.
open_hand: no args; clears the left grasp state and opens the fingers.
run_skills: skills: documentation only; always plays the subtask's remaining skills with continuation=True.
pour_gate: pour_targets: perception selects live bottle and mat poses and the fixed table frame.
  Without pour_targets, uses observed simulator poses. Returns poured or refused on RuntimeError.
harness_task_done: no args; reads simulator task_done, only for deployable=false graphs.
recover: reason: records the first failure and passes this reason to recovery.
end: result: terminal result (success, failure, or harness), returned by exec_graph.
  reason: terminal reason returned by exec_graph; defaults to an empty string."""

def _unique(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError(f"duplicate JSON key {key}")
        result[key] = value
    return result


def _prompt(digest_records, graph, registry, max_tokens, cards=None):
    if type(max_tokens) is not int or max_tokens <= 0:
        raise ValueError("max_tokens must be a positive integer")
    bom = bom_of(graph)
    if graph.get("pipeline_id"):
        bom = [graph["pipeline_id"]] + bom
    nodes = [{k: registry.nodes[i].get(k) for k in ("id", "slot", "status", "note")} for i in bom]
    slots = {n["slot"] for n in nodes}
    # Use an actual BOM node's registry shape, clearing all claimed evidence/artifacts.
    source = registry.nodes[bom[0]]
    example = {k: source[k] for k in STUB_TYPES}
    example.update(id=source["id"] + ".candidate", status="candidate", config={}, artifact={}, evidence=[])
    return ("Propose one graph edit as strict JSON only, with exactly diagnosis (string), ops (list), "
              "new_components (full registry node dictionaries, status candidate), expected_effect (string). "
              "diag/gt fields are diagnostic evidence only; never use them as deployable edge inputs. "
              "New components need a slot that already has registered couplings (listed in registry_edges). "
              "Proposals cannot add registry edges. "
              "Only the closed op schema is allowed; add_edge always has gt=false. "
              f"Return at most {max_tokens} tokens. No tools, code execution, or additional calls.\n" +
              "Candidate stub schema (every field required): " +
              "; ".join(f"{key}: {value}" for key, value in STUB_SCHEMA.items()) + ".\n" +
              "Component ids are labels for the registry and do not change behaviour; "
              "behaviour changes need op/arg/edge changes.\nHandler contract:\n" + HANDLER_CONTRACT + "\n" +
              json.dumps({"candidate_stub_schema": STUB_SCHEMA, "candidate_stub_example": example,
                          "handler_arg_keys": {op: sorted(keys) for op, keys in ARG_KEYS.items()},
                          "digest": digest_records, "graph": graph, "registry_nodes": nodes,
                          # every registered coupling: a new component may only go into a slot that has some
                          "registry_edges": [e for e in registry.edges if e["type"] != "CAN_RECOVER"],
                          "bom_slots": sorted(slots),
                          "op_schema": SCHEMA, **({"skill_cards": cards} if cards is not None else {})}, allow_nan=False))


def _propose(prompt, llm, max_tokens):
    if llm is None:
        from openarm_agent.llm.agent_runner import CodexCli
        cli = CodexCli("codex", None, "medium", "Return a graph-edit JSON object only.", timeout_s=120)
        llm = lambda p: cli(p).text
    return llm(prompt)


def _parse_reply(reply, max_tokens):
    if not isinstance(reply, str) or len(reply.encode()) > max_tokens * 4:
        raise ValueError("invalid or oversized proposer reply")
    result = json.loads(reply, object_pairs_hook=_unique,
                        parse_constant=lambda s: (_ for _ in ()).throw(ValueError(f"invalid JSON constant {s}")))
    if not isinstance(result, dict) or set(result) != {"diagnosis", "ops", "new_components", "expected_effect"}:
        raise ValueError("incorrect proposal fields")
    if not all(isinstance(result[k], str) for k in ("diagnosis", "expected_effect")):
        raise ValueError("diagnosis and expected_effect must be strings")
    validate(result["ops"])
    if not isinstance(result["new_components"], list):
        raise ValueError("new_components must be a list")
    for n in result["new_components"]:
        if (not isinstance(n, dict) or any(k not in n or type(n[k]) is not t for k, t in STUB_TYPES.items())
                or n["status"] != "candidate" or not n["id"] or not n["slot"] or n["version"] < 1):
            raise ValueError("invalid candidate registry node")
    if len({n["id"] for n in result["new_components"]}) != len(result["new_components"]):
        raise ValueError("duplicate candidate ids")
    return result


def propose(digest_records, graph, registry, llm=None, max_tokens=4096, *, cards=None):
    """One strict JSON call; injected llm(prompt)->str avoids CLI imports.

    max_tokens bounds UTF-8 reply bytes conservatively (4 bytes/token).
    """
    return _parse_reply(_propose(_prompt(digest_records, graph, registry, max_tokens, cards=cards), llm, max_tokens), max_tokens)


def propose_loop(digest_records, graph, registry, gate_fn, llm=None, max_tokens=4096, max_calls=2, *, cards=None):
    """Return the first runnable attempt, retrying a rejection at most once.

    Gate summaries retain diagnostics and impact planning but omit the full graph.
    A zero call budget returns no attempts; budgets above two still allow only one retry.
    Reply validation failures count as rejections; LLM/CLI call errors propagate.
    """
    if type(max_calls) is not int or max_calls < 0:
        raise ValueError("max_calls must be a nonnegative integer")
    context = _prompt(digest_records, graph, registry, max_tokens, cards=cards)
    result = {"attempts": [], "final": None}
    for index in range(min(max_calls, 2)):
        prompt = context
        if index:
            first = result["attempts"][0]
            feedback = (first["raw_reply"] if first["proposal"] is None
                        else json.dumps(first["proposal"], allow_nan=False))
            prompt += ("\nFirst " + ("raw reply" if first["proposal"] is None else "proposal") + ":\n" + feedback
                       + "\nGate structural_issues (verbatim):\n"
                       + "\n".join(first["gate"]["structural_issues"])
                       + "\nReturn a corrected graph edit as strict JSON with the same fields.")
        reply = _propose(prompt, llm, max_tokens)  # Call errors, including ValueError, propagate.
        try:
            proposal = _parse_reply(reply, max_tokens)
        except ValueError as exc:
            summary = {"verdict": "rejected", "structural_issues": [f"reply invalid: {exc}"]}
            result["attempts"].append({"proposal": None,
                                       "raw_reply": reply[:4000] if isinstance(reply, str) else str(reply)[:4000],
                                       "gate": summary})
        else:
            verdict = gate_fn(proposal)
            summary = {k: v for k, v in verdict.items() if k != "graph"}
            result["attempts"].append({"proposal": proposal, "gate": summary})
        if summary["verdict"] == "runnable":
            result["final"] = index
            break
        if summary["verdict"] != "rejected":
            break
    return result
