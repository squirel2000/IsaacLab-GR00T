"""Read-only analysis of registry and offline evidence."""
import ast
from collections import Counter
from collections.abc import Mapping
import json
import math
import re
from pathlib import Path

from ..yamledit import safe_load
from ..adapter import InvalidDocument, NotSupported
from ..model import AnalysisView
from .packing_overlays import Overlays


def label(en, zh):
    return dict(en=en, zh=zh)


def block(id, type, title, source, **fields):
    return dict(id=id, type=type, title=title, source=source, **fields)


def rows(mapping):
    return [dict(label=k, value=v) for k, v in mapping.items()]


def table(id, title, source, columns, values, **fields):
    return block(id, "table", title, source,
                 columns=[dict(label=c, numeric=False) for c in columns],
                 rows=[dict(values=v) for v in values], **fields)


class PackingAnalysis:
    def __init__(self, adapter, task):
        self.a = adapter
        self.root = adapter.ws.root
        self.agent = adapter.ws.resolve("openarm_agentbot")
        adapter.stages(task)
        self.task = task
        options = adapter.config.get("analysis", {})
        if not isinstance(options, Mapping):
            raise InvalidDocument("studio config", "analysis", "Expected mapping")
        self.options = options.get(task, {})
        if not isinstance(self.options, Mapping):
            raise InvalidDocument("studio config", f"analysis.{task}", "Expected mapping")
        self.current_file = adapter.registry
        default = task == adapter.episode_task
        self.graph = self.path("graph", adapter.registry.parent / "graph_collect_packing_v2.json" if default else None)
        self.round = self.path("round", self.agent / "var/runs/packing/m3_skills/pouch_rounds/analysis.json" if default else None)
        self.overlays = Overlays(self, self.path("overlays", self.agent / "var/runs" / task / "overlays/overlays.json" if default else None))
        base = self.agent / "var/runs/packing"
        checks = self.options.get("checks", [
            base / "m2_sim_prior/failure_analysis", base / "m2_sim_prior/pick_tolerance",
            base / "m3_skills/pouch_rounds"] if default else [])
        self.check_dirs = [self.resolve_path("checks", v) for v in (checks if isinstance(checks, list) else [checks]) if v is not None]
        self.checks = self.check_dirs[0] if self.check_dirs else None
        recorded = self.options.get("recorded_names", {})
        if not isinstance(recorded, Mapping) or any(not isinstance(k,str) or not isinstance(v,str) for k,v in recorded.items()):
            raise InvalidDocument("studio config", "recorded_names", "Expected mapping of strings")
        self.recorded_names = {"hold_check": "hold", **recorded}
        late = self.options.get("rounds")
        if late is not None and (not isinstance(late, list) or any(not isinstance(v, str) for v in late)):
            raise InvalidDocument("studio config", "rounds", "Expected list of path strings")
        runs = self.options.get("admission_runs", {})
        if not isinstance(runs, Mapping) or any(not isinstance(k, str) or not isinstance(v, str) for k, v in runs.items()):
            raise InvalidDocument("studio config", "admission_runs", "Expected mapping of run names to path strings")

    def path(self, key, default):
        value = self.options.get(key, default)
        if value is None:
            return None
        return self.resolve_path(key, value)

    def resolve_path(self, key, value):
        if not isinstance(value, (str, Path)):
            raise InvalidDocument("studio config", key, "Expected path string")
        path = self.root / value
        if not path.is_relative_to(self.root) or ".." in path.relative_to(self.root).parts:
            raise InvalidDocument("studio config", key, "Expected repository-relative path")
        return path

    def source(self, file, path="$"):
        return [dict(file=str(file.relative_to(self.root)), path=path)]

    def read(self, file):
        self.current_file = file
        try:
            data = json.loads(file.read_text())
            if not isinstance(data, dict):
                raise ValueError("Expected mapping")
            return data
        except (OSError, ValueError) as exc:
            raise InvalidDocument(self.source(file)[0]["file"], "$", str(exc)) from exc

    def view(self, stage, title, items, item, blocks, summary=""):
        return AnalysisView(stage, title, summary, items, item, blocks)

    def empty(self, stage, title, item, message):
        if item is not None:
            raise KeyError(item)
        return self.view(stage, title, [], None, [
            block("missing", "text", title, [], text=message, status="not_run")], message)

    def select(self, items, item, default=None):
        selected = item if item is not None else default or items[0]["id"]
        if selected not in [i["id"] for i in items]:
            raise KeyError(selected)
        return selected

    def frame(self, node):
        if not self.a.episode_runs.is_dir():
            return None
        pattern = f"*_{self.recorded_names.get(node, node)}.npz"
        for folder in sorted(self.a.episode_runs.glob("*_cam")):
            match = next(iter(sorted(folder.glob(pattern))), None)
            if match is not None:
                return match
        return None

    def image(self, path, id, caption):
        if path:
            seed = re.fullmatch(r"\d+_(\d+)_cam", path.parent.name)
            if seed:
                caption = label(f"{caption['en']}, seed {seed[1]}", f"{caption['zh']}，種子 {seed[1]}")
        overlay = self.overlays.image(path) if path else None
        return block(id, "image", caption, self.source(path, "left_rgb" if path.suffix == ".npz" else "$") + (self.overlays.source() if overlay else []) if path else [],
                     overlay=overlay, media_id=id if path else None, caption=caption, tag=str(path.parent.name) if path else "",
                     status="available" if path else "not_run",
                     note="" if path else label("No clip recorded", "未錄製影像"))

    def sections(self, path):
        if not path.is_file():
            return {}
        self.current_file = path
        text = re.sub(r"<!-- card:gen:.*?<!-- /card:gen:.*?-->", "", path.read_text(), flags=re.S)
        text = re.sub(r"<!--.*?-->", "", text, flags=re.S)
        text = "\n".join(line for line in text.splitlines() if not line.lstrip().startswith("|"))
        return {key.strip(): re.sub(r"\[ev:([^\]]+)\]", r"\1", val.strip())
                for key, val in re.findall(r"^## ([^\n]+)\n(.*?)(?=^## |\Z)", text, re.M | re.S)}

    def ground(self, item):
        title = label("Library skills", "技能庫")
        registry = self.a.registry
        if not registry.exists():
            return self.empty("S2", title, item, label("Registry not run", "無登錄資料"))
        data = self.read(registry)
        slots = self.a.config.get("task_slots", {self.a.episode_task: ["pick.pouch.m2_qlatch", "place.tray"]}).get(self.task, [])
        graph = self.read(self.graph) if self.graph and self.graph.exists() else {"nodes": []}
        components = {c for n in graph["nodes"] for c in n.get("component", [])}
        self.current_file = registry
        nodes = [n for n in data["nodes"] if n["slot"] in slots or n["id"] in components]
        if not nodes:
            return self.empty("S2", title, item, label("No library skills", "無技能"))
        items = [dict(id=n["id"], label=n["id"], group=n["kind"], status=n["status"], note="") for n in nodes]
        candidates = [n for n in nodes if slots and n["slot"] == slots[0] and n["status"] == "admitted"]
        default = max(candidates, key=lambda n: tuple(int(v) for v in re.findall(r"\d+", str(n["version"]))))["id"] if candidates else None
        selected = self.select(items, item, default)
        n = next(n for n in nodes if n["id"] == selected)
        source = self.source(registry, f"nodes/{selected}")
        card = registry.parent / "cards" / (n["slot"] + ".md")
        sections = self.sections(card)
        blocks = []
        def audience(value):
            truth = value and ("_diag" in value or "simulator-truth" in value)
            return "auditor" if truth or not n.get("deployable", True) else "all"
        def prose(heading, title):
            value = sections.get(heading)
            return block(heading, "text", title, self.source(card, heading) if value else [],
                         text=value or label("No data", "無資料"), status="available" if value else "no_data",
                         audience=audience(value))
        blocks.append(prose("Judging", label("Judging", "判定")))
        self.current_file = registry
        config = n.get("config", {})
        points = []
        for key, name in [("approach_dz_m", label("Approach", "接近")),
                          ("pre_target_dz_m", label("Pre-target", "目標上方")),
                          ("leave_dz_m", label("Leave", "離開"))]:
            if key not in config:
                continue
            if key == "leave_dz_m" and "pre_target_dz_m" in config:
                points.append(dict(label=label("Close at target", "閉合"), detail="", height_m=0))
            points.append(dict(label=name, detail=key, height_m=config[key]))
        if points:
            blocks.append(block("motion", "motion_path", label("Motion path", "動作路徑"),
                                source + (self.source(card, "Flow") if sections.get("Flow") else []),
                                points=points, reference_lines=[dict(label=label("Target", "目標"), height_m=0)],
                                note=sections.get("Flow", ""), audience=audience(sections.get("Flow"))))
        else:
            blocks.append(prose("Flow", label("Flow", "流程")))
        for entry, path in self.overlays.poses(n["slot"]):
            title = label("Typical pose error", "一般的位姿誤差") if entry["kind"] == "median" else label("Largest pose error", "最大的位姿誤差")
            blocks.append(dict(self.image(path, f"{selected}:pose_{entry['kind']}", title), title=title, overlay=entry["overlay"],
                               source=self.source(path, "left_rgb") + self.overlays.source(), caption=label(
                                   f"Off by {entry['mm']} mm and {entry['deg']}°, {entry['kind']} of {entry['episodes']} admission episodes",
                                   f"偏移 {entry['mm']} mm、{entry['deg']}°，{entry['episodes']} 個驗收回合的{'中位數' if entry['kind'] == 'median' else '最大值'}")))
        decision = next((g["id"] for g in graph["nodes"] if selected in g.get("component", []) and g["op"] != "plan"), None)
        if n["kind"] == "grasp" and decision:
            incoming = next((e["src"] for e in graph.get("edges", []) if e["dst"] == decision), None)
            outgoing = next((e["dst"] for e in graph.get("edges", []) if e["src"] == decision), None)
            for node, moment in ((incoming, label(f"Before the {decision}", f"{decision} 前")),
                                 (outgoing, label(f"After the {decision}", f"{decision} 後"))):
                if node:
                    blocks.append(self.image(self.frame(node), selected + ":" + node, moment))
        else:
            blocks.append(self.image(self.frame(decision) if decision else None, selected, label("Decision frame", "決策影像")))
        blocks.append(dict(prose("Verified parameters", label("Verified tolerance", "驗證容差")), compact=True))
        blocks.append(dict(prose("Common failures and fixes", label("Common failures and fixes", "常見失敗與修法")), compact=True))
        tolerance = sections.get("Verified parameters", "").split("\n", 1)[0]
        matches = re.findall(r"([^;]+?)\s+(\d+/\d+)\.?\s+(packing_[\w]+)", tolerance)
        if matches:
            blocks.append(table("tolerance", label("Tolerance evidence", "容差證據"), self.source(card, "Verified parameters"),
                                [label("Pose error", "位姿誤差"), label("Result", "結果"), label("Run", "紀錄")], [list(m) for m in matches], audience="auditor"))
        if config:
            blocks.append(block("parameters", "kv", label("Parameters", "參數"), source,
                                rows=rows(config), collapsed=True, audience="auditor" if any(k.startswith("_diag") for k in config) else "all"))
        evidence = n.get("evidence", [])
        blocks.append(table("evidence", label("Evidence runs", "證據紀錄"), source,
                            [label("Run","紀錄"), label("Seeds","種子"), label("Pass/n","通過/總數"), label("Gate","關卡"), label("Split","分組")],
                            [[e.get("run"), e.get("seeds"), f'{e.get("pass")}/{e.get("n")}', e.get("gate"), e.get("split")] for e in evidence],
                            status="available" if evidence else "not_run"))
        related = {selected}
        for g in graph["nodes"]:
            if selected in g.get("component", []):
                related.update(g.get("component", []))
        for file in sorted((self.a.ws.resolve("commons") / "capability/measurements").glob("*.json")):
            measurement = self.read(file)
            if any(c in str(measurement.get("pipeline", "")) for c in related):
                blocks.append(block(file.stem, "kv", label("Capability measurement", "能力量測"), self.source(file),
                                    rows=rows({k: measurement.get(k) for k in ("pipeline", "key", "result", "verdict", "threshold")})))
        return self.view("S2", title, items, selected, blocks, label("Skill descriptions, motion, frames and recorded evidence.", "技能描述、動作、影像與證據紀錄。"))

    def compose(self, item):
        title = label("Execution graph", "執行圖")
        if not self.graph or not self.graph.exists():
            return self.empty("S3", title, item, label("No graph", "無執行圖"))
        graph = self.read(self.graph)
        nodes = graph["nodes"]
        edges = graph["edges"]
        source = self.source(self.graph)
        counts = Counter()
        wrong = []
        total = None
        if self.round and self.round.exists():
            episodes = self.read(self.round)["episodes"]
            total = len(episodes)
            aliases = {recorded: graph_id for graph_id, recorded in self.recorded_names.items()}
            for ep in episodes:
                if not isinstance(ep["path"], list) or any(not isinstance(entry, str) or ":" not in entry for entry in ep["path"]):
                    raise InvalidDocument(self.source(self.round)[0]["file"], "episodes.path", "Expected node:outcome entries")
                path = [entry.split(":", 1) for entry in ep["path"]]
                path = [(aliases.get(node, node), outcome) for node, outcome in path]
                for i, (node, outcome) in enumerate(path):
                    dst = path[i+1][0] if i+1 < len(path) else "END"
                    counts[node, outcome, dst] += 1
                wrong.extend((ep.get("seed"), w, ep.get("success")) for w in ep.get("wrong_decisions", []))
            source += self.source(self.round, "episodes")
        items = [dict(id=n["id"], label=n["id"], group=n["op"], status="", note="") for n in nodes]
        selected = self.select(items, item, graph["start"] if graph["start"] in [n["id"] for n in nodes] else None)
        by_id = {n["id"]: n for n in nodes}
        def count(e):
            dst = e["dst"]
            if by_id.get(dst, {}).get("op") == "end":
                dst = "END"
            return (counts[e["src"], e["on"], dst] + (counts[e["src"], e["on"], e["dst"]] if dst != e["dst"] else 0)) if total is not None else None
        audience = "auditor" if any(e.get("gt") for e in edges) else "all"
        blocks = [block("graph", "graph", title, source, audience=audience, nodes=[
            dict(id=n["id"], label=n["id"], role="start" if n["id"] == graph["start"] else
                 "recovery" if n["op"] == "recover" else "end" if n["op"] == "end" else "normal",
                 components=n.get("component", []), outcomes=n.get("outcomes", []), detail=n["op"], result=n.get("args", {}).get("result")) for n in nodes],
            edges=[dict(src=e["src"], on=e["on"], dst=e["dst"], count=count(e),
                        recovery=by_id.get(e["src"], {}).get("op") == "recover" or by_id.get(e["dst"], {}).get("op") == "recover") for e in edges],
            total_episodes=total, note=label("Round not run", "尚未執行輪次") if total is None else "")]
        n = by_id[selected]
        blocks.append(block("node", "kv", selected, source, rows=[
            dict(label=label("Operation", "操作"), value=n["op"]),
            dict(label=label("Components", "元件"), value=n.get("component", [])),
            dict(label=label("Outcomes", "結果"), value=n.get("outcomes", []))], compact=True))
        blocks.append(table("outcomes", label("Outcome transitions", "結果轉移"), source,
                            [label("Outcome", "結果"), label("Destination", "目的地"), label("Count", "次數")],
                            [[e["on"], e["dst"], count(e)] for e in edges if e["src"] == selected], compact=True, audience=audience))
        if total is not None:
            matched = {(e["src"], e["on"], e["dst"]) for e in edges}
            matched.update((e["src"], e["on"], "END") for e in edges if by_id.get(e["dst"], {}).get("op") == "end")
            unmatched = [[src, outcome, dst, n] for (src, outcome, dst), n in sorted(counts.items())
                         if (src, outcome, dst) not in matched]
            if unmatched:
                n_unmatched = sum(row[-1] for row in unmatched)
                blocks.append(table("unmatched", label(f"Unmatched transitions ({n_unmatched})", f"未對應的轉移（{n_unmatched}）"),
                                    source, [label("From", "起點"), label("Outcome", "結果"),
                                             label("To", "終點"), label("Count", "次數")], unmatched))
            recorded = self.recorded_names.get(selected, selected)
            decisions = [(seed, w, success) for seed, w, success in wrong
                         if (isinstance(w, dict) and w.get("node") in (selected, recorded))
                         or (isinstance(w, str) and w.split(" ", 1)[0] in (selected, recorded))]
            blocks.append(block("wrong_count", "kv", label("Wrong decisions", "錯誤判斷"), source,
                                rows=[dict(label=label("Count", "次數"), value=len(decisions))]))
            blocks.append(table("wrong", label("Wrong decisions", "錯誤判斷"), source,
                                [label("Seed","種子"), label("Recorded decision","紀錄判斷"), label("Success","成功")],
                                [list(d) for d in decisions], audience="auditor"))
        pairs = Counter((e["src"], e["on"]) for e in edges)
        declared = {(n["id"], outcome) for n in nodes for outcome in n.get("outcomes", [])}
        valid_outcomes = all(pairs[p] == 1 for p in declared) and set(pairs) == declared
        valid_outcomes = valid_outcomes and all(bool(n.get("outcomes")) == (n["op"] != "end") for n in nodes)
        seen = {graph["start"]}
        reach_end = {n["id"] for n in nodes if n["op"] == "end"}
        for _ in nodes:
            seen.update(e["dst"] for e in edges if e["src"] in seen)
            reach_end.update(e["src"] for e in edges if e["dst"] in reach_end)
        checks = [
            (label("Exactly one edge per outcome", "每個結果恰有一條邊"), valid_outcomes),
            (label("Known edge endpoints", "邊的端點存在"), all(e["src"] in by_id and e["dst"] in by_id for e in edges)),
            (label("Deployable edges", "可部署的邊"), not graph.get("deployable", True) or not any(e.get("gt") for e in edges)),
            (label("Unique node IDs and valid start", "節點唯一且起點有效"), len(by_id) == len(nodes) and graph["start"] in by_id),
            (label("Every node is reachable and reaches an end", "每個節點可到達且通往終點"), set(by_id) <= seen and set(by_id) <= reach_end),
        ]
        blocks.append(block("checks", "checklist", label("Static checks", "靜態檢查"), self.source(self.graph),
                            compact=True, items=[dict(label=k, state="passed" if v else "failed", note=k) for k,v in checks] +
                            [dict(label=label("Retry budget", "重試預算"), state="open" if "retry_budget" not in graph else "passed",
                                  note=graph.get("retry_budget", label("Not declared", "未宣告")))]))
        return self.view("S3", title, items, selected, blocks, label("Select a node to inspect its outcomes and recorded traversal counts.", "選擇節點查看結果與紀錄的經過次數。"))

    def cpu(self, item):
        title = label("CPU check", "CPU 檢查")
        files = {}
        for folder in self.check_dirs:
            for f in sorted(folder.rglob("*_check.json")):
                if f.with_suffix(".py").is_file():
                    key = str(f.relative_to(folder).with_suffix(""))
                    if folder != self.checks:
                        key = folder.name + "/" + key
                    files[key] = f
        if not files:
            return self.empty("S4", title, item, label("No checks found — not run", "無檢查，尚未執行"))
        rule_path = "agents/shared/skillkit/studio/studio/adapters/packing_checks.yaml"
        defaults = safe_load(Path(__file__).with_name("packing_checks.yaml").read_text())
        specs = {**defaults, **self.options.get("check_specs", {})}
        items = [dict(id=k, label=k, group=f.parent.name, status="", note="") for k,f in files.items()]
        selected = self.select(items, item, next((k for k in files if k in specs), None))
        file = files[selected]
        script = file.with_suffix(".py")
        try:
            description = (ast.get_docstring(ast.parse(script.read_text())) or "").split("\n\n")[0]
        except (SyntaxError, OSError) as exc:
            raise InvalidDocument(self.source(script)[0]["file"], "docstring", str(exc)) from exc
        data = self.read(file)
        source = self.source(file)
        blocks = [block("description", "text", label("What it checks", "檢查內容"), self.source(script, "docstring"), text=description)]
        spec = specs.get(selected)
        rule_source = [dict(file=rule_path, path=selected)] + self.source(script, "docstring")
        if isinstance(spec, str):
            spec_file = self.resolve_path("check_specs", spec)
            spec = self.read(spec_file)
            rule_source = self.source(spec_file)
        elif selected in self.options.get("check_specs", {}):
            rule_source = [dict(file=self.options.get("config_source", "studio config"),
                                path="packing.analysis.check_specs/" + selected)]
        if not spec:
            blocks.append(block("keys", "kv", label("No verdict in the file", "檔案無結論"), source,
                                rows=[dict(label=label(f"{k} (count)", f"{k}（筆數）"), value=len(v))
                                      if isinstance(v, (dict, list)) else dict(label=k, value=v)
                                      for k, v in data.items()]))
        else:
            source += rule_source
            tentative = set()
            if selected not in self.options.get("check_specs", {}):
                tentative = {seed for seed, rule in spec["failed_seeds"]["v"].items()
                             if rule.get("threshold", {}).get("src") == "suggested"}
                spec = {key: rule["v"] for key, rule in spec.items()}
                spec["failed_seeds"] = {seed: {key: rule["v"] for key, rule in fields.items()}
                                        for seed, fields in spec["failed_seeds"].items()}
            metric, threshold = spec["metric"], spec["threshold"]
            direction, sample = spec["direction"], spec["sample_set"]
            designs, failed = spec["designs"], spec["failed_seeds"]
            def bad(value, limit, direction):
                return value is not None and (value <= limit if direction == "le" else value > limit)
            def number(value):
                return value if isinstance(value, (int,float)) and math.isfinite(value) else None
            values = {d: data.get(f"{sample}/{d}", {}) for d in designs}
            distribution = [dict(label=d, values=[dict(id=s, value=number(v.get(metric)), highlight=s in failed)
                                                     for s,v in values[d].items()]) for d in designs]
            def metric_label(m):
                return {"cross_mm": label("Height over the wall", "過牆高度"),
                        "entry_lag_mm": label("Entry lag", "進入延遲")}.get(m, m)
            def rule_text(sense, limit):
                return label(f"{'at or below' if sense == 'le' else 'above'} {limit} {spec['unit']}",
                             f"{'小於等於' if sense == 'le' else '大於'} {limit} {spec['unit']}")
            reproduced = []
            comparison = []
            for seed, rule in failed.items():
                m, limit, sense = rule.get("metric", metric), rule.get("threshold", threshold), rule.get("direction", direction)
                a = number(values[designs[0]].get(seed, {}).get(m))
                b = number(values[designs[-1]].get(seed, {}).get(m))
                hit = bad(a, limit, sense)
                reproduced.append(hit and seed not in tentative)
                comparison.append([seed, metric_label(m), a, b, rule_text(sense, limit), label("Threshold to confirm", "門檻待確認") if seed in tentative else label("Reproduced", "已重現") if hit else label("No data", "無資料") if a is None else label("Not reproduced", "未重現")])
            all_seeds = set().union(*(set(v) for v in values.values()))
            absent = sorted(seed for seed in all_seeds if any(
                number(values[d].get(seed, {}).get(metric)) is None for d in designs))
            final = [v["value"] for v in distribution[-1]["values"]]
            finite = [v for v in final if v is not None]
            hits = sum(bad(v, threshold, direction) for v in final)
            if finite:
                rule = rule_text(direction, threshold)
                verdict = label(f"{hits}/{len(finite)} {rule['en']}; min {min(finite):.1f} {spec['unit']}",
                                f"{hits}/{len(finite)} {rule['zh']}；最小值 {min(finite):.1f} {spec['unit']}")
            else:
                verdict = label("Not run", "尚未執行")
            if absent:
                verdict["en"] += "; no value: " + ", ".join(absent)
                verdict["zh"] += "；無資料：" + ", ".join(absent)
            cleared = {}
            for seed, rule in failed.items():
                v = number(values[designs[-1]].get(seed, {}).get(rule.get("metric", metric)))
                cleared[seed] = v is not None and not bad(v, rule.get("threshold", threshold), rule.get("direction", direction))
                if not cleared[seed]:
                    verdict["en"] += f"; not cleared: {seed} (" + ("no data)" if v is None else f"{v} {spec['unit']})")
                    verdict["zh"] += f"；未排除：{seed} (" + ("無資料)" if v is None else f"{v} {spec['unit']})")
            if tentative:
                verdict["en"] += "; threshold to confirm"
                verdict["zh"] += "；門檻待確認"
            state = "passed" if reproduced and all(reproduced) and all(cleared.values()) and not tentative and finite and len(finite) == len(final) and hits == 0 and not absent else "open"
            blocks.extend([
                block("flow", "flow", label("Result", "結果"), source, steps=[
                    dict(label=label("Failure", "失敗"), detail=label("Configured rule: "+rule_text(direction, threshold)["en"], "設定規則："+rule_text(direction, threshold)["zh"])),
                    dict(label=label("Reproduced", "重現"), detail=label(f"{sum(reproduced)} of {len(reproduced)} reproduced" if any(reproduced) else "Not reproduced",
                                      f"{sum(reproduced)}/{len(reproduced)} 已重現" if any(reproduced) else "未重現")),
                    dict(label=label("Designs", "設計"), detail=designs),
                    dict(label=label("Verdict", "結論"), detail=verdict, state=state)]),
                block("distribution", "distribution", metric_label(metric), source, rows=distribution, unit=spec["unit"],
                      threshold=dict(value=threshold, label=metric_label(metric), direction=direction)),
                table("reproduction", label("Per-seed reproduction", "逐種子重現"), source,
                      [label("Seed","種子"), label("Metric","指標"), designs[0], designs[-1], label("Rule","規則"), label("State","狀態")], comparison),
                ])
            missing = []
            for seed in failed:
                frame_path = spec.get("failure_frames", {}).get(seed)
                frame = self.root / frame_path if frame_path else None
                if frame is not None and not frame.is_file():
                    frame = None
                if frame:
                    blocks.append(self.image(frame, f"{selected.replace('/', '~')}:{seed}", label("Failure frame", "失敗影像")))
                else:
                    missing.append(seed)
            if missing:
                blocks.append(dict(self.image(None, "missing_frames", label("No clip recorded: " + ", ".join(missing), "未錄製影像：" + ", ".join(missing))), note="", status="no_data"))
        return self.view("S4", title, items, selected, blocks, label("Reproduce failures and compare designs using offline check evidence.", "使用離線檢查證據重現失敗並比較設計。"))

    def analysis(self, stage, item):
        from . import packing_late
        method = {"S2": self.ground, "S3": self.compose, "S4": self.cpu,
                  "S5": lambda i: packing_late.rehearse(self,i),
                  "S6": lambda i: packing_late.diagnose(self,i),
                  "S7": lambda i: packing_late.admit(self,i)}.get(stage)
        if not method:
            raise NotSupported(stage)
        try:
            result = method(item)
            if stage in ("S5", "S6", "S7"):
                result.to_dict()
            return result
        except InvalidDocument:
            raise
        except (KeyError, TypeError, AttributeError, ValueError, IndexError, OSError) as exc:
            if isinstance(exc, KeyError) and exc.args == (item,):
                raise
            path = self.current_file
            raise InvalidDocument(str(path.relative_to(self.root)), str(exc), "Invalid analysis data") from exc

