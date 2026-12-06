"""M2: versioned skill registry with admission evidence and couplings.

M1's pipeline is spread over the gr00t script snapshot, the residual checkpoint, verify/deploy_verifiers.py constants, the
--vla_stops JSON and the recovery library, and nothing recorded which combinations were verified (R3-A: the R2 grasp
holds the mug ~12 mm off the base grasp, so the unchanged open-loop place fell 44 -> 34/50).

Registry file (JSON): {"nodes": [...], "edges": [...]}
  node: {"id", "slot", "version", "kind", "status": candidate|admitted|rejected|retired, "deployable": bool,
         "config": {run setting: value}, "artifact": {...}, "evidence": [entry], "note",
         recovery nodes also "trigger", "impl": program|code|abort, "steps", "code", "origin", "legacy_evidence",
         pipeline nodes also "components": [node id]}
  evidence entry: {"run", "benchmark", "seeds", "n", "pass", "passed": bool, "gate", "report", "pins": [node id], "split"}
  edge: {"type": REQUIRES|COUPLED_WITH|VERIFIED_BY|CAN_RECOVER, "src": slot, "dst": slot | "failure:<type>", "via"}

Edges relate slots (stable across versions); evidence pins concrete node ids. A bill of materials (BOM, one node per
slot) is covered when every COUPLED_WITH / VERIFIED_BY pair inside it has a passed evidence entry, on either node,
that pins the other node.
"""

import hashlib
import json
import re
from pathlib import Path

EDGE_TYPES = ("REQUIRES", "COUPLED_WITH", "VERIFIED_BY", "CAN_RECOVER")
DEP_EDGES = ("REQUIRES", "COUPLED_WITH", "VERIFIED_BY")
PAIR_EDGES = ("COUPLED_WITH", "VERIFIED_BY")
STATUSES = ("candidate", "admitted", "rejected", "retired")
SPLITS = ("calibration", "dev", "admission", "rerun", "other")
EVIDENCE_KEYS = frozenset({"run", "benchmark", "seeds", "n", "pass", "passed", "gate", "report", "pins", "split"})
RECOVER_PREFIX = "recover."


def md5(path) -> str | None:
    return hashlib.md5(Path(path).read_bytes()).hexdigest() if path else None


class Registry:
    def __init__(self, path=None, data=None):
        self.path = Path(path) if path else None
        if data is None:
            data = json.loads(self.path.read_text()) if self.path and self.path.exists() else {"nodes": [], "edges": []}
        self.nodes = {n["id"]: n for n in data["nodes"]}
        self.edges = list(data["edges"])
        if len(self.nodes) != len(data["nodes"]):
            raise ValueError("duplicate node ids")

    def resolve_path(self, value):
        """Resolve runs/... metadata under this agent var; leave absolute paths intact."""
        path = Path(value)
        return path if path.is_absolute() else Path(__file__).resolve().parents[2] / "var" / path

    def save(self):
        """Write the registry, keeping nodes another process added since this one loaded it (see Library.save)."""
        if self.path.exists():
            for n in json.loads(self.path.read_text())["nodes"]:
                self.nodes.setdefault(n["id"], n)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.path.write_text(json.dumps({"nodes": list(self.nodes.values()), "edges": self.edges}, indent=1,
                                        ensure_ascii=False))

    def _evidence_errors(self, node_id, entry):
        label = f"{node_id}: evidence {entry.get('run')}"
        errors = [f"{label} missing {key}" for key in sorted(EVIDENCE_KEYS - entry.keys())]
        if "split" in entry and entry["split"] not in SPLITS:
            errors.append(f"{label} invalid split {entry['split']!r}")
        pins = entry.get("pins", [])
        if not isinstance(pins, list) or any(not isinstance(pin, str) for pin in pins):
            errors.append(f"{label} pins must be a list of node ids")
        else:
            errors.extend(f"{label} pins unknown {pin}" for pin in pins if pin not in self.nodes)
        return errors

    def add_evidence(self, node_id, entry):
        node = self.nodes[node_id]
        errors = self._evidence_errors(node_id, entry)
        if errors:
            raise ValueError("; ".join(errors))
        node.setdefault("evidence", []).append(dict(entry))

    def validate(self) -> list[str]:
        """Schema problems (empty when the registry is consistent)."""
        errors = []
        slots = {n["slot"] for n in self.nodes.values()}
        for n in self.nodes.values():
            if n["status"] not in STATUSES:
                errors.append(f"{n['id']}: status {n['status']!r}")
            for e in n.get("evidence", []):
                errors.extend(self._evidence_errors(n["id"], e))
            errors += [f"{n['id']}: unknown component {c}" for c in n.get("components", []) if c not in self.nodes]
        for e in self.edges:
            if e["type"] not in EDGE_TYPES:
                errors.append(f"edge type {e['type']!r}")
            if e["src"] not in slots:
                errors.append(f"edge src slot {e['src']!r} has no node")
            if e["type"] == "CAN_RECOVER":
                if not e["dst"].startswith("failure:"):
                    errors.append(f"CAN_RECOVER dst {e['dst']!r} is not failure:<type>")
            elif e["dst"] not in slots:
                errors.append(f"edge dst slot {e['dst']!r} has no node")
        return errors

    # --- queries -------------------------------------------------------------------------------------------------
    def in_slot(self, slot, status=None) -> list[dict]:
        return sorted((n for n in self.nodes.values() if n["slot"] == slot and (status is None or n["status"] == status)),
                      key=lambda n: n["version"])

    def edges_from(self, slot, types=DEP_EDGES) -> list[dict]:
        return [e for e in self.edges if e["src"] == slot and e["type"] in types]

    def covered(self, a, b) -> dict | None:
        """The passed evidence entry (on a or b) that pins the other node, else None."""
        for x, y in ((a, b), (b, a)):
            for e in self.nodes[x].get("evidence", []):
                if e["passed"] and y in e["pins"]:
                    return e
        return None

    def bom_check(self, bom, deployable=True) -> list[str]:
        """Problems of a BOM (node ids): non-admitted or non-deployable nodes, two nodes in a slot, unmet REQUIRES,
        and COUPLED_WITH / VERIFIED_BY pairs without passed evidence pinning both."""
        issues = [f"unknown node {i}" for i in bom if i not in self.nodes]
        if issues:
            return issues
        by_slot = {}
        for i in bom:
            n = self.nodes[i]
            if n["slot"] in by_slot:
                issues.append(f"slot {n['slot']}: both {by_slot[n['slot']]} and {i}")
            by_slot[n["slot"]] = i
            if n["status"] != "admitted":
                issues.append(f"{i}: status {n['status']}")
            if deployable and not n.get("deployable", True):
                issues.append(f"{i}: not deployable")
        for slot, i in by_slot.items():
            for e in self.edges_from(slot):
                j = by_slot.get(e["dst"])
                if j is None:
                    if e["type"] == "REQUIRES":
                        issues.append(f"{i} requires slot {e['dst']}, none in the BOM")
                    continue
                if e["type"] in PAIR_EDGES and not self.covered(i, j):
                    issues.append(f"uncovered {e['type']} {i} - {j} (via {e.get('via')})")
        return issues

    def dependents(self, slot) -> list[str]:
        """Slots that depend on this slot through REQUIRES / COUPLED_WITH / VERIFIED_BY, transitively, nearest first."""
        found, frontier = [], [slot]
        while frontier:
            nxt = []
            for s in frontier:
                for e in self.edges:
                    if e["type"] in DEP_EDGES and e["dst"] == s and e["src"] != slot and e["src"] not in found:
                        found.append(e["src"])
                        nxt.append(e["src"])
            frontier = nxt
        return found

    def impact(self, node_id, bom=None) -> dict:
        """Re-verification jobs if node_id replaces its slot's node: every dependent node (in the BOM, else every
        admitted one), each with the benchmark of its passed evidence that pins the most BOM nodes (newest on a tie).
        Episodes are counted once per run."""
        slot = self.nodes[node_id]["slot"]
        jobs = []
        for s in self.dependents(slot):
            nodes = [self.nodes[i] for i in bom if self.nodes[i]["slot"] == s] if bom else self.in_slot(s, "admitted")
            for n in nodes:
                passed = [e for e in n.get("evidence", []) if e["passed"]]
                e = max(reversed(passed), key=lambda e: len(set(e["pins"]) & set(bom or ()))) if passed else None
                jobs.append({"node": n["id"], "slot": s, "run": e and e["run"], "benchmark": e and e["benchmark"],
                             "seeds": e and e["seeds"], "n": e["n"] if e else None})
        runs = {j["run"]: j["n"] for j in jobs if j["run"]}
        return {"replaces": node_id, "slot": slot, "jobs": jobs, "episodes": sum(runs.values())}

    def match_config(self, run_config: dict, bom) -> list[str]:
        """Run settings that differ from what the BOM's nodes were verified with."""
        issues = []
        for i in bom:
            for key, want in self.nodes[i].get("config", {}).items():
                if key not in run_config:
                    issues.append(f"{i}: run does not report {key}")
                elif run_config[key] != want:
                    issues.append(f"{i}: {key} = {run_config[key]!r}, verified with {want!r}")
        return issues

    def check_run(self, run_config: dict, pipeline_id: str) -> dict:
        """M2 run check for runner: the pipeline's BOM must be admitted, covered and match the run's settings."""
        bom = [pipeline_id] + self.nodes[pipeline_id]["components"]
        issues = self.bom_check(bom, deployable=self.nodes[pipeline_id].get("deployable", True))
        issues += self.match_config(run_config, bom)
        return {"pipeline": pipeline_id, "bom": bom, "ok": not issues, "issues": issues}


def run_config(args, verifiers, gr00t_script_root) -> dict:
    """The settings of a runner run that registry node configs are matched against (argparse namespace,
    the deploy_verifiers module, the gr00t script root actually used)."""
    stops = json.loads(args.vla_stops) if getattr(args, "vla_stops", None) else None
    return {
        "gr00t_script": Path(str(gr00t_script_root)).name,
        "skills_override_md5": md5(args.skills_override),
        "grasp_residual_md5": md5(args.grasp_residual),
        "residual_in_hand_mm": args.residual_in_hand_mm,
        "place_mode": args.place_mode,
        "live_perception": args.live_perception,
        "perception_cal_md5": md5(args.perception_cal),
        "mug_prompt_fallback": args.mug_prompt_fallback,
        "clear_view_v2": args.clear_view_v2,
        "proprio_lift": args.proprio_lift,
        "reach_guard": args.reach_guard,
        "deploy_verifiers": args.deploy_verifiers,
        "THUMB_GAP_RAD": verifiers.THUMB_GAP_RAD,
        "UPRIGHT_CIRCLE_FRACTION": verifiers.UPRIGHT_CIRCLE_FRACTION,
        "RETRY_DIST_MM": verifiers.RETRY_DIST_MM,
        "PLACED_DIST_MM": verifiers.PLACED_DIST_MM,
        "vla_hybrid": args.vla_hybrid,
        "vla_hold": args.vla_hold,
        "vla_segment_steps": args.vla_segment_steps,
        "vla_stops": stops,
        "domain_rand": args.domain_rand,
        "reset_check": args.reset_check,
        "right_idle_shift": args.right_idle_shift,
        "look_away": args.look_away,
        "fixed_head_camera": args.fixed_head_camera,
        "repair_cards": getattr(args, "repair_cards", False),
        "result_format": getattr(args, "result_format", "dict"),
        "raise_on_failure": getattr(args, "raise_on_failure", False),
    }


class RegistryLibrary:
    """recovery_lib.Library interface over the registry's recovery nodes (slot recover.<trigger>).

    lookup() is Library.lookup (newest admitted skill per trigger) and, given the run's BOM, also skips a skill whose
    couplings with that BOM have no passed evidence. Learning writes recovery nodes; judge() pins the BOM.
    """

    def __init__(self, path, bom=None):
        self.registry = Registry(path)
        self.path = self.registry.path
        self.bom = [i for i in (bom or []) if not self.registry.nodes[i]["slot"].startswith(RECOVER_PREFIX)]

    @staticmethod
    def as_skill(n) -> dict:
        return {"id": n["id"], "version": n["version"], "trigger": n["trigger"], "kind": n["impl"],
                "steps": n.get("steps", []), "code": n.get("code"), "status": n["status"], "origin": n.get("origin"),
                "note": n.get("note", ""), "evidence": n.get("legacy_evidence", {})}

    @property
    def skills(self) -> list[dict]:
        return [self.as_skill(n) for n in self.registry.nodes.values() if n["kind"] == "recovery"]

    def resolve_path(self, value):
        """Resolve runs/... metadata under this agent var; leave absolute paths intact."""
        path = Path(value)
        return path if path.is_absolute() else Path(__file__).resolve().parents[2] / "var" / path

    def save(self):
        self.registry.save()

    def usable(self, n) -> bool:
        """No BOM, or no problem involving this skill when it joins the BOM (other BOM issues are the run check's)."""
        return not self.bom or not [i for i in self.registry.bom_check(self.bom + [n["id"]], deployable=False)
                                    if n["id"] in re.findall(r"[\w.]+", i)]

    def lookup(self, failure: str) -> dict | None:
        found = [n for n in self.registry.in_slot(RECOVER_PREFIX + failure, "admitted") if self.usable(n)]
        return self.as_skill(found[-1]) if found else None

    def candidates(self, failure: str | None = None) -> list[dict]:
        return [s for s in self.skills if s["status"] == "candidate" and (failure is None or s["trigger"] == failure)]

    def add(self, record: dict, origin: str) -> dict:
        slot = RECOVER_PREFIX + record["trigger"]
        version = 1 + max((n["version"] for n in self.registry.in_slot(slot)), default=0)
        node = {"id": f"{slot}.v{version}", "slot": slot, "version": version, "kind": "recovery", "status": "candidate",
                "deployable": True, "trigger": record["trigger"], "impl": record.get("kind", "program"),
                "steps": record.get("steps", []), "code": record.get("code"), "origin": origin,
                "note": record.get("note", ""), "evidence": [], "legacy_evidence": {}, "config": {}}
        self.registry.nodes[node["id"]] = node
        self.save()
        return self.as_skill(node)

    def record_abort(self, failure: str, origin: str) -> dict:
        from openarm_agent.recovery.library import ABORT_AGREEMENT

        slot = RECOVER_PREFIX + failure
        node = next((n for n in self.registry.in_slot(slot) if n["impl"] == "abort"), None)
        if node is None:
            node = self.registry.nodes[self.add({"trigger": failure, "kind": "abort",
                                                 "note": "agent gave up: unrecoverable"}, origin)["id"]]
        origins = node["legacy_evidence"].setdefault("give_ups", [])
        if origin not in origins:
            origins.append(origin)
        if len(origins) >= ABORT_AGREEMENT:
            node["status"] = "admitted"
        self.save()
        return self.as_skill(node)

    def judge(self, skill_id: str, results: list[bool], seeds: list) -> dict:
        from openarm_agent.recovery.library import ADMIT_RATE

        node = self.registry.nodes[skill_id]
        n, k = len(results), sum(bool(r) for r in results)
        passed = bool(n and k / n >= ADMIT_RATE)
        node["legacy_evidence"].update({"verify_n": n, "verify_pass": k, "verify_seeds": list(seeds)})
        self.registry.add_evidence(skill_id, {"split": "admission", "run": f"verify:{skill_id}:{seeds[0] if seeds else ''}", "benchmark": "injected failure states",
                                 "seeds": list(seeds), "n": n, "pass": k, "passed": passed,
                                 "gate": f">= {ADMIT_RATE:.0%} of fresh injected states", "report": None,
                                 "pins": list(self.bom)})
        node["status"] = "admitted" if passed else "rejected"
        self.save()
        return self.as_skill(node)


def open_library(path, bom=None):
    """--recovery_lib loader: a registry file ({"nodes": ...}) gives a RegistryLibrary, else a recovery_lib.Library."""
    from openarm_agent.recovery.library import Library

    p = Path(path)
    if p.exists() and "nodes" in json.loads(p.read_text()):
        return RegistryLibrary(p, bom)
    return Library(p)
