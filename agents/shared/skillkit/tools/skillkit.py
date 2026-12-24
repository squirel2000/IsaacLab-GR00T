#!/usr/bin/env python3
"""skillkit: scaffold a task folder and check its Task Card against its Sensor Manifest.

    python agents/shared/skillkit/tools/skillkit.py new <agent_dir> <task_id> --verb pour
    python agents/shared/skillkit/tools/skillkit.py check <task_dir> [--json]

`check` exits 1 when there are errors. Open questions (src: suggested / prior, conf: low) are listed for the
human; they are not errors. Rules come from agents/shared/skillkit/references/lifecycle.md (S0).
"""
from __future__ import annotations

import argparse
import json
import math
import re
import shutil
import sys
from pathlib import Path

import yaml

# The C parser reads the documents about ten times faster.
LOADER = getattr(yaml, "CSafeLoader", yaml.SafeLoader)


def safe_load(text):
    return yaml.load(text, Loader=LOADER)


KIT = Path(__file__).resolve().parents[1]
SRC = {"demo_video", "demo_glove", "demo_tracker", "demo_depth", "robot_traj", "script", "spec",
       "measured", "prior", "suggested", "human"}
CONF = {"high", "med", "low"}
CONTACT = {"none", "approach", "contact", "sliding", "insertion", "release"}
DEPLOY_FIDELITY = {"F2", "F3"}
PLACEHOLDER = re.compile(r"<[^<>\s][^<>]*>")


def wilson_lower(k: int, n: int, z: float = 1.96) -> float:
    if n == 0:
        return 0.0
    p = k / n
    den = 1 + z * z / n
    centre = p + z * z / (2 * n)
    half = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n))
    return (centre - half) / den


def min_trials_all_success(target: float) -> int:
    n = 1
    while wilson_lower(n, n) < target and n < 10000:
        n += 1
    return n


class Report:
    def __init__(self) -> None:
        self.errors: list[str] = []
        self.warnings: list[str] = []
        self.questions: list[str] = []

    def err(self, path: str, msg: str) -> None:
        self.errors.append(f"{path}: {msg}")

    def warn(self, path: str, msg: str) -> None:
        self.warnings.append(f"{path}: {msg}")


def walk(node, path, rep: Report) -> None:
    """Provenance checks on every {v, src, ...} mapping; placeholder detection on strings."""
    if isinstance(node, dict):
        if "v" in node or ("src" in node and "param" in node):
            src = node.get("src")
            if src is None:
                rep.err(path, "value without src")
            elif not isinstance(src, str) or src not in SRC:
                rep.err(path, f"unknown src '{src}'")
            conf = node.get("conf")
            if conf is not None and (not isinstance(conf, str) or conf not in CONF):
                rep.err(path, f"unknown conf '{conf}'")
            if "v" in node and node.get("v") is None:
                rep.err(path, "empty value (write a suggested value with a reason instead of null)")
            if src in ("suggested", "prior") or conf == "low":
                shown = node.get("v", node.get("range"))
                label = f"{path} ({node['param']})" if "param" in node else path
                rep.questions.append(f"{label} = {shown!r} [{src}, {conf}] {node.get('ev', '')}".rstrip())
            if src not in ("suggested", "human", None) and not str(node.get("ev", "")).strip():
                rep.err(path, f"src '{src}' needs evidence in ev")
        for k, v in node.items():
            walk(v, f"{path}.{k}", rep)
    elif isinstance(node, list):
        for i, v in enumerate(node):
            walk(v, f"{path}[{i}]", rep)
    elif isinstance(node, str) and PLACEHOLDER.search(node):
        rep.err(path, f"unfilled template placeholder: {node!r}")


def manifest_index(man: dict, rep: Report) -> dict:
    idx = {}
    for i, ch in enumerate(man.get("channels") or []):
        p = f"manifest.channels[{i}]"
        cid = ch.get("id")
        if not cid:
            rep.err(p, "channel without id")
            continue
        fid = ch.get("fidelity")
        if fid not in {"F0", "F1", "F2", "F3"}:
            rep.err(p, f"{cid}: fidelity must be F0..F3")
        if ch.get("deploy_allowed") and (not ch.get("real") or fid not in DEPLOY_FIDELITY):
            rep.err(p, f"{cid}: deploy_allowed needs real: true and fidelity F2/F3 (has real={ch.get('real')}, {fid})")
        if fid in DEPLOY_FIDELITY and not (ch.get("noise") or {}).get("source"):
            rep.err(p, f"{cid}: {fid} needs a noise model source")
        if ch.get("status") == "proposed":
            rep.warn(p, f"{cid}: proposed by an agent; a human must confirm the row")
        idx[cid] = ch
    return idx


def resolve(signal: str, idx: dict):
    if signal in idx:
        return idx[signal], None
    head, _, derived = signal.rpartition(".")
    if head in idx:
        names = {d.get("name") for d in idx[head].get("derived") or []}
        return idx[head], (derived if derived in names else f"?{derived}")
    return None, None


def check_obs(signal: str, path: str, idx: dict, rep: Report) -> None:
    ch, derived = resolve(signal, idx)
    if ch is None:
        rep.err(path, f"'{signal}' is not in the Sensor Manifest -> add a row (human) or write an exit")
        return
    if derived and derived.startswith("?"):
        rep.err(path, f"'{signal}': channel has no derived quantity '{derived[1:]}'")
    if not ch.get("deploy_allowed"):
        rep.err(path, f"'{signal}' is not deploy-allowed ({ch.get('fidelity')}) -> SensorRequest or Infeasible, "
                      "never a simulator-only workaround")


VISIBILITY_WHEN = ("phase_start", "whole_phase")
VISIBILITY_VIEW = ("full", "partial")


def check_visibility(rule, path, signal, idx, rep):
    """Optional rule of a camera observation: when it must be in view, how much of it, and on which cameras."""
    if not isinstance(rule, dict):
        rep.err(path, "expected a mapping")
        return
    for key in rule:
        if key not in ("when", "view", "any_of", "src", "conf", "ev"):
            rep.err(f"{path}.{key}", "unknown field; use when, view, any_of")
    if rule.get("when") not in VISIBILITY_WHEN:
        rep.err(f"{path}.when", f"must be one of {list(VISIBILITY_WHEN)}")
    if rule.get("view") not in VISIBILITY_VIEW:
        rep.err(f"{path}.view", f"must be one of {list(VISIBILITY_VIEW)}")
    if "any_of" not in rule:
        return
    channels = rule["any_of"]
    if not isinstance(channels, list) or not channels or not all(isinstance(c, str) for c in channels):
        rep.err(f"{path}.any_of", "expected a list of camera channel ids")
        return
    if signal.split(".")[0] not in channels:
        rep.err(f"{path}.any_of", f"must include the channel of '{signal}'")
    for channel in channels:
        if channel not in idx:
            rep.err(f"{path}.any_of", f"'{channel}' is not in the Sensor Manifest")
        elif not idx[channel].get("embodiment_cameras"):
            rep.err(f"{path}.any_of", f"'{channel}' is not a camera channel")
        elif not idx[channel].get("deploy_allowed"):
            rep.warn(f"{path}.any_of", f"'{channel}' is not deploy-allowed yet: it may count for visibility, "
                                       "but no deployed skill may read it")


def document_shapes(card, man, task_dir):
    """Report malformed containers before traversing user documents."""
    rep = Report()

    def mapping(value, path, fields):
        if not isinstance(value, dict):
            rep.err(path, "expected a mapping")
            return
        for key, shape in fields.items():
            if key in value and (value[key] is not None or key in ("phases", "steps", "channels", "arms", "cameras")):
                validate(value[key], f"{path}.{key}", shape)

    def validate(value, path, shape):
        if isinstance(shape, dict):
            mapping(value, path, shape)
        elif isinstance(shape, list):
            if not isinstance(value, list):
                rep.err(path, "expected a list")
            else:
                for i, entry in enumerate(value):
                    validate(entry, f"{path}[{i}]", shape[0])
        elif not isinstance(value, shape):
            rep.err(path, "expected " + (" or ".join(t.__name__ for t in shape) if isinstance(shape, tuple) else shape.__name__))

    mapping(card, "card", {
        "task": {"objects": [dict], "embodiment": str, "id": str},
        "phases": [{"id": str, "contact": str, "steps": [{"id": str, "effector": str, "action": str, "object": str, "end": dict}],
                    "required_obs": [{"signal": str}], "start": dict, "end": dict}],
        "success": {"deploy_signals": [str]}, "dr": {"items": [dict]},
        "admission": {"target_success": (int, float), "trials": int}, "open_questions": [str], "signoff": dict,
    })
    mapping(man, "manifest", {"channels": [{"id": str, "fidelity": str,
                                             "noise": dict, "derived": [{"name": str}],
                                             "real": bool, "deploy_allowed": bool, "native": str,
                                             "model": str, "depth": dict, "status": str}]})
    def provenance(node, path):
        if isinstance(node, dict):
            if "v" in node or ("src" in node and "param" in node):
                for key in ("src", "conf"):
                    if node.get(key) is not None and not isinstance(node[key], str):
                        rep.err(f"{path}.{key}", "expected str")
            for key, value in node.items():
                provenance(value, f"{path}.{key}")
        elif isinstance(node, list):
            for i, value in enumerate(node):
                provenance(value, f"{path}[{i}]")

    provenance(card, "card")
    provenance(man, "manifest")
    task = card.get("task") if isinstance(card, dict) else None
    relative = task.get("embodiment") if isinstance(task, dict) else None
    root = repo_root(task_dir.resolve() / "task_card.yaml")
    if root and isinstance(relative, str):
        path = (root / relative).resolve()
        if path.is_relative_to(root) and path.is_file():
            try:
                embodiment = safe_load(path.read_text())
                mapping(embodiment, "embodiment", {"usd": {"path": str}, "urdf": {"path": str},
                                                    "arms": [{"side": str, "joint_limits_rad": list, "vel_limits": list}],
                                                    "cameras": [{"id": str}]})
            except yaml.YAMLError:
                rep.err("embodiment", "invalid YAML")
    return rep


def check(task_dir: Path) -> Report:
    rep = Report()
    card_p, man_p = task_dir / "task_card.yaml", task_dir / "sensor_manifest.yaml"
    for p in (card_p, man_p):
        if not p.exists():
            rep.err(str(p), "missing")
    if rep.errors:
        return rep
    try:
        card = safe_load(card_p.read_text())
        man = safe_load(man_p.read_text())
    except yaml.YAMLError as e:
        rep.err(str(task_dir), f"YAML parse error: {e}")
        return rep
    shapes = document_shapes(card, man, task_dir)
    if shapes.errors:
        return shapes
    walk(card, "card", rep)
    walk(man, "manifest", rep)
    idx = manifest_index(man, rep)

    for key in ("schema", "status", "task", "demo", "phases", "success", "dr", "admission", "exits"):
        if key not in card:
            rep.err("card", f"missing section '{key}'")

    ids = set()
    for i, ph in enumerate(card.get("phases") or []):
        p = f"card.phases[{i}]"
        pid = ph.get("id")
        if not pid or pid in ids:
            rep.err(p, f"phase id missing or duplicated: {pid!r}")
        ids.add(pid)
        for b in ("start", "end"):
            node = ph.get(b)
            if not isinstance(node, dict) or "v" not in node:
                rep.err(f"{p}.{b}", "boundary needs {v, src, conf, ev}")
            elif not str(node.get("ev", "")).strip():
                rep.err(f"{p}.{b}", "boundary needs evidence (file + time/frame, or the reason for a suggestion)")
        if "steps" in ph:
            steps = ph["steps"]
            if not isinstance(steps, list):
                rep.err(f"{p}.steps", "steps must be a list of mappings")
            else:
                for j, step in enumerate(steps):
                    if not isinstance(step, dict):
                        rep.err(f"{p}.steps[{j}]", "step must be a mapping")
        if ph.get("contact") not in CONTACT:
            rep.err(p, f"contact must be one of {sorted(CONTACT)}")
        obs = ph.get("required_obs") or []
        if not obs:
            rep.err(p, "no required_obs: the phase end cannot be detected")
        for j, o in enumerate(obs):
            check_obs(str(o.get("signal")), f"{p}.required_obs[{j}]", idx, rep)
            if not o.get("need"):
                rep.err(f"{p}.required_obs[{j}]", "state the accuracy needed (need)")
            if "visibility" in o:
                check_visibility(o["visibility"], f"{p}.required_obs[{j}].visibility", str(o.get("signal")), idx, rep)
        for k in ("post", "timeout_s"):
            if k not in ph:
                rep.err(p, f"missing {k}")
    if "transfer" in card:
        check_transfer(card["transfer"], ids, rep)
    if not ids:
        rep.err("card.phases", "no phases")

    suc = card.get("success") or {}
    if "deploy_predicate" not in suc:
        rep.err("card.success", "missing deploy_predicate")
    if not suc.get("grader_predicate"):
        rep.err("card.success", "missing grader_predicate (simulator truth, scoring only)")
    for j, s in enumerate(suc.get("deploy_signals") or []):
        check_obs(str(s), f"card.success.deploy_signals[{j}]", idx, rep)
    if not suc.get("deploy_signals"):
        rep.warn("card.success", "list deploy_signals so the predicate's inputs can be checked")

    dr = card.get("dr") or {}
    items = dr.get("items") or []
    if not items:
        rep.err("card.dr", "no DR items")
    if items and not any(it.get("perturbs_pose") for it in items):
        rep.err("card.dr", "no DR item perturbs a pose: the pick / place cannot be tested")
    for j, it in enumerate(items):
        for k in ("param", "range"):
            if not it.get(k):
                rep.err(f"card.dr.items[{j}]", f"missing {k}")
        if "src" not in it:
            rep.err(f"card.dr.items[{j}]", "missing src")
    if "not_randomized" not in dr:
        rep.err("card.dr", "missing not_randomized (state what is deliberately fixed)")

    adm = card.get("admission") or {}
    tgt, n = adm.get("target_success"), adm.get("trials")
    if isinstance(n, int) and n < 1:
        rep.err("card.admission.trials", "expected positive trial count")
    elif isinstance(tgt, (int, float)) and isinstance(n, int):
        lb = wilson_lower(n, n)
        if lb < tgt:
            rep.warn("card.admission", f"even {n}/{n} gives Wilson lower bound {lb:.3f} < {tgt}; "
                                       f"need >= {min_trials_all_success(tgt)} trials with no failure")
    if adm.get("seeds") != "fresh" or adm.get("dr") not in (True, "on"):
        rep.err("card.admission", "admission must use fresh seeds with DR on")

    for q in card.get("open_questions") or []:
        rep.questions.append(f"card.open_questions: {q}")
    if card.get("status") == "signed" and not (card.get("signoff") or {}).get("by"):
        rep.err("card.signoff", "status signed without signoff.by")
    return rep


def readiness(task_dir: Path) -> dict:
    """Describe intake gaps independently of the structural checker."""
    card, manifest = None, None
    parse_errors = []
    for name in ("task_card", "sensor_manifest"):
        try:
            data = safe_load((task_dir / (name + ".yaml")).read_text())
            if name == "task_card":
                card = data
            else:
                manifest = data
        except (OSError, yaml.YAMLError) as exc:
            parse_errors.append((name, str(exc)))
    sections = {sid: {"id": sid, "title": sid.title(), "required": 0,
                      "confirm": 0, "items": []}
                for sid in ("robot", "sensors", "objects", "flow", "phases",
                            "success", "budget", "questions", "other")}

    def add(section, level, path, message, why, action="answer"):
        row = sections[section]
        row[level] += 1
        row["items"].append(dict(level=level, path=path, message=message,
                                 why=why, action=action))

    def questions(section, node, path, why):
        report = Report()
        walk(node, path, report)
        for question in report.questions:
            add(section, "confirm", question.split(" = ", 1)[0].split(" (", 1)[0],
                question, why, "accept_or_change")

    shapes = document_shapes(card, manifest, task_dir)
    for file, error in parse_errors:
        shapes.err(file, error)
    if shapes.errors:
        for problem in shapes.errors:
            path, message = problem.split(": ", 1)
            section = "phases" if path.startswith("card.phases") else "sensors" if path.startswith("manifest") else "robot" if path.startswith("embodiment") else "other"
            add(section, "required", path, message, "S0 needs well-formed documents.")
        return dict(ready=False, required=len(shapes.errors), confirm=0, sections=list(sections.values()))
    task = card.get("task") or {}
    root = repo_root(task_dir.resolve() / "task_card.yaml")
    relative = task.get("embodiment")
    embodiment = None
    if root and isinstance(relative, str) and not Path(relative).is_absolute():
        path = (root / relative).resolve()
        if path.is_relative_to(root) and path.is_file():
            try:
                embodiment = safe_load(path.read_text())
            except (OSError, yaml.YAMLError):
                pass
    if not isinstance(embodiment, dict):
        add("robot", "required", "card.task.embodiment", "Embodiment card missing",
            "S4 needs a robot model for reach checks.")
    else:
        if not any((embodiment.get(key) or {}).get("path") for key in ("usd", "urdf")):
            add("robot", "required", "embodiment.usd.path", "USD or URDF required",
                "S4 needs robot geometry for reach checks.", "read_from_usd")
        for i, arm in enumerate(embodiment.get("arms") or []):
            for key, level, why in (
                ("joint_limits_rad", "required", "S4 reach and pose checks need limits."),
                ("vel_limits", "confirm", "S4 needs velocity limits for motion checks.")):
                if arm.get(key) is None:
                    add("robot", level, f"embodiment.arms[{i}].{key}",
                        f"{arm.get('side', i)}: {key} missing", why, "read_from_usd")
        for i, camera in enumerate(embodiment.get("cameras") or []):
            for key, why in (
                ("intrinsics", "S2 needs intrinsics to reconstruct perceived poses."),
                ("extrinsic", "S2 needs extrinsics because perceived poses are in the camera frame until extrinsics are known.")):
                if camera.get(key) is None:
                    add("robot", "required", f"embodiment.cameras[{i}].{key}",
                        f"{camera.get('id', i)}: {key} missing", why)
    for i, channel in enumerate(manifest.get("channels") or []):
        path = f"manifest.channels[{i}]"
        if not isinstance(channel, dict):
            add("sensors", "required", path, "Channel must be a mapping",
                "S1 needs complete sensor declarations to verify the stream.")
            continue
        cid = channel.get("id", i)
        native = str(channel.get("native", ""))
        camera = re.search(r"rgb|depth|camera|image|stereo|video", native, re.I)
        # Explicit null fields on non-camera rows are allowed by the manifest.
        non_camera = re.search(r"joint|encoder|force|torque|imu|state|proprio", native, re.I)
        if channel.get("real") and (camera or ("depth" in channel and not non_camera)
                                    or channel.get("depth") is not None):
            if not nonempty_text(channel.get("model")):
                add("sensors", "required", f"{path}.model", f"{cid}: model missing",
                    "S1 needs the real sensor specification to verify the stream.")
            depth = channel.get("depth")
            valid_depth = isinstance(depth, dict) and type(depth.get("has")) is bool
            if valid_depth and depth["has"]:
                ranges = depth.get("range_m")
                valid_depth = (isinstance(ranges, list) and len(ranges) == 2
                               and all(type(n) in (int, float) and math.isfinite(n) for n in ranges)
                               and 0 <= ranges[0] < ranges[1])
            if not valid_depth:
                add("sensors", "required", f"{path}.depth", f"{cid}: depth missing or incomplete",
                    "S1 needs the real sensor specification to verify the stream.")
        if channel.get("status") == "proposed":
            add("sensors", "confirm", f"{path}.status", f"{cid}: proposed channel",
                "S1 needs confirmed sensor declarations.", "accept_or_change")

    if not task.get("objects"):
        add("objects", "required", "card.task.objects", "Describe at least one object",
            "S2 needs objects for grounding.")
    questions("objects", task.get("objects"), "card.task.objects",
              "S2 needs reliable object descriptions for grounding.")
    ids = set()
    for i, phase in enumerate(card.get("phases") or []):
        path = f"card.phases[{i}]"
        if not isinstance(phase, dict):
            add("phases", "required", path, "Phase must be a mapping",
                "S3 needs complete phases to compose the graph.")
            continue
        pid = phase.get("id")
        for key in ("id", "start", "end", "post"):
            if (not phase.get(key) or (key == "id" and pid in ids)
                    or (isinstance(phase.get(key), dict) and not phase[key].get("v"))):
                add("flow", "required", f"{path}.{key}", f"Missing or duplicate {key}",
                    "S3 needs unique phases and their transition conditions.")
        ids.add(pid)
        steps = phase.get("steps")
        if not isinstance(steps, list) or not steps:
            add("phases", "required", f"{path}.steps", "Describe the phase steps",
                "S3 needs the effector, action and object for each step.")
        for j, step in enumerate(steps if isinstance(steps, list) else []):
            if not isinstance(step, dict):
                add("phases", "required", f"{path}.steps[{j}]", "Step must be a mapping",
                    "S3 needs the effector, action and object for each step.")
                continue
            for key in ("effector", "action", "object", "end"):
                if (key != "end" and not nonempty_text(step.get(key))) or (
                        key == "end" and (not isinstance(step.get(key), dict) or not step[key].get("v"))):
                    add("phases", "required", f"{path}.steps[{j}].{key}", f"Missing {key}",
                        "S3 needs complete steps to compose the graph.")
        questions("phases", phase, path, "S3 needs confirmed phase and step conditions.")
    for section, keys, why in (
        ("success", ("success", "dr", "fidelity_tiers", "admission"),
         "S7 needs confirmed success and admission criteria."),
        ("budget", ("budget", "exits"), "S6 needs confirmed budgets and exit criteria.")):
        for key in keys:
            questions(section, card.get(key), f"card.{key}", why)
    for i, question in enumerate(card.get("open_questions") or []):
        add("questions", "confirm", f"card.open_questions[{i}]", str(question),
            "S1 needs outstanding intake assumptions resolved.")
    covered = {item["message"] for row in sections.values() for item in row["items"]}
    for question in check(task_dir).questions:
        if question in covered or question.startswith("card.open_questions: "):
            continue
        add("other", "confirm", question.split(" = ", 1)[0].split(" (", 1)[0],
            question, "S1 needs outstanding assumptions resolved.", "accept_or_change")
    required = sum(row["required"] for row in sections.values())
    confirm = sum(row["confirm"] for row in sections.values())
    return dict(ready=not (required or confirm), required=required,
                confirm=confirm, sections=list(sections.values()))


def cmd_ready(args):
    folder = Path(args.task_dir)
    report = check(folder)
    if report.errors:
        return print_report(report, args.json)
    result = readiness(folder)
    if args.json:
        print(json.dumps(result, ensure_ascii=False, indent=2))
    else:
        print(f"Required: {result['required']}; to confirm: {result['confirm']}")
        for section in result["sections"]:
            print(section["title"])
            for item in section["items"]:
                print(f"  {item['level']}: {item['path']}: {item['message']}")
    return 0 if result["ready"] else 3


def nonempty_text(value):
    return isinstance(value, str) and bool(value.strip())


def check_transfer(transfer, ids, rep):
    path = "card.transfer"
    if not isinstance(transfer, dict):
        rep.err(path, "must be a mapping")
        return
    source = transfer.get("from")
    if not isinstance(source, dict) or not nonempty_text(source.get("skill")) or not nonempty_text(source.get("version")):
        rep.err(path, "from needs skill and version")
    if not nonempty_text(transfer.get("to_env")):
        rep.err(path, "missing to_env")
    check_applicability(transfer.get("applicability"), path, rep)
    check_phases(transfer.get("phases"), path, rep, ids)


def check_applicability(applicability, path, rep):
    if not isinstance(applicability, list):
        rep.err(path, "applicability must be a list")
    else:
        for row in applicability:
            if not isinstance(row, dict) or not nonempty_text(row.get("id")) or not nonempty_text(row.get("ev")):
                rep.err(path, "applicability item needs id and ev")
                continue
            verdict = row.get("verdict")
            if verdict not in ("met", "unmet", "uncertain"):
                rep.err(path, f"invalid verdict for {row['id']}")
            elif verdict == "unmet" and not nonempty_text(row.get("replacement")):
                rep.err(path, f"unmet {row['id']} needs replacement")
            elif verdict == "uncertain":
                rep.questions.append(f"{path}: uncertain applicability {row['id']}: {row['ev']}")


def check_phases(phases, path, rep, ids=None):
    if not isinstance(phases, list):
        rep.err(path, "phases must be a list")
        return
    seen = set()
    for row in phases:
        if not isinstance(row, dict) or not isinstance(row.get("id"), str):
            rep.err(path, "phase needs id")
            continue
        pid = row["id"]
        if ids is not None and (pid in seen or pid not in ids):
            rep.err(path, f"duplicate or unknown phase {pid}")
        seen.add(pid)
        if row.get("decision") not in ("reuse", "adapt", "reimplement") or not nonempty_text(row.get("why")):
            rep.err(path, f"phase {pid} needs valid decision and why")
    if ids is not None:
        for pid in sorted(p for p in ids - seen if isinstance(p, str)):
            rep.err(path, f"missing phase {pid}")


def repo_root(path):
    return next((parent for parent in path.resolve().parents
                 if (parent / "workspace.yaml").is_file()), None)


def load_document(path, schema, keys, rep):
    try:
        data = safe_load(path.read_text())
    except (OSError, yaml.YAMLError) as e:
        rep.err(str(path), str(e))
        return None
    if not isinstance(data, dict):
        rep.err(str(path), "must be a mapping")
        return None
    if data.get("schema") != schema:
        rep.err(str(path), f"schema must be {schema}")
    for key in keys:
        if key not in data:
            rep.err(str(path), f"missing {key}")
    return data


def check_env(path: Path) -> Report:
    rep = Report()
    data = load_document(path, "skillkit/env_interface@1",
                         ("id", "status", "embodiment", "platform", "interface", "conventions",
                          "limits", "failure_behavior", "sim_only", "evidence"), rep)
    if data is None:
        return rep
    label = str(path)
    if data.get("status") not in ("proposed", "confirmed"):
        rep.err(label, "status must be proposed or confirmed")
    root = repo_root(path)
    embodiment = data.get("embodiment")
    if not root or not isinstance(embodiment, str) or not (root / embodiment).is_file():
        rep.err(label, "embodiment path does not exist relative to repo root")
    if "interface" in data:
        interface = data["interface"]
        if not isinstance(interface, list) or not interface:
            rep.err(label, "interface must be a non-empty list")
        else:
            for row in interface:
                if not isinstance(row, dict) or not nonempty_text(row.get("name")) or not nonempty_text(row.get("returns")):
                    rep.err(label, "interface item needs name and returns")
    if "limits" in data:
        limits = data["limits"]
        if not isinstance(limits, dict):
            rep.err(label, "limits must be a mapping")
        else:
            for key in ("workspace", "tcp_speed_mps", "joint_vel_rad_s", "grip_force_n"):
                if key not in limits:
                    rep.err(label, f"missing limit {key}")
            for key, value in limits.items():
                if not isinstance(value, dict) or "v" not in value:
                    rep.err(label, f"limit {key} needs v")
                elif value["v"] is None:
                    rep.warn(label, f"limit {key} not set")
    if "sim_only" in data:
        if not isinstance(data["sim_only"], list):
            rep.err(label, "sim_only must be a list")
        elif not data["sim_only"]:
            rep.warn(label, "sim_only is empty")
    return rep


def check_record(path: Path) -> Report:
    rep = Report()
    data = load_document(path, "skillkit/reproduction_record@1",
                         ("skill", "version", "verb", "env", "date", "transfer_of", "applicability",
                          "phases", "changes", "cost", "outcome", "new_failure_codes", "evidence"), rep)
    if data is None:
        return rep
    label = str(path)
    for key in ("skill", "version", "verb", "env"):
        if key in data and (not isinstance(data[key], str) or not data[key].strip()):
            rep.err(label, f"{key} must be a non-empty string")
    if "applicability" in data:
        check_applicability(data["applicability"], label, rep)
    if "phases" in data:
        check_phases(data["phases"], label, rep)
    outcome = data.get("outcome")
    if not isinstance(outcome, dict):
        rep.err(label, "outcome must be a mapping")
    else:
        if "seeds" not in outcome:
            rep.err(label, "outcome missing seeds")
        success = re.fullmatch(r"(\d+)/(\d+)", str(outcome.get("success")))
        if not success or int(success[1]) > int(success[2]):
            rep.err(label, "outcome.success must be k/n with 0 <= k <= n")
        else:
            lb = outcome.get("wilson_lb")
            expected = wilson_lower(int(success[1]), int(success[2]))
            if not isinstance(lb, (int, float)) or not math.isfinite(lb) or abs(lb - expected) > 0.005:
                rep.err(label, f"outcome.wilson_lb must match {expected:.3f}")
        if outcome.get("split") not in ("dev", "admission"):
            rep.err(label, "outcome.split must be dev or admission")
        if outcome.get("dr") not in (True, "on"):
            rep.err(label, "outcome.dr must be on")
    cost = data.get("cost")
    if not isinstance(cost, dict):
        rep.err(label, "cost must be a mapping")
    else:
        for key in ("agent_wall_h", "tokens_m", "sim_gpu_h", "rounds"):
            if key not in cost:
                rep.err(label, f"missing cost {key}")
            elif cost[key] is None:
                rep.warn(label, f"cost not recorded: {key}")
            elif not isinstance(cost[key], (int, float)) or isinstance(cost[key], bool):
                rep.err(label, f"cost {key} must be a number or null")
    codes = data.get("new_failure_codes")
    if not isinstance(codes, list):
        rep.err(label, "new_failure_codes must be a list")
    elif codes:
        root = repo_root(path)
        verb = data.get("verb")
        known = set()
        if root and isinstance(verb, str):
            taxonomy = root / "agents/shared/commons/failures" / f"{verb}.yaml"
            if taxonomy.is_file():
                try:
                    rows = (safe_load(taxonomy.read_text()) or {}).get("codes")
                    known = {row["code"] for row in rows}
                except (yaml.YAMLError, AttributeError, KeyError, TypeError):
                    rep.err(label, f"failure taxonomy {taxonomy} is malformed (need codes: [{{code: ...}}])")
                    return rep
        for code in codes:
            if not isinstance(code, str) or code not in known:
                rep.err(label, f"unknown failure code {code}")
    return rep


def cmd_check(args) -> int:
    rep = check(Path(args.task_dir))
    return print_report(rep, args.json)


def print_report(rep, as_json) -> int:
    if as_json:
        print(json.dumps(rep.__dict__, ensure_ascii=False, indent=2))
    else:
        for title, items in (("ERRORS", rep.errors), ("WARNINGS", rep.warnings),
                             ("OPEN QUESTIONS (human)", rep.questions)):
            print(f"{title}: {len(items)}")
            for it in items:
                print(f"  - {it}")
    return 1 if rep.errors else 0


def cmd_new(args) -> int:
    dst = Path(args.agent_dir) / "tasks" / args.task_id
    if dst.exists():
        print(f"{dst} exists; refusing to overwrite", file=sys.stderr)
        return 1
    for sub in ("exits", "bindings", "policies", "sim", "references"):
        (dst / sub).mkdir(parents=True)
    card = (KIT / "templates/task_card.yaml").read_text()
    card = card.replace("<robot>-<hand>-<verb>-<object>", args.task_id)
    card = card.replace("<pour | insert | pick_place | pack | ...>", args.verb)
    (dst / "task_card.yaml").write_text(card)
    man = (KIT / "templates/sensor_manifest.yaml").read_text().replace("<task id>", args.task_id)
    (dst / "sensor_manifest.yaml").write_text(man)
    (dst / "SKILL.md").write_text(
        f"---\nname: {args.task_id}\ndescription: Task entry for {args.task_id}. Read task_card.yaml first; "
        "procedure in agents/shared/skillkit/SKILL.md.\nmetadata:\n  contract: \"task_card.yaml\"\n---\n\n"
        f"# {args.task_id}\n\n## When to use\n\n## Preconditions\n\n## Flow\n\n## Completion evidence\n\n"
        "## On failure\n\n## Report\n")
    (dst / "safety.md").write_text(f"# Safety: {args.task_id}\n\nForce, speed and workspace limits; stop conditions.\n")
    (dst / "references/lessons.md").write_text("# Lessons\n\nWhat the code now does, or why it was not changed.\n")
    (dst / "sim/variants.yaml").write_text("screening: {gym_id: null, obs: state}\nconfirmation: {gym_id: null, obs: deploy}\n"
                                           "seeds: {dev: null, admission: null}\n")
    print(f"created {dst}\nnext: fill task_card.yaml from the demo, then: skillkit.py check {dst}")
    return 0


PREFLIGHT_SCHEMA = "skillkit/s1_preflight@1"
PREFLIGHT_IDS = ("predicate_liveness", "camera_consistency", "dr_coverage",
                 "reset_distribution", "time_scale", "visibility", "physics_vs_spec", "conventions")
# The lifecycle leaves the limits of these open; a person states them as numbers.
PREFLIGHT_LIMITS = ("camera_consistency", "reset_distribution", "time_scale", "visibility")


class PreflightError(ValueError):
    def __init__(self, file, path, message):
        self.file, self.path, self.message = str(file), path, message
        super().__init__(f"{file} > {path}: {message} (422)")


def preflight_load(path):
    try:
        data = safe_load(path.read_text())
    except (OSError, UnicodeError, yaml.YAMLError) as exc:
        raise PreflightError(path, "$", str(exc)) from exc
    if not isinstance(data, dict):
        raise PreflightError(path, "$", "expected mapping")
    return data


def preflight_init(folder, environment=None):
    import hashlib
    root = repo_root(folder / "task_card.yaml")
    if root is None:
        raise PreflightError(folder, "$", "workspace.yaml not found")
    sources = {}
    def load(path):
        if not path.resolve().is_relative_to(root):
            raise PreflightError(path, "$", "source escapes workspace")
        data = preflight_load(path)
        label = str(path.resolve().relative_to(root))
        sources[label] = hashlib.sha256(path.read_bytes()).hexdigest()
        return label, data

    card = load(folder / "task_card.yaml")
    manifest = load(folder / "sensor_manifest.yaml")
    shape = document_shapes(card[1], manifest[1], folder)
    if shape.errors:
        field, message = shape.errors[0].split(": ", 1)
        prefix, _, key = field.partition(".")
        file = {"manifest": manifest[0], "card": card[0],
                "embodiment": card[1].get("task", {}).get("embodiment", card[0])}.get(prefix, card[0])
        raise PreflightError(file, key or "$", message)
    task = card[1].get("task")
    if not isinstance(task, dict) or not nonempty_text(task.get("id")) or not nonempty_text(task.get("embodiment")):
        raise PreflightError(card[0], "task", "expected task id and embodiment")
    commons = root / preflight_load(root / "workspace.yaml")["commons"]
    embodiment_path = (root / task["embodiment"]).resolve()
    if not embodiment_path.is_relative_to((commons / "embodiments").resolve()):
        raise PreflightError(card[0], "task.embodiment", "expected commons embodiment path")
    embodiment = load(embodiment_path)
    if environment is None:
        matches = [p for p in sorted((commons / "environments").glob("*.yaml"))
                   if preflight_load(p).get("embodiment") == task["embodiment"]]
        if len(matches) != 1:
            raise PreflightError(card[0], "task.embodiment", "expected one matching environment")
        environment = matches[0]
    env = load(Path(environment))
    if env[1].get("embodiment") != task["embodiment"]:
        raise PreflightError(env[0], "embodiment", "environment does not match task embodiment")
    definitions = {
        "predicate_liveness": ("Predicate liveness", "Each predicate becomes true at the right time"),
        "camera_consistency": ("Camera consistency", "Configured and rendered calibration agree within confirmed tolerances"),
        "dr_coverage": ("DR coverage", "Every DR item sampled and script constants cover its range"),
        "reset_distribution": ("Reset distribution", "Reset tilt and contact within confirmed limits"),
        "time_scale": ("Time scale", "Episode length >= summed phase timeouts × confirmed safety factor"),
        "visibility": ("Visibility", "Target pixels and occlusion within confirmed limits per phase and camera"),
        "physics_vs_spec": ("Physics vs spec", "Contact parameters and forces agree with engineering spec; friction fixed"),
        "conventions": ("Conventions", "Frame, quaternion and hand-axis unit tests pass"),
    }
    lifecycle = "references/lifecycle.md"
    titles = {title for title, _ in definitions.values()}
    rows = {}
    in_s1 = False
    for line in (KIT / lifecycle).read_text().splitlines():
        if line.startswith("## "):
            in_s1 = line.startswith("## S1 ")
        if not in_s1 or not line.startswith("| "):
            continue
        cells = [cell.strip() for cell in line.split("|")[1:-1]]
        if cells[0] not in titles:
            continue
        title = cells[0]
        if title in rows:
            raise PreflightError(lifecycle, "S1", f"duplicate check title: {title}")
        if len(cells) != 3:
            raise PreflightError(lifecycle, "S1", f"invalid check row: {title}")
        rows[title] = cells[1:]
    missing = titles - rows.keys()
    if missing:
        raise PreflightError(lifecycle, "S1", "missing check titles: " + ", ".join(sorted(missing)))
    checks = []
    for sid in PREFLIGHT_IDS:
        title, criterion = definitions[sid]
        method, lesson = rows[title]
        suggested = sid in PREFLIGHT_LIMITS
        checks.append(dict(id=sid, title=title, learned_from=lesson, inputs=[], method=method,
                           pass_if=dict(v=criterion, src="suggested" if suggested else "spec",
                                        conf="low" if suggested else "high",
                                        ev="Lifecycle S1 leaves numeric thresholds unspecified; confirm them." if suggested else "references/lifecycle.md S1"),
                           result=dict(v=None, evidence=None, run=None), status="todo"))

    def add(index, name, source, path, need=None, transform=None, ask=None):
        file, value = source
        parent = {}
        keypath = ""
        for key in path:
            parent = value
            keypath += f"[{key}]" if isinstance(key, int) else ("." if keypath else "") + key
            value = value.get(key) if isinstance(value, dict) else value[key] if isinstance(value, list) and isinstance(key, int) and key < len(value) else None
        provenance = value if isinstance(value, dict) and ("v" in value or "src" in value) else parent if isinstance(parent, dict) else {}
        if isinstance(value, dict) and "v" in value:
            value = value["v"]
            keypath += ".v"
        if transform:
            value = transform(value)
        if value is None:
            item = dict(name=name, v=None, need=need or checks[index]["method"], ask=ask or f"What is {name}?")
        else:
            item = dict(name=name, v=value, **{"from": dict(file=file, path=keypath)},
                        src=provenance.get("src"), conf=provenance.get("conf"), ev=provenance.get("ev"))
            if transform:
                item["ev"] = "Sum of phases[].timeout_s.v from the cited key."
                components = [row.get("timeout_s") for row in source[1]["phases"]]
                metadata = [component if isinstance(component, dict) else {} for component in components]
                srcs = {component.get("src") for component in metadata}
                item["src"] = "suggested" if "suggested" in srcs else next(iter(srcs)) if len(srcs) == 1 else None
                confidences = [component.get("conf") for component in metadata]
                order = (None, "low", "med", "high")
                for i, level in enumerate(confidences):
                    if level not in order:
                        raise PreflightError(file, f"phases[{i}].timeout_s.conf", "expected low, med or high")
                item["conf"] = min(confidences, key=order.index)
                item["ev"] += " Component sources: " + ", ".join(sorted(str(src) for src in srcs)) + "."
        checks[index]["inputs"].append(item)

    phases = card[1].get("phases") or []
    channels = manifest[1].get("channels") or []
    cameras = embodiment[1].get("cameras") or []
    camera_ids = {camera.get("id") for camera in cameras}
    camera_channels = set()
    linked_cameras = set()
    unbound_channels = []
    for j, channel in enumerate(channels):
        cid = channel["id"]
        links = channel.get("embodiment_cameras")
        if not links and not re.search(r"rgb|depth|camera|image|stereo|video",
                                      str(channel.get("native", "")), re.I):
            continue
        camera_channels.add(cid)
        if links is not None and (not isinstance(links, list) or
                                  any(not isinstance(link, str) or link not in camera_ids for link in links)):
            raise PreflightError(manifest[0], f"channels[{j}].embodiment_cameras",
                                 "expected a list of embodiment camera ids")
        if not links:
            unbound_channels.append(cid)
            checks[1]["inputs"].append(dict(
                name=f"{cid} embodiment_cameras", v=None,
                need="S1 needs the camera binding to identify which intrinsics and extrinsic calibration to verify.",
                ask=f"Which embodiment camera(s) does {cid} come from? Give a list of camera ids."))
            for key, need in (
                ("intrinsics", "The calibration target comparison needs the configured camera intrinsics."),
                ("extrinsic", "The calibration target comparison needs the camera pose relative to its mount.")):
                checks[1]["inputs"].append(dict(
                    name=f"{cid} {key}", v=None, need=need,
                    ask=f"What are the calibrated {key} for {cid}? Give values for each bound camera id."))
        else:
            linked_cameras.update(links)
            add(1, f"{cid} embodiment_cameras", manifest, ["channels", j, "embodiment_cameras"])
        for key, need, question in (
            ("model", "The device model determines the calibration and sensor noise specifications.",
             f"Which camera model supplies {cid}?"),
            ("depth", "Visibility and calibration checks need to know whether depth is available and its usable range.",
             f"Does {cid} provide depth, and if so what is its usable range?")):
            add(1, f"{cid} {key}", manifest, ["channels", j, key], need, ask=question)
    for i, camera in enumerate(cameras):
        cid = camera.get("id")
        if not nonempty_text(cid):
            raise PreflightError(embodiment[0], f"cameras[{i}].id", "expected camera id")
        if cid not in linked_cameras:
            add(1, cid, embodiment, ["cameras", i])
            if not unbound_channels:
                checks[1]["inputs"][-1].update(status="n/a", reason="not linked to a channel used by this task")
            continue
        for key, need, question in (
            ("resolution", "Render calibration must use the configured pixel dimensions.", "What are the image width and height in pixels"),
            ("intrinsics", "The calibration target comparison needs the configured camera intrinsics.", "What are the calibrated intrinsics"),
            ("extrinsic", "The calibration target comparison needs the camera pose relative to its mount.", "What is the calibrated extrinsic transform"),
            ("mount", "The frame test needs the camera mounting frame.", "Which frame is the camera mounted to")):
            add(1, f"{cid} {key}", embodiment, ["cameras", i, key], need, ask=f"{question} for {cid}?")
    for p in sorted((commons / "sensors").glob("*.yaml")):
        data = preflight_load(p)
        for i, row in enumerate(data.get("rows") or []):
            if not isinstance(row, dict) or not nonempty_text(row.get("id")):
                raise PreflightError(p, f"rows[{i}].id", "expected sensor row id")
            channel = row["id"].split(".")[0]
            if any(ch.get("id") in (channel, row["id"]) for ch in channels):
                add(1 if channel in camera_channels else 4, row["id"] + " sensor row", load(p), ["rows", i])
    for i, phase in enumerate(phases):
        pid = phase.get("id")
        if not nonempty_text(pid):
            raise PreflightError(card[0], f"phases[{i}].id", "expected phase id")
        add(0, pid + " post", card, ["phases", i, "post"])
        add(4, pid + " timeout_s", card, ["phases", i, "timeout_s"])
        for j, obs in enumerate(phase.get("required_obs") or []):
            if not nonempty_text(obs.get("signal")):
                raise PreflightError(card[0], f"phases[{i}].required_obs[{j}].signal", "expected signal")
            if obs["signal"].split(".")[0] in camera_channels:
                add(5, pid + " " + obs["signal"], card, ["phases", i, "required_obs", j])
        if phase.get("contact") not in (None, "none"):
            add(6, pid + " contact", card, ["phases", i, "contact"])
    for key in ("deploy_predicate", "grader_predicate"):
        add(0, key, card, ["success", key])
    for i, item in enumerate((card[1].get("dr") or {}).get("items") or []):
        for key in ("param", "range", "perturbs_pose"):
            add(2, f"{item.get('param', i)} {key}", card, ["dr", "items", i, key])
    add(2, "not_randomized", card, ["dr", "not_randomized"])
    add(3, "objects", card, ["task", "objects"])
    effectors = [str(step.get("effector", "")) for phase in phases for step in phase.get("steps") or []]
    for i, hand in enumerate(embodiment[1].get("hands") or []):
        if not isinstance(hand, dict) or not nonempty_text(hand.get("side")):
            raise PreflightError(embodiment[0], f"hands[{i}].side", "expected hand side")
        side = hand["side"]
        if any(re.search(rf"\b(?:{re.escape(side)}|{re.escape(side[0])}|both|bimanual)\b", effector, re.I)
               for effector in effectors):
            add(3, f"{side} hand rest notes", embodiment, ["hands", i, "note"],
                "Reset checks need the initial joint pose to reproduce object tilt and contact.",
                ask=f"What is the {side} hand rest pose, including any required joint offsets?")
    def total(rows):
        values = [row["timeout_s"].get("v") if isinstance(row.get("timeout_s"), dict) else row.get("timeout_s") for row in rows or []]
        return sum(values) if values and all(type(v) in (int, float) for v in values) else None
    add(4, "summed phase timeouts (s)", card, ["phases"], transform=total)
    for key in ("sim_rate_hz", "policy_rate_hz", "real_rate_hz"):
        add(4, key, embodiment, ["control", key])
    add(4, "episode length (episode_length_s)", env, ["episode_length_s"],
        "the env card has no episode length; S1 compares it with the summed timeouts",
        ask="What is the configured environment episode length in seconds?")
    contact_objects = {step.get("object") for phase in phases if phase.get("contact") not in (None, "none")
                       for step in phase.get("steps") or [] if isinstance(step.get("object"), str)}
    for i, obj in enumerate(task.get("objects") or []):
        if obj.get("id") not in contact_objects:
            continue
        for key in ("size_mm", "mass_kg"):
            if not nonempty_text(obj.get("id")):
                raise PreflightError(card[0], f"task.objects[{i}].id", "expected object id")
            add(6, f"{obj['id']} {key}", card, ["task", "objects", i, key],
                "Contact checks need object dimensions to compare clearance." if key == "size_mm" else
                "Contact checks need object mass to compare simulated forces with engineering specifications.",
                ask=f"What are the dimensions of {obj['id']} in mm?" if key == "size_mm" else
                f"What is the measured mass of {obj['id']} in kg?")
    fixed = (card[1].get("dr") or {}).get("not_randomized") or []
    friction = next((i for i, rule in enumerate(fixed) if isinstance(rule, str) and "friction" in rule.lower()), None)
    add(6, "friction rule", card, ["dr", "not_randomized", friction] if friction is not None else ["dr", "missing_friction_rule"])
    for key in ("quaternion_order", "world_frame", "hand_axes"):
        add(7, key, embodiment, ["conventions", key],
            "The frame unit tests need the embodiment's coordinate conventions.",
            ask="What are the palm normal and finger direction for the hand axes (hand_axes)?" if key == "hand_axes"
            else f"What is the embodiment convention for {key}?")
    for key in ("quaternion_order", "world_frame"):
        add(7, "environment " + key, env, ["conventions", key])
    if "hand_axes" in (env[1].get("conventions") or {}):
        add(7, "environment hand_axes", env, ["conventions", "hand_axes"])
    return dict(schema=PREFLIGHT_SCHEMA, task=task["id"],
                generated_from=[dict(file=file, sha256=digest) for file, digest in sources.items()],
                status="draft", checks=checks)


def preflight_text(folder, environment=None):
    return yaml.safe_dump(preflight_init(folder, environment), sort_keys=False, allow_unicode=True)


def preflight_refresh(folder, environment=None):
    """Rebuild the inputs from S0 and commons.

    Returns the document, the ids of the outdated checks and the human answers that no longer fit.
    A human answer stays until S0 states a value that is not a suggestion, and so does every
    threshold that is not a suggestion. A check whose inputs, method or threshold changed goes back
    to todo, because its recorded result was measured on the old ones.
    """
    old = preflight_load(folder / "s1_preflight.yaml")
    check_preflight(folder / "s1_preflight.yaml", old)
    new = preflight_init(folder, environment)
    stored = {check["id"]: check for check in old["checks"]}
    changed, replaced = [], []
    for check in new["checks"]:
        before = stored[check["id"]]
        answers = {item["name"]: item for item in before["inputs"] if item.get("src") == "human" and "from" not in item}
        open_item = lambda item: item["v"] is None or item.get("src") == "suggested" or item.get("conf") == "low"
        check["inputs"] = [answers.pop(item["name"], item) if open_item(item) else item for item in check["inputs"]]
        values = {item["name"]: item["v"] for item in check["inputs"]}
        replaced += [f"{name} = {item['v']}" for name, item in answers.items() if values.get(name) != item["v"]]
        if before["pass_if"]["src"] != "suggested":
            check["pass_if"] = before["pass_if"]
        if any(check[key] != before[key] for key in ("inputs", "method", "pass_if")):
            changed.append(check["id"])
            continue
        check.update({key: before[key] for key in ("result", "status", "reason") if key in before})
    return new, changed, replaced


def check_preflight(path, data=None):
    if data is None:
        data = preflight_load(path)
    def require(condition, field, message):
        if not condition:
            raise PreflightError(path, field, message)
    require(isinstance(data, dict), "$", "expected mapping")
    require(data.get("schema") == PREFLIGHT_SCHEMA, "schema", f"expected {PREFLIGHT_SCHEMA}")
    require(nonempty_text(data.get("task")), "task", "expected task id")
    require(data.get("status") in ("draft", "ready", "passed"), "status", "invalid status")
    require(isinstance(data.get("generated_from"), list), "generated_from", "expected list")
    for i, source in enumerate(data["generated_from"]):
        require(isinstance(source, dict) and nonempty_text(source.get("file")) and
                isinstance(source.get("sha256"), str) and re.fullmatch("[0-9a-f]{64}", source["sha256"]),
                f"generated_from[{i}]", "expected file and SHA-256")
    checks = data.get("checks")
    require(isinstance(checks, list), "checks", "expected list")
    sections, ids = [], []
    counts = dict(todo=0, passed=0, fail=0, na=0)
    for i, check in enumerate(checks):
        field = f"checks[{i}]"
        require(isinstance(check, dict), field, "expected mapping")
        sid = check.get("id")
        require(sid in PREFLIGHT_IDS and sid not in ids, field+".id", "unknown or duplicate check id")
        ids.append(sid)
        for key in ("title", "learned_from", "method"):
            require(nonempty_text(check.get(key)), field+"."+key, "expected text")
        status = check.get("status")
        require(status in ("todo", "pass", "fail", "n/a"), field+".status", "invalid check status")
        counts[{"pass":"passed", "n/a":"na"}.get(status,status)] += 1
        result = check.get("result")
        require(isinstance(result, dict) and all(k in result for k in ("v", "evidence", "run")),
                field+".result", "expected v, evidence and run")
        require(status != "n/a" or nonempty_text(check.get("reason")), field+".reason", "n/a needs a reason")
        require(status not in ("pass", "n/a") or nonempty_text(result["evidence"]),
                field+".result.evidence", "pass or n/a needs evidence")
        require(isinstance(check.get("inputs"), list), field+".inputs", "expected list")
        items = []
        # A binding supplied in preflight identifies the camera(s) for the
        # channel's outstanding calibration questions, without regeneration.
        bindings = {}
        if sid == "camera_consistency":
            for item in check["inputs"]:
                if isinstance(item, dict) and isinstance(item.get("name"), str) and item["name"].endswith(" embodiment_cameras"):
                    if isinstance(item.get("v"), list) and all(isinstance(v, str) for v in item["v"]):
                        bindings[item["name"].removesuffix(" embodiment_cameras")] = item["v"]
        for j, item in enumerate(check["inputs"]):
            ip = f"{field}.inputs[{j}]"
            require(isinstance(item, dict) and nonempty_text(item.get("name")) and "v" in item, ip, "expected named input with v")
            if item["v"] is None:
                require(nonempty_text(item.get("need")) and nonempty_text(item.get("ask")), ip, "gap needs need and ask")
                question = item["ask"]
                channel, _, key = item["name"].rpartition(" ")
                if key in ("intrinsics", "extrinsic") and bindings.get(channel):
                    cameras = ", ".join(f"{camera} {key}" for camera in bindings[channel])
                    question = f"{question} ({cameras})"
                items.append(dict(level="required", path=ip, message=question, why=item["need"], action="answer"))
            else:
                has_source = (isinstance(item.get("from"), dict) and nonempty_text(item["from"].get("file"))
                              and nonempty_text(item["from"].get("path")))
                require(has_source or item.get("src") == "human",
                        ip+".from", "expected source file and path or human answer")
                if not has_source:
                    require(nonempty_text(item.get("ev")), ip+".ev", "human answer needs evidence")
        threshold = check.get("pass_if")
        require(isinstance(threshold, dict) and all(k in threshold for k in ("v", "src", "conf", "ev")) and threshold["v"] is not None,
                field+".pass_if", "expected threshold and provenance")
        require(isinstance(threshold["src"], str) and threshold["src"] in SRC and
                isinstance(threshold["conf"], str) and threshold["conf"] in CONF and nonempty_text(threshold["ev"]),
                field+".pass_if", "invalid threshold provenance")
        vague = sid in PREFLIGHT_LIMITS and not re.search(r"\d", str(threshold["v"]))
        if threshold["src"] == "suggested" or vague:
            items.append(dict(level="confirm", path=field+".pass_if", message=str(threshold["v"]), 
                              why=str(threshold["ev"]) if threshold["src"] == "suggested" else "State the limit as a number.",
                              action="accept_or_change"))
        sections.append(dict(id=sid, title=check["title"], required=sum(x["level"]=="required" for x in items),
                             confirm=sum(x["level"]=="confirm" for x in items), items=items, status=status, check=check))
    require(set(ids) == set(PREFLIGHT_IDS), "checks", "missing lifecycle check ids")
    required = sum(s["required"] for s in sections)
    confirm = sum(s["confirm"] for s in sections)
    return dict(ready=not (required or confirm or counts["todo"] or counts["fail"]),
                required=required, confirm=confirm, sections=sections, **counts)


def cmd_preflight_init(args):
    folder = Path(args.task_dir)
    out = Path(args.out) if args.out else folder / "s1_preflight.yaml"
    try:
        if args.refresh:
            data, changed, replaced = preflight_refresh(folder)
            out.write_text(yaml.safe_dump(data, sort_keys=False, allow_unicode=True))
            print("Updated checks: " + (", ".join(changed) or "none"))
            if replaced:
                print("Replaced human answers: " + "; ".join(replaced))
            return 0
        if out.exists() and not args.force:
            raise PreflightError(out, "$", "refusing to overwrite without --force")
        out.write_text(preflight_text(folder))
    except PreflightError as exc:
        print(str(exc), file=sys.stderr)
        return 1
    except (OSError, KeyError, TypeError, ValueError, AttributeError) as exc:
        print(str(PreflightError(folder, "generated_from", str(exc))), file=sys.stderr)
        return 1
    return 0


def cmd_check_preflight(args):
    try:
        path = Path(args.file)
        data = check_preflight(path)
        data["stale"] = preflight_refresh(path.parent)[1] if path.name == "s1_preflight.yaml" and (path.parent / "task_card.yaml").exists() else []
        data["ready"] = data["ready"] and not data["stale"]
    except PreflightError as exc:
        print(str(exc), file=sys.stderr)
        return 1
    except (OSError, KeyError, TypeError, ValueError, AttributeError) as exc:
        print(str(PreflightError(path.parent, "generated_from", f"cannot rebuild the inputs: {type(exc).__name__}: {exc}")), file=sys.stderr)
        return 1
    if args.json:
        print(json.dumps(data, ensure_ascii=False, indent=2))
    else:
        print(f"Required: {data['required']}; confirm: {data['confirm']}; todo: {data['todo']}; pass: {data['passed']}; fail: {data['fail']}")
        if data["stale"]:
            print("Inputs changed since this file was generated: " + ", ".join(data["stale"]) + " (preflight-init --refresh)")
        for section in data["sections"]:
            for item in section["items"]:
                print(f"{args.file} > {item['path']}: {item['message']} ({item['level']})")
    return 0 if data["ready"] else 3


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    a = sub.add_parser("new")
    a.add_argument("agent_dir")
    a.add_argument("task_id")
    a.add_argument("--verb", required=True)
    a.set_defaults(fn=cmd_new)
    c = sub.add_parser("check")
    c.add_argument("task_dir")
    c.add_argument("--json", action="store_true")
    c.set_defaults(fn=cmd_check)
    c = sub.add_parser("ready")
    c.add_argument("task_dir")
    c.add_argument("--json", action="store_true")
    c.set_defaults(fn=cmd_ready)
    for name, checker in (("check-env", check_env), ("check-record", check_record)):
        c = sub.add_parser(name)
        c.add_argument("file")
        c.add_argument("--json", action="store_true")
        c.set_defaults(fn=lambda args, checker=checker: print_report(checker(Path(args.file)), args.json))
    c = sub.add_parser("preflight-init")
    c.add_argument("task_dir")
    c.add_argument("--out")
    c.add_argument("--force", action="store_true")
    c.add_argument("--refresh", action="store_true", help="update the inputs from S0; keep human answers and thresholds")
    c.set_defaults(fn=cmd_preflight_init)
    c = sub.add_parser("check-preflight")
    c.add_argument("file")
    c.add_argument("--json", action="store_true")
    c.set_defaults(fn=cmd_check_preflight)
    args = ap.parse_args()
    return args.fn(args)


if __name__ == "__main__":
    sys.exit(main())
