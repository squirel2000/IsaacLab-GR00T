"""Phase 4 (c.1): a recovery-skill library the robot uses before calling an LLM.

When the 0-token run fails, the failure is classified from robot-side signals (heights, tilts, grasp flag, mug-mat
distance from perception). An admitted skill for that failure type runs at 0 tokens. Without one, the P3.4 LLM
repair runs; when it saves the episode, the agent writes its fix as a skill record (trigger + tool calls), which
enters the library as a candidate. A candidate is admitted only after it recovers >= ADMIT_RATE of fresh, injected
failure states of its type (Recova-style failure-state generation); "abort" records (give up at once) are admitted
when ABORT_AGREEMENT independent repairs gave up on the same type.

A rejected candidate can be revised by the agent from its verification failures into a "code" skill: a Python cell
over the same tools (PyRUA-style), so it can check and retry, run at 0 tokens like a program.

Library file (JSON): {"skills": [{"id", "version", "trigger", "kind": "program"|"code"|"abort", "steps": [[tool, kwargs]],
"code": str (kind code),
"status": "candidate"|"admitted"|"rejected", "origin", "evidence": {...}}]}
"""

import json
import re
from pathlib import Path

import numpy as np

from openarm_agent.llm.agent_runner import guard_cell, run_cell
from openarm_agent.recovery.repair import REPAIR_API, ToolView

FAILURE_TYPES = ("bottle_knocked", "mug_tipped", "mug_held", "mug_near_mat", "mug_on_table", "pour_failed", "unknown")
UNRECOVERABLE = ("bottle_knocked", "mug_tipped")
STEP_TOOLS = tuple(t for t in REPAIR_API if t not in ("check", "show"))
ADMIT_RATE = 0.9
ABORT_AGREEMENT = 2
NEAR_MAT_M = 0.08
TIPPED_DEG = 45.0


def classify(status: dict, est: dict | None = None) -> str:
    """Failure type from RepairTools.check() (+ estimate() for the mug-mat distance)."""
    if 'mug_placed_est' in status:
        if status['upright_est'] is False:
            return 'mug_tipped'
        if status['holding_est']:
            return 'mug_held'
        if status['mug_placed_est']:
            return 'pour_failed'
        dist = status['dist_mm']
        return ('mug_near_mat' if dist < NEAR_MAT_M * 1000 else 'mug_on_table') if dist is not None else 'unknown'
    if status["bottle_tilt_deg"] > TIPPED_DEG or status["bottle_dz_cm"] < -3.0:
        return "bottle_knocked"
    if status["mug_tilt_deg"] > TIPPED_DEG:
        return "mug_tipped"
    if status["holding_mug"]:
        return "mug_held"
    if status["mug_placed"]:
        return "pour_failed"
    if est and "mug_xy_m" in est and "mat_xy_m" in est:
        dist = sum((a - b) ** 2 for a, b in zip(est["mug_xy_m"], est["mat_xy_m"])) ** 0.5
        return "mug_near_mat" if dist < NEAR_MAT_M else "mug_on_table"
    return "unknown"


class Library:
    def __init__(self, path):
        self.path = Path(path)
        self.skills = json.loads(self.path.read_text())["skills"] if self.path.exists() else []

    def save(self):
        """Write the library, keeping records another process added since this one loaded it (P4: the P4.1 run
        rewrote the file and dropped a skill added meanwhile by revise_skill.py)."""
        self.path.parent.mkdir(parents=True, exist_ok=True)
        if self.path.exists():
            mine = {s["id"] for s in self.skills}
            self.skills += [s for s in json.loads(self.path.read_text())["skills"] if s["id"] not in mine]
        self.path.write_text(json.dumps({"skills": self.skills}, indent=1))

    def lookup(self, failure: str) -> dict | None:
        """Newest admitted skill for this failure type."""
        found = [s for s in self.skills if s["trigger"] == failure and s["status"] == "admitted"]
        return max(found, key=lambda s: s["version"]) if found else None

    def candidates(self, failure: str | None = None) -> list[dict]:
        return [s for s in self.skills if s["status"] == "candidate" and (failure is None or s["trigger"] == failure)]

    def add(self, record: dict, origin: str) -> dict:
        """Store a validated record as a candidate (new version of its trigger)."""
        version = 1 + max((s["version"] for s in self.skills if s["trigger"] == record["trigger"]), default=0)
        skill = {"id": f"recover.{record['trigger']}.v{version}", "version": version, "trigger": record["trigger"],
                 "kind": record.get("kind", "program"), "steps": record.get("steps", []), "code": record.get("code"),
                 "status": "candidate",
                 "origin": origin, "note": record.get("note", ""), "evidence": {}}
        self.skills.append(skill)
        self.save()
        return skill

    def record_abort(self, failure: str, origin: str) -> dict:
        """One more independent give-up on this type; admitted at ABORT_AGREEMENT."""
        skill = next((s for s in self.skills if s["trigger"] == failure and s["kind"] == "abort"), None)
        if skill is None:
            skill = self.add({"trigger": failure, "kind": "abort", "note": "agent gave up: unrecoverable"}, origin)
        origins = skill["evidence"].setdefault("give_ups", [])
        if origin not in origins:
            origins.append(origin)
        if len(origins) >= ABORT_AGREEMENT:
            skill["status"] = "admitted"
        self.save()
        return skill

    def judge(self, skill_id: str, results: list[bool], seeds: list) -> dict:
        """Verification outcome of a candidate: admitted at >= ADMIT_RATE, else rejected."""
        skill = next(s for s in self.skills if s["id"] == skill_id)
        n, k = len(results), sum(bool(r) for r in results)
        skill["evidence"].update({"verify_n": n, "verify_pass": k, "verify_seeds": list(seeds)})
        skill["status"] = "admitted" if n and k / n >= ADMIT_RATE else "rejected"
        self.save()
        return skill


def validate_record(record: dict) -> dict:
    """Check an agent-written skill record; returns it normalized or raises ValueError."""
    if record.get("trigger") not in FAILURE_TYPES:
        raise ValueError(f"trigger must be one of {FAILURE_TYPES}")
    kind = record.get("kind", "program")
    if kind not in ("program", "code", "abort"):
        raise ValueError("kind must be program, code or abort")
    if kind == "code":
        code = record.get("code")
        if not isinstance(code, str) or not code.strip():
            raise ValueError("a code skill needs code")
        refused = guard_cell(code, REPAIR_API)
        if refused:
            raise ValueError(refused)
        return {"trigger": record["trigger"], "kind": kind, "steps": [], "code": code,
                "note": str(record.get("note", ""))[:300]}
    steps = []
    for step in record.get("steps", []):
        name, kwargs = (step[0], step[1] if len(step) > 1 else {}) if isinstance(step, list) else (step, {})
        if name not in STEP_TOOLS:
            raise ValueError(f"step tool {name!r} not in {STEP_TOOLS}")
        if not isinstance(kwargs, dict):
            raise ValueError("step kwargs must be an object")
        steps.append([name, kwargs])
    if kind == "program" and not steps:
        raise ValueError("a program needs steps")
    return {"trigger": record["trigger"], "kind": kind, "steps": steps, "note": str(record.get("note", ""))[:300]}


def parse_record(text: str) -> dict:
    """The first JSON object in an agent reply (inside a ```json fence or bare); code strings may contain braces."""
    decoder = json.JSONDecoder()
    for start in [m.end() for m in re.finditer(r"```(?:json)?\s*", text)] + [i for i, ch in enumerate(text) if ch == "{"]:
        try:
            obj, _ = decoder.raw_decode(text[start:].lstrip())
        except json.JSONDecodeError:
            continue
        if isinstance(obj, dict):
            return validate_record(obj)
    raise ValueError("no JSON object in the reply")


def execute(skill: dict, tools) -> dict:
    """Run a library skill through the repair tools (0 tokens). Stops at the first tool error."""
    if skill["kind"] == "abort":
        return {"stop": "skill_abort", "skill": skill["id"], "error": None}
    if skill["kind"] == "code":
        out = run_cell(skill["code"], {"api": ToolView(tools), "np": np})
        error = out if "Traceback" in out else None
        return {"stop": "skill_error" if error else "skill_done", "skill": skill["id"], "error": error, "output": out[-800:]}
    for name, kwargs in skill["steps"]:
        try:
            out = tools.call(name, **kwargs)
        except Exception as exc:  # noqa: BLE001  (a tool refusing is a skill failure, not a crash)
            return {"stop": "skill_error", "skill": skill["id"], "error": f"{name}: {exc}"}
        if name == "shake_check" and not out.get("passed"):
            return {"stop": "skill_error", "skill": skill["id"], "error": "shake_check failed"}
    return {"stop": "skill_done", "skill": skill["id"], "error": None}


DISTILL_MESSAGE = """The repair worked (task done). Turn it into a reusable recovery skill for this failure type: \
{failure}. Reply with only one ```json block: {{"trigger": "{failure}", "kind": "program", "steps": [["tool", {{kwargs}}], ...], \
"note": "<when it applies, one sentence>"}}. Use only these tools: {tools}. Keep only the calls that were needed \
(drop failed attempts, show and check); keep a nudge only if it should hold for every episode of this type. \
Tool calls you made, in order: {trace}"""


REVISE_MESSAGE = """A recovery skill for failure type {failure} was verified on {n} fresh failure states and recovered {k}.
It was: {skill}
Failures (seed: what went wrong, final status):
{failures}
Write a revised skill as Python code over the same api that checks results and retries where it helps (each of
skill_pick, skill_place, vla_pick, vla_place at most twice; every tool returns the status dict; skill_pick sets
holding_mug only when the mug rose 2 cm). End with the mug placed and api.pour() called. Reply with only one ```json
block: {{"trigger": "{failure}", "kind": "code", "code": "<python>", "note": "<one sentence>"}}."""


def failure_summary(episodes: list[dict]) -> str:
    lines = []
    for e in episodes:
        if e["success"]:
            continue
        r = e["checks"]["repair"]
        f = r["final"]
        lines.append(f"  {e['seed']}: {r.get('error')}; mug_placed={f['mug_placed']} mug_dz_cm={f['mug_dz_cm']} "
                     f"mug_tilt_deg={f['mug_tilt_deg']} holding_mug={f['holding_mug']}")
    return "\n".join(lines)
