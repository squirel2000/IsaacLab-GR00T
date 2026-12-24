from dataclasses import dataclass, asdict, field
from typing import Any

class Model:
    def to_dict(self) -> dict:
        return asdict(self)

@dataclass
class Capabilities(Model):
    edit: bool = False
    check: bool = False
    results: bool = False
    launch: bool = False
    stop: bool = False
    live: bool = False
    readiness: bool = False
    episodes: bool = False

@dataclass
class StageDef(Model):
    id: str
    title: str
    gate: str
    artifact: str
    short_title: str | None = None
    group: str | None = None

@dataclass
class StageState(Model):
    stage_id: str
    status: str
    summary: Any
    evidence: list[dict] = field(default_factory=list)

@dataclass
class ReadinessItem(Model):
    level: str
    path: str
    message: str
    why: str
    action: str

@dataclass
class ReadinessSection(Model):
    id: str
    title: str
    required: int
    confirm: int
    items: list[ReadinessItem]

@dataclass
class Readiness(Model):
    ready: bool
    required: int
    confirm: int
    sections: list[ReadinessSection]

@dataclass
class TaskSummary(Model):
    id: str
    title: str
    kind: str
    current_stage: str
    status: str

@dataclass
class DocumentRef(Model):
    id: str
    title: str
    path: str
    format: str
    stage_id: str
    check: bool
    shared: bool = False

@dataclass
class CheckReport(Model):
    ok: bool
    errors: list[str] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)
    questions: list[str] = field(default_factory=list)

@dataclass
class ResultRow(Model):
    id: str
    label: str
    split: str
    seeds: Any
    k: int
    n: int
    wilson_lb: float | None
    dr: Any
    passed: bool | None
    gate: Any
    source: str

@dataclass
class RunInfo(Model):
    id: str
    task_id: str
    stage_id: str
    state: str
    done: int
    total: int
    started_at: str
    ended_at: str | None
    label: str

@dataclass
class RunEvent(Model):
    seq: int
    run_id: str
    t: str
    kind: str
    message: str
    data: dict

@dataclass
class Proposal(Model):
    id: str
    task: str
    doc_id: str
    path: str
    base_sha256: str | None
    new_text: str
    diff: str
    author: str
    note: str
    created_at: str
    status: str
    check_preview: dict
    rejected_by: str | None = None
    rejection_reason: str | None = None
    creation_stage: str | None = None
    annotation_version: int | None = None

@dataclass
class EpisodeSummary(Model):
    id: str
    index: int
    label: str
    task: str
    seed: int | None
    frames: int
    fps: float
    success: bool | None
    attempts: Any
    tags: list[str]
    task_short: str | None = None

@dataclass
class Episode(Model):
    summary: EpisodeSummary
    cameras: list[dict]
    signals: dict
    tiers: list[dict]
    events: list[dict]
    meta: dict

@dataclass
class AnalysisView(Model):
    stage_id: str
    title: Any
    summary: Any
    items: list[dict]
    selected: str | None
    blocks: list[dict]

    def to_dict(self):
        import math
        from pathlib import PurePosixPath

        required = {
            "text": ("text",), "kv": ("rows",), "table": ("columns", "rows"),
            "image": ("media_id", "caption", "tag", "status"),
            "graph": ("nodes", "edges"), "distribution": ("rows", "unit", "threshold"),
            "motion_path": ("points", "reference_lines"), "checklist": ("items",),
            "flow": ("steps",),
            "matrix": ("columns", "rows"), "items": ("items",),
            "signatures": ("groups",), "trace": ("entries", "steps"),
            "intervals": ("rows",), "axes": ("rows",),
            "drawing": ("unit", "axes", "bounds", "shapes", "scale_bar"),
            "ranges": ("rows", "unit"), "timeline": ("unit", "end", "lanes", "reference_lines"),
            "media_cards": ("cards",), "check": ("check_id", "state", "readout", "method", "pass_if", "threshold_to_confirm", "learned_from"),
        }
        def clean(value):
            if isinstance(value, float) and not math.isfinite(value):
                return None
            if isinstance(value, dict):
                return {key: clean(v) for key, v in value.items()}
            if isinstance(value, list):
                return [clean(v) for v in value]
            return value

        result = clean(asdict(self))
        for block in result["blocks"]:
            kind = block.get("type")
            if kind not in required or any(k not in block for k in required[kind]):
                raise ValueError(f"Invalid analysis block: {kind}")
            if not block.get("id") or "title" not in block:
                raise ValueError("Analysis block requires id and title")
            block.setdefault("note", "")
            block.setdefault("audience", "all")
            if block["audience"] not in ("all", "auditor"):
                raise ValueError("Invalid analysis audience")
            if not block.get("source") and not block.get("status") in ("not_run", "no_data"):
                raise ValueError("Analysis block requires a source or no-data status")
            for source in block.setdefault("source", []):
                path = PurePosixPath(source["file"])
                if path.is_absolute() or ".." in path.parts:
                    raise ValueError("Analysis source must be repository-relative")
            for key in ("rows", "columns", "nodes", "edges", "points", "items", "reference_lines", "groups", "entries"):
                if key in block and not isinstance(block[key], list):
                    raise ValueError(f"Invalid {kind}.{key}")
            if kind == "flow" and not isinstance(block["steps"], list):
                raise ValueError("Invalid flow.steps")
            nested = {
                "matrix": {"rows": ("label", "cells", "note")},
                "items": {"items": ("title", "text", "status", "tag", "author", "media_ids", "source")},
                "signatures": {"groups": ("title", "seeds", "root", "count", "selected")},
                "trace": {"entries": ("node", "outcome", "failed")},
                "intervals": {"rows": ("label", "seeds", "k", "n", "lower", "upper", "gate")},
                "axes": {"rows": ("label", "effect", "p", "terciles", "significant")},
                "kv": {"rows": ("label", "value")},
                "table": {"columns": ("label", "numeric"), "rows": ("values",)},
                "graph": {"nodes": ("id", "label", "role", "components", "outcomes", "detail"),
                          "edges": ("src", "on", "dst")},
                "distribution": {"rows": ("label", "values")},
                "motion_path": {"points": ("label", "detail", "height_m")},
                "checklist": {"items": ("label", "state", "note")},
                "flow": {"steps": ("label", "detail")},
            }
            for field, keys in nested.get(kind, {}).items():
                for entry in block[field]:
                    if not isinstance(entry, dict) or any(k not in entry for k in keys):
                        raise ValueError(f"Invalid {kind}.{field} entry")
            if kind == "image" and block.get("overlay") is not None:
                validate_overlay(block["overlay"], "image.overlay")
            def count_pair(row):
                return (type(row.get("k")) is int and type(row.get("n")) is int
                        and 0 <= row["k"] <= row["n"])

            if kind in ("drawing", "ranges", "timeline", "media_cards", "check"):
                validate_setup_block(block)
            if kind == "matrix":
                for row in block["rows"]:
                    if not isinstance(row["cells"], list) or len(row["cells"]) != len(block["columns"]) or any(
                            not isinstance(c, dict) or not count_pair(c) or
                            c.get("state") not in ("ok", "mid", "bad", "not_run", "passed", "failed", "open") for c in row["cells"]):
                        raise ValueError("Invalid matrix.cells")
            if kind == "items" and any(i["author"] not in ("human", "agent", "not_recorded") or
                                      not isinstance(i["media_ids"], list) or not isinstance(i["source"], list) for i in block["items"]):
                raise ValueError("Invalid items entry")
            if kind == "signatures" and any(not isinstance(g["seeds"], list) or g["count"] != len(g["seeds"])
                    or type(g["selected"]) is not bool or any(not isinstance(seed, dict) or "seed" not in seed
                    or type(seed.get("success")) is not bool for seed in g["seeds"]) for g in block["groups"]):
                raise ValueError("Invalid signatures group")
            if kind == "trace" and (type(block["steps"]) is not int or block["steps"] < 0 or
                    any(type(e["failed"]) is not bool for e in block["entries"])):
                raise ValueError("Invalid trace")
            def rate(v):
                return type(v) in (float, int) and 0 <= v <= 1
            if kind == "intervals" and any(not count_pair(r) or not rate(r["lower"]) or not rate(r["upper"])
                    or r["lower"] > r["upper"] or (r["gate"] is not None and not rate(r["gate"])) for r in block["rows"]):
                raise ValueError("Invalid intervals row")
            if kind == "axes" and any(type(r["effect"]) not in (float, int) or not -1 <= r["effect"] <= 1
                    or not rate(r["p"]) or not isinstance(r["terciles"], list) or len(r["terciles"]) != 3
                    or type(r["significant"]) is not bool for r in block["rows"]):
                raise ValueError("Invalid axes row")
            if kind == "graph" and any(n["role"] not in ("normal", "recovery", "end", "start") for n in block["nodes"]):
                raise ValueError("Invalid graph node role")
            if kind == "checklist" and any(i["state"] not in ("passed", "failed", "open", "not_run") for i in block["items"]):
                raise ValueError("Invalid checklist state")
            if kind == "distribution":
                threshold = block["threshold"]
                if not isinstance(threshold, dict) or not all(k in threshold for k in ("value", "label", "direction")):
                    raise ValueError("Invalid distribution threshold")
                for row in block["rows"]:
                    if not isinstance(row["values"], list) or any(
                            not isinstance(v, dict) or not all(k in v for k in ("id", "value", "highlight"))
                            for v in row["values"]):
                        raise ValueError("Invalid distribution values")
        return result


def validate_overlay(overlay, field):
    """Outlines and labels drawn over an image, in pixels of that image."""

    def require(condition, name):
        if not condition:
            raise ValueError(f"Invalid {field}{name}")

    def numbers(v, n):
        return isinstance(v, list) and len(v) == n and all(type(x) in (int, float) for x in v)

    require(isinstance(overlay, dict), "")
    size, crop = overlay.get("size"), overlay.get("crop")
    require(numbers(size, 2) and min(size) > 0, ".size")
    require(crop is None or numbers(crop, 4) and min(crop[:2]) >= 0 and min(crop[2:]) > 0
            and crop[0] + crop[2] <= size[0] and crop[1] + crop[3] <= size[1], ".crop")
    for key in ("layers", "shapes", "labels"):
        require(isinstance(overlay.get(key), list) and all(isinstance(v, dict) for v in overlay[key]), "." + key)
    require(all(isinstance(v.get("id"), str) and v.get("label") and v.get("tone") in
                ("overlay1", "overlay2", "overlay3", "overlay4") for v in overlay["layers"]), ".layers")
    layers = {v["id"] for v in overlay["layers"]}
    for shape in overlay["shapes"]:
        require(shape.get("layer") in layers, ".shapes.layer")
        require(shape.get("style") in ("solid", "dashed", "open"), ".shapes.style")
        require(isinstance(shape.get("points"), list) and len(shape["points"]) > 1 and
                all(numbers(p, 2) for p in shape["points"]), ".shapes.points")
    for text in overlay["labels"]:
        require(text.get("layer") in layers and bool(text.get("text")) and numbers(text.get("at"), 2), ".labels")


def validate_setup_block(block):
    """Validate the geometry and nested fields of setup figures."""
    kind = block["type"]

    def require(condition, field):
        if not condition:
            raise ValueError(f"Invalid {kind}.{field}")

    def number(v):
        return type(v) in (int, float)

    tones = ("neutral", "accent", "info", "warning", "pass", "fail", "phase1", "phase2", "phase3", "phase4", "phase5")

    def pair(v):
        return isinstance(v, list) and len(v) == 2 and all(number(n) for n in v)

    def interval(v):
        return pair(v) and v[0] <= v[1]

    def entries(obj, field, keys):
        values = obj.get(field)
        require(isinstance(values, list), field)
        for v in values:
            require(isinstance(v, dict) and all(k in v for k in keys), field)
        return values

    if "group" in block:
        require(isinstance(block["group"], str), "group")
    if kind in ("drawing", "ranges", "timeline"):
        require(isinstance(block["unit"], str), "unit")
    if kind == "drawing":
        bounds = block["bounds"]
        require(isinstance(bounds, list) and len(bounds) == 2 and all(interval(v) and v[0] < v[1] for v in bounds), "bounds")
        require(isinstance(block["axes"], list) and len(block["axes"]) == 2 and all(isinstance(v,str) for v in block["axes"]), "axes")
        require(block["scale_bar"] is None or number(block["scale_bar"]) and block["scale_bar"] > 0, "scale_bar")
        for shape in entries(block, "shapes", ("kind", "tone", "points")):
            counts = {"rect": 2, "polygon": 3, "line": 2, "points": 0, "marker": 1, "label": 1}
            points = shape["points"]
            require(shape["kind"] in counts and isinstance(points, list) and
                    len(points) >= counts[shape["kind"]] and all(pair(p) for p in points), "shapes.points")
            require(shape["tone"] in tones, "shapes.tone")
            if shape["kind"] in ("rect", "label", "marker"):
                require(len(points) == counts[shape["kind"]], "shapes.points")
    elif kind == "ranges":
        for row in entries(block, "rows", ("group", "label", "lower", "upper", "used_lower", "used_upper", "near")):
            require(interval([row["lower"], row["upper"]]), "rows.limits")
            used = [row["used_lower"], row["used_upper"]]
            require(used == [None, None] or interval(used), "rows.used")
            require(isinstance(row["near"], list) and all(v in ("lower", "upper") for v in row["near"]), "rows.near")
    elif kind == "timeline":
        require(number(block["end"]) and block["end"] > 0, "end")
        for lane in entries(block, "lanes", ("label", "segments", "points", "markers")):
            for segment in entries(lane, "segments", ("start", "end", "label", "tone")):
                require(interval([segment["start"], segment["end"]]) and 0 <= segment["start"] <= segment["end"] <= block["end"] and segment["tone"] in tones, "segments")
            for field in ("points", "markers"):
                for point in entries(lane, field, ("time", "label", "tone")):
                    require(number(point["time"]) and 0 <= point["time"] <= block["end"] and point["tone"] in tones, field)
        for ref in entries(block, "reference_lines", ("time", "label")):
            require(number(ref["time"]) and 0 <= ref["time"] <= block["end"], "reference_lines")
    elif kind == "media_cards":
        for card in entries(block, "cards", ("title", "media_id", "tag", "caption", "rows", "lines", "state")):
            require(card["media_id"] is None or isinstance(card["media_id"], str), "cards.media_id")
            require(card["state"] in ("available", "no_data", "not_run"), "cards.state")
            entries(card, "rows", ("label", "value"))
            require(isinstance(card["lines"], list), "cards.lines")
            if card.get("overlay") is not None:
                validate_overlay(card["overlay"], "media_cards.cards.overlay")
    elif kind == "check":
        require(block["state"] in ("not_run", "passed", "failed", "n/a"), "state")
        require(isinstance(block["check_id"],str) and bool(block["check_id"]), "check_id")
        readout = block["readout"]
        require(isinstance(readout, dict) and "text" in readout and readout.get("tone") in ("info", "warning"), "readout")
        require(type(block["threshold_to_confirm"]) is bool, "threshold_to_confirm")


@dataclass
class AnnotationSource(Model):
    """Adapter payload for the signal-derived demonstration and metric catalogue."""
    demo: dict
    signals: list[dict]
    phases: list[dict]
    anchors: list[dict]
    metrics: list[dict]
    claims: list[dict]
    objects: list
    effectors: list
    sources: list
    missing: list
    durations: dict = field(default_factory=dict)
