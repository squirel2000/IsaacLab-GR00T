import importlib.util
import json
import logging
import tempfile
import threading
from pathlib import Path
import yaml
from ..yamledit import safe_load
from ..adapter import Adapter, NotSupported, filter_episodes, InvalidDocument, GenerationError
from ..model import *
from ..lifecycle import SKILL_STAGES
from ..workspace import Workspace
from .packing_analysis import label

def short_title(text, limit=100):
    """The first clause that fits, else whole words and an ellipsis."""
    text = " ".join(text.split())
    if len(text) <= limit:
        return text
    head = text[:limit]
    if "; " in head:
        return head.rsplit("; ", 1)[0]
    return head[:limit - 1].rsplit(" ", 1)[0].rstrip(" ,;:.") + "…"


class Packing(Adapter):
    name = "packing"
    title = "Packing (Isaac Lab 3.0, OpenArm O6)"
    description = "Skill lifecycle with task cards and registry evidence."

    def direction_terms(self):
        return ("object_pose", "object_pos", "pouch_pos", "fault_offset", "pick_delta", "place_shift", "place_delta")

    def __init__(self, workspace: Workspace, config: dict) -> None:
        self.ws = workspace
        self.config = config
        kit = workspace.resolve("skillkit")
        agent = workspace.resolve("openarm_agentbot")
        self.folders = [workspace.root / p for p in config.get("task_folders", [kit / "examples", agent / "tasks"])]
        self.env = workspace.root / config.get("environment", workspace.resolve("commons") / "environments/isaaclab30_openarm_o6.yaml")
        options = config.get("episodes", {})
        collect = agent / "var/runs/packing/m4_collect/collect"
        self.dataset = workspace.root / options.get("dataset", collect / "dataset/packing0_agentic_m4")
        self.episode_runs = workspace.root / options.get("runs", collect / "run/episodes")
        self.episode_task = options.get("task_id", "openarm-o6-pack-m2-pouch")
        self._episode_metadata_cache = None
        self._episode_lock = threading.RLock()
        self._episode_index = None
        self._episode_runs_signature = None
        self.registry = agent / "registry/registry.json"
        spec = importlib.util.spec_from_file_location("skillkit_checker", kit / "tools/skillkit.py")
        self.kit = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(self.kit)

    def capabilities(self) -> Capabilities:
        return Capabilities(True, True, True, readiness=True, episodes=self.dataset.is_dir())

    def _tasks(self):
        tasks = {}
        for folder in self.folders:
            for path in folder.glob("*/task_card.yaml"):
                try:
                    task = safe_load(path.read_text())["task"]
                    tid = task["id"]
                    if not isinstance(tid, str) or not tid.strip():
                        raise ValueError("Missing or invalid task.id")
                except (OSError, ValueError, TypeError, KeyError, yaml.YAMLError) as exc:
                    logging.getLogger(__name__).warning("Skipping task card %s: %s", path, exc)
                    continue
                tasks[tid] = path.parent
        self._known_task_folders = {**getattr(self,"_known_task_folders",{}), **tasks}
        return tasks

    def list_tasks(self) -> list[TaskSummary]:
        result = []
        for tid, folder in self._tasks().items():
            title = safe_load((folder / "task_card.yaml").read_text())["task"].get("summary")
            if not isinstance(title, str) or not title.strip() or title.lstrip().startswith("<"):
                title = tid
            states = self.stage_states(tid)
            current = next((s for s in states if s.status != "passed"), states[-1])
            result.append(TaskSummary(tid, short_title(title), "skill", current.stage_id, current.status))
        return result

    def stages(self, task_id: str) -> list[StageDef]:
        self._tasks()[task_id]
        return SKILL_STAGES

    def documents(self, task_id: str) -> list[DocumentRef]:
        folder = self._tasks()[task_id]
        rows = [("task_card", folder / "task_card.yaml", "S0", True),
                ("sensor_manifest", folder / "sensor_manifest.yaml", "S0", True),
                ("s1_preflight", folder / "s1_preflight.yaml", "S1", True),
                ("environment", self.env, "S2", True),
                ("variants", folder / "sim/variants.yaml", "S5", False),
                ("lessons", folder / "references/lessons.md", "S6", False),
                ("reproduction_record", folder / "reproduction_record.yaml", "S8", True)]
        card = safe_load((folder / "task_card.yaml").read_text()) or {}
        relative = (card.get("task") or {}).get("embodiment")
        if isinstance(relative, str) and not Path(relative).is_absolute():
            embodiment = (self.ws.root / relative).resolve()
            embodiments = (self.ws.resolve("commons") / "embodiments").resolve()
            if (embodiment.is_relative_to(self.ws.root)
                    and embodiment.is_relative_to(embodiments)
                    and embodiment.suffix == ".yaml"):
                rows.append(("embodiment", embodiment, "S0", False))
        return [DocumentRef(id, p.name, str(p.relative_to(self.ws.root)), p.suffix[1:], stage, check, shared=id in ("environment", "embodiment"))
                for id, p, stage, check in rows if p.is_file()]

    def _preflight_ref(self, task_id):
        path = self._tasks()[task_id] / "s1_preflight.yaml"
        return DocumentRef("s1_preflight", path.name, str(path.relative_to(self.ws.root)), "yaml", "S1", True)

    def stage_readiness(self, task_id, stage_id):
        if stage_id != "S1":
            return super().stage_readiness(task_id, stage_id)
        ref = self._preflight_ref(task_id)
        path = self.ws.root / ref.path
        if not path.exists():
            return dict(ready=False, required=0, confirm=0, todo=0, sections=[], missing=True)
        try:
            result = self.kit.check_preflight(path)
        except self.kit.PreflightError as exc:
            raise InvalidDocument(ref.path, exc.path, exc.message) from exc
        try:
            stale = self.kit.preflight_refresh(path.parent, self.env)[1]
        except (self.kit.PreflightError, TypeError, KeyError, AttributeError, ValueError, OSError) as exc:
            text = str(exc) if isinstance(exc, self.kit.PreflightError) else f"{type(exc).__name__}: {exc}"
            return result | {"ready": False, "error": text.replace(str(self.ws.root) + "/", "")}
        return result | {"stale": stale, "ready": result["ready"] and not stale}

    def generate_stage(self, task_id, stage_id):
        if stage_id != "S1":
            return super().generate_stage(task_id, stage_id)
        ref = self._preflight_ref(task_id)
        exists = (self.ws.root / ref.path).exists()
        if exists and not self.stage_readiness(task_id, stage_id).get("stale"):
            raise GenerationError(ref.path, "$", "Preflight already exists", 400)
        if self.stage_states(task_id)[0].status != "passed":
            raise GenerationError(ref.path, "$", "S0 is not complete", 409)
        try:
            if exists:
                data, _, replaced = self.kit.preflight_refresh(self._tasks()[task_id], self.env)
                return ref, yaml.safe_dump(data, sort_keys=False, allow_unicode=True), replaced
            return ref, self.kit.preflight_text(self._tasks()[task_id], self.env)
        except self.kit.PreflightError as exc:
            file = Path(exc.file) if exc.file else None
            if file is not None and file.is_absolute():
                try:
                    file = file.relative_to(self.ws.root)
                except ValueError:
                    pass
            raise InvalidDocument(str(file) if file is not None else None, exc.path, exc.message) from exc
        except (TypeError, KeyError, AttributeError, ValueError, OSError, yaml.YAMLError) as exc:
            raise InvalidDocument(ref.path, "generated_from", str(exc)) from exc

    def check(self, task_id: str, doc_id: str, text: str | None = None) -> CheckReport:
        folder = self._tasks()[task_id]
        if doc_id == "s1_preflight":
            ref = self._preflight_ref(task_id)
            try:
                path = self.ws.root / ref.path
                value = self.kit.preflight_load(path) if text is None else safe_load(text)
                if not isinstance(value, dict):
                    raise self.kit.PreflightError(ref.path, "$", "expected mapping")
                self.kit.check_preflight(ref.path, value)
                return CheckReport(True)
            except self.kit.PreflightError as exc:
                return CheckReport(False, [str(self.kit.PreflightError(ref.path, exc.path, exc.message))])
            except yaml.YAMLError as exc:
                return CheckReport(False, [str(self.kit.PreflightError(ref.path, "$", str(exc)))])
        ref = next(d for d in self.documents(task_id) if d.id == doc_id)
        if not ref.check:
            raise NotSupported(doc_id)
        path = self.ws.root / ref.path
        def run(p):
            if doc_id in ("task_card", "sensor_manifest"):
                return self.kit.check(p.parent)
            if doc_id == "environment":
                return self.kit.check_env(p)
            return self.kit.check_record(p)
        try:
            if doc_id == "task_card":
                card = safe_load(path.read_text() if text is None else text)
                task = card.get("task") if isinstance(card, dict) else None
                if not isinstance(task, dict):
                    return CheckReport(False, ["Missing task.id and task.summary"])
                errors = []
                if task.get("id") != task_id:
                    errors.append("task.id must match the existing task id")
                summary = task.get("summary")
                if not isinstance(summary, str) or not summary.strip():
                    errors.append("Missing or invalid task.summary")
                if errors:
                    return CheckReport(False, errors)
            if text is None:
                report = run(path)
            else:
                with tempfile.TemporaryDirectory() as tmp:
                    root = Path(tmp)
                    # Checker discovers workspace from its input path.
                    (root / "workspace.yaml").touch()
                    commons = root / "agents/shared/commons"
                    commons.parent.mkdir(parents=True)
                    commons.symlink_to(self.ws.resolve("commons"), target_is_directory=True)
                    copy = root / path.name
                    copy.write_text(text)
                    if doc_id in ("task_card", "sensor_manifest"):
                        companion = "sensor_manifest.yaml" if doc_id == "task_card" else "task_card.yaml"
                        if (folder / companion).is_file():
                            (root / companion).write_bytes((folder / companion).read_bytes())
                    report = run(copy)
            return CheckReport(not report.errors, report.errors, report.warnings, report.questions)
        except (ValueError, TypeError, KeyError, AttributeError, yaml.YAMLError) as exc:
            return CheckReport(False, [str(exc)])

    def validate_documents(self, task_id):
        folder = self._tasks()[task_id]
        docs = {}
        for key, name in (("card", "task_card.yaml"), ("manifest", "sensor_manifest.yaml")):
            path = folder / name
            try:
                docs[key] = safe_load(path.read_text())
            except FileNotFoundError as exc:
                if key == "manifest":
                    # A draft can precede its sensor manifest; the checker reports the gap.
                    docs[key] = {}
                else:
                    raise InvalidDocument(str(path.relative_to(self.ws.root)), None, str(exc)) from exc
            except (OSError, yaml.YAMLError) as exc:
                raise InvalidDocument(str(path.relative_to(self.ws.root)), None, str(exc)) from exc
        report = self.kit.document_shapes(docs["card"], docs["manifest"], folder)
        if report.errors:
            field, message = report.errors[0].split(": ", 1)
            prefix, _, key = field.partition(".")
            files = {"card": folder / "task_card.yaml", "manifest": folder / "sensor_manifest.yaml"}
            file = files.get(prefix)
            if prefix == "embodiment":
                file = self.ws.root / docs["card"]["task"]["embodiment"]
            raise InvalidDocument(str(file.relative_to(self.ws.root)), key or None, message)

    def readiness(self, task_id: str) -> Readiness:
        data = self.kit.readiness(self._tasks()[task_id])
        sections = []
        for section in data["sections"]:
            items = [ReadinessItem(**item) for item in section["items"]]
            sections.append(ReadinessSection(**{**section, "items": items}))
        return Readiness(data["ready"], data["required"], data["confirm"], sections)

    def _nodes(self, task_id):
        slots = self.config.get("task_slots", {"openarm-o6-pack-m2-pouch": ["pick.pouch.m2_qlatch", "place.tray"]}).get(task_id, [])
        nodes = json.loads(self.registry.read_text())["nodes"] if self.registry.exists() else []
        return slots, [n for n in nodes if n.get("slot") in slots]

    def _graph_nodes(self, slots):
        """Graphs built from a skill in every one of these slots."""
        nodes = json.loads(self.registry.read_text())["nodes"] if slots and self.registry.exists() else []
        return [n for n in nodes if n.get("kind") == "graph"
                and set(slots) <= {c.rsplit(".v", 1)[0] for c in n.get("components", [])}]

    def stage_states(self, task_id: str) -> list[StageState]:
        refs = self.documents(task_id)
        states = []
        for stage in SKILL_STAGES:
            status, summary = "unknown", label(f"No gate record: stage_evidence.{stage.id} is not set in the Studio config", f"沒有閘門紀錄：Studio 設定檔尚未填 stage_evidence.{stage.id}")
            evidence = [{"label": d.title, "path": d.path} for d in refs if d.stage_id == stage.id]
            if stage.id in ("S0", "S8") and evidence:
                r = self.check(task_id, "task_card" if stage.id == "S0" else "reproduction_record")
                status = "failed" if r.errors else "needs_human" if stage.id == "S0" and not self.readiness(task_id).ready else "passed"
                summary = label(f"{len(r.errors)} errors, {len(r.questions)} questions", f"{len(r.errors)} 個錯誤，{len(r.questions)} 個待答問題")
            elif stage.id == "S1" and states[0].status != "passed":
                status, summary = "locked", label("S0 is not complete", "S0 尚未通過")
            elif stage.id == "S1":
                try:
                    ready = self.stage_readiness(task_id, "S1")
                    status = "passed" if ready["ready"] else "needs_human"
                    summary = (label("s1_preflight.yaml missing; generate it from S0 and commons", "還沒有 s1_preflight.yaml；請從 S0 與共用資料產生") if ready.get("missing")
                               else label("Inputs cannot be compared: " + ready["error"], "無法比對輸入：" + ready["error"]) if ready.get("error")
                               else label(f"Inputs outdated for {len(ready['stale'])} checks", f"{len(ready['stale'])} 個檢查的輸入已過期") if ready.get("stale")
                               else label(f"{ready['required']} gaps, {ready['confirm']} to confirm, {ready['todo']} to do", f"{ready['required']} 項未填，{ready['confirm']} 項待確認，{ready['todo']} 項待檢查"))
                except InvalidDocument as exc:
                    status, summary = "failed", f"{exc.file} > {exc.path}: {exc} (422)"
            elif stage.id == "S2" and states[1].status != "passed":
                status, summary = "locked", label("S1 is not complete", "S1 尚未通過")
            elif stage.id == "S7":
                slots, nodes = self._nodes(task_id)
                if slots:
                    status = "passed" if all(any(n["slot"] == s and n["status"] == "admitted" for n in nodes) for s in slots) else "unknown"
                    summary = label("Registry admission status", "依 registry 的准入狀態")
                    evidence.append({"label": "Registry", "path": str(self.registry.relative_to(self.ws.root))})
            else:
                matches = [p for glob in self.config.get("stage_evidence", {}).get(stage.id, [])
                           for p in self.ws.root.glob(glob) if p.is_file()]
                if matches:
                    summary = label("Evidence files available for review", "已有證據檔案，等待審閱")
                    status = "needs_human"
                    evidence.extend({"label": p.name, "path": str(p.relative_to(self.ws.root))} for p in matches)
            if stage.id == "S1" or (stage.id == "S2" and status == "locked"):
                matches = [p for glob in self.config.get("stage_evidence", {}).get(stage.id, [])
                           for p in self.ws.root.glob(glob) if p.is_file()]
                evidence.extend({"label": p.name, "path": str(p.relative_to(self.ws.root))} for p in matches)
            states.append(StageState(stage.id, status, summary, evidence))
        return states

    def results(self, task_id: str) -> list[ResultRow]:
        folder = self._tasks()[task_id]
        rows = []
        slots, nodes = self._nodes(task_id)
        for node in nodes + self._graph_nodes(slots):
            for i, e in enumerate(node.get("evidence", [])):
                # The skills carry the development runs; the graph that runs them adds its admissions.
                if node.get("kind") == "graph" and e.get("split") != "admission":
                    continue
                k, n = e.get("pass"), e.get("n")
                rows.append(ResultRow(f"{node['id']}:{i}", f"{node['slot']} v{node['version']}: {e.get('benchmark')}",
                    e.get("split", ""), e.get("seeds"), k, n, self.kit.wilson_lower(k, n) if isinstance(k, int) and isinstance(n, int) else None,
                    e.get("dr"), e.get("passed"), e.get("gate"), f"registry.json#{node['id']}"))
        path = folder / "reproduction_record.yaml"
        if path.exists():
            o = safe_load(path.read_text())["outcome"]
            k, n = map(int, o["success"].split("/"))
            rows.append(ResultRow("reproduction", "Reproduction record", o["split"], o["seeds"], k, n,
                                  self.kit.wilson_lower(k,n), o["dr"], None, None, str(path.relative_to(self.ws.root))))
        return rows

    def _episode_error(self, path, field, message):
        return InvalidDocument(str(path.relative_to(self.ws.root)), field, message)

    def _episode_json(self, path, text=None):
        try:
            value = json.loads(path.read_text() if text is None else text)
        except (OSError, ValueError) as exc:
            raise self._episode_error(path, None, str(exc)) from exc
        if not isinstance(value, dict):
            raise self._episode_error(path, None, "expected a mapping")
        return value

    def _episode_field(self, path, data, key, kind, prefix=""):
        field = f"{prefix}.{key}" if prefix else key
        value = data.get(key)
        if not isinstance(value, kind) or isinstance(value, bool) and kind != bool:
            raise self._episode_error(path, field, "missing or invalid field")
        return value

    def has_episodes(self, task_id):
        catalog = self.dataset / "meta/episodes.jsonl"
        return task_id == self.episode_task and catalog.is_file() and bool(catalog.stat().st_size)

    def _check_episode_task(self, task_id):
        self._tasks()[task_id]
        if not self.capabilities().episodes or task_id != self.episode_task:
            raise NotSupported("episodes for this task")

    def _episode_metadata(self):
        with self._episode_lock:
            info_path = self.dataset / "meta/info.json"
            task_meta = self.dataset / "meta/tasks.jsonl"
            episodes_path = self.dataset / "meta/episodes.jsonl"
            signature = tuple(p.stat().st_mtime_ns if p.is_file() else None
                              for p in (info_path, task_meta, episodes_path))
            if self._episode_metadata_cache and self._episode_metadata_cache[0] == signature:
                return self._episode_metadata_cache[1:]
            info, entries = self._read_episode_metadata(info_path, task_meta, episodes_path)
            self._episode_metadata_cache = (signature, info, entries)
            return info, entries

    def _read_episode_metadata(self, info_path, task_meta, episodes_path):
        info = self._episode_json(info_path)
        for key, kind in (("fps", (int, float)), ("chunks_size", int),
                          ("data_path", str), ("video_path", str), ("features", dict)):
            value = self._episode_field(info_path, info, key, kind)
            if key in ("fps", "chunks_size") and value <= 0:
                raise self._episode_error(info_path, key, "expected a positive number")
        for name, feature in info["features"].items():
            if not isinstance(feature, dict):
                raise self._episode_error(info_path, f"features.{name}", "expected a mapping")
        for name in ("observation.state", "action"):
            feature = self._episode_field(info_path, info["features"], name, dict, "features")
            names = self._episode_field(info_path, feature, "names", list, f"features.{name}")
            flat = names[0] if names and isinstance(names[0], list) else names
            if not flat or not all(isinstance(n, str) for n in flat):
                raise self._episode_error(info_path, f"features.{name}.names", "expected signal names")
        features = info["features"]
        state_names = features["observation.state"]["names"]
        action_names = features["action"]["names"]
        if isinstance(state_names[0], list):
            state_names = state_names[0]
        if isinstance(action_names[0], list):
            action_names = action_names[0]
        if not set(state_names) <= set(action_names):
            raise self._episode_error(info_path, "features.action.names",
                                      "expected all state signal names in action names")
        tasks = {}
        if task_meta.is_file():
            for line in task_meta.read_text().splitlines():
                item = self._episode_json(task_meta, line)
                tasks[self._episode_field(task_meta, item, "task_index", int)] = self._episode_field(task_meta, item, "task", str)
        entries = {}
        for line in episodes_path.read_text().splitlines():
            item = self._episode_json(episodes_path, line)
            index = self._episode_field(episodes_path, item, "episode_index", int)
            length = self._episode_field(episodes_path, item, "length", int)
            task = item.get("task")
            if task is None:
                labels = item.get("tasks")
                if isinstance(labels, list) and labels and all(isinstance(label, str) for label in labels):
                    task = labels[0]
                else:
                    task = tasks.get(item.get("task_index"), "")
            entries[str(index)] = (index, task, length)
        return info, entries

    def _episode_catalog(self, task_id):
        self._check_episode_task(task_id)
        with self._episode_lock:
            info, entries = self._episode_metadata()
            self._refresh_episode_runs()
            rows = []
            for ep_id, (index, task, length) in entries.items():
                _, run = self._episode_index.get(index, (None, {}))
                graph = run.get("graph_run", {})
                rows.append(EpisodeSummary(ep_id, index, f"Episode {index}", task,
                                           run.get("seed"), length, info["fps"],
                                           run.get("success"), run.get("attempts", graph.get("pick_attempts")),
                                           run.get("flow") or [],
                                           run.get("target") if isinstance(run.get("target"), str) else None))
            return info, rows

    def _refresh_episode_runs(self):
        paths = sorted(self.episode_runs.glob("*.json"))
        signature = tuple((path, path.stat().st_mtime_ns) for path in paths)
        if self._episode_index is None or signature != self._episode_runs_signature:
            index = {}
            for path in paths:
                run = self._episode_json(path)
                dataset = self._episode_field(path, run, "dataset", dict)
                episode_index = dataset.get("episode_index")
                if episode_index is None:
                    continue
                self._episode_field(path, dataset, "episode_index", int, "dataset")
                if dataset.get("dataset", self.dataset.name) != self.dataset.name:
                    continue
                graph = run.get("graph_run", {})
                if not isinstance(graph, dict):
                    raise self._episode_error(path, "graph_run", "expected a mapping")
                events = graph.get("events", [])
                if not isinstance(events, list):
                    raise self._episode_error(path, "graph_run.events", "expected a list")
                for i, event in enumerate(events):
                    prefix = f"graph_run.events[{i}]"
                    if not isinstance(event, dict):
                        raise self._episode_error(path, prefix, "expected a mapping")
                    self._episode_field(path, event, "step", int, prefix)
                    self._episode_field(path, event, "node", str, prefix)
                flow = run.get("flow")
                if flow is not None and (not isinstance(flow, list) or not all(isinstance(tag, str) for tag in flow)):
                    raise self._episode_error(path, "flow", "expected a list of strings")
                for key, kind in (("success", bool), ("seed", int), ("attempts", int)):
                    if run.get(key) is not None:
                        self._episode_field(path, run, key, kind)
                if graph.get("pick_attempts") is not None:
                    self._episode_field(path, graph, "pick_attempts", int, "graph_run")
                index[episode_index] = (path, run)
            self._episode_index = index
            self._episode_runs_signature = signature

    def list_episodes(self, task_id, query):
        return filter_episodes(self._episode_catalog(task_id)[1], query)

    def _episode(self, task_id, ep_id):
        info, rows = self._episode_catalog(task_id)
        row = next((r for r in rows if r.id == ep_id), None)
        if row is None:
            raise KeyError(ep_id)
        return info, row

    def _dataset_path(self, info, index, template, **kwargs):
        path = (self.dataset / info[template].format(
            episode_index=index, episode_chunk=index // info["chunks_size"], **kwargs)).resolve()
        if not path.is_relative_to(self.dataset.resolve()):
            raise ValueError("Dataset path escapes declared root")
        return path

    def physical_values(self,task_id):
        from .packing_values import values
        return values(self,task_id)

    def annotation_source(self, task_id, episode_id=None):
        from .packing_annotation import source
        with self._episode_lock:
            return source(self,task_id,episode_id)

    def signoff_stages(self, task_id):
        return ("S2", "S3", "S4", "S5", "S6")

    def analysis_stages(self, task_id):
        return tuple(stage.id for stage in SKILL_STAGES[:-1])

    def analysis(self, task_id, stage_id, item=None):
        if stage_id in ("S0", "S1"):
            from .packing_setup import PackingSetup
            try:
                self.validate_documents(task_id)
            except KeyError:
                # A card with broken YAML may disappear from the task index.
                folder = getattr(self,"_known_task_folders",{}).get(task_id)
                if folder is None and task_id == self.episode_task:
                    candidates = [p.parent for root in self.folders for p in root.glob("*/task_card.yaml") if p.parent not in self._known_task_folders.values()]
                    if len(candidates) == 1:
                        folder = candidates[0]
                if folder is not None:
                    card = folder / "task_card.yaml"
                    try:
                        data = safe_load(card.read_text())
                        if not isinstance(data,dict) or not isinstance(data.get("task"),dict) or not isinstance(data["task"].get("id"),str):
                            raise ValueError("Expected task.id")
                    except (ValueError,OSError,yaml.YAMLError) as exc:
                        raise InvalidDocument(str(card.relative_to(self.ws.root)),"task.id",str(exc)) from exc
                raise
            return PackingSetup(self, task_id).analysis(stage_id, item)
        if stage_id not in ("S2", "S3", "S4", "S5", "S6", "S7"):
            raise NotSupported(stage_id)
        from .packing_analysis import PackingAnalysis
        return PackingAnalysis(self, task_id).analysis(stage_id, item)

    def analysis_media_path(self, task_id, stage_id, media_id):
        if stage_id in ("S0", "S1"):
            from .packing_setup import PackingSetup
            setup = PackingSetup(self, task_id)
            setup.analysis(stage_id, None)
            return setup.media[media_id]
        from .packing_analysis import PackingAnalysis
        analysis = PackingAnalysis(self, task_id)
        if stage_id == "S2":
            item = media_id.split(":", 1)[0]
        elif stage_id == "S4" and ":" in media_id:
            item = media_id.rsplit(":", 1)[0].replace("~", "/")
        elif stage_id == "S7":
            item = None
        elif stage_id == "S6":
            item = media_id.split(":", 1)[0]
        else:
            raise KeyError(media_id)
        view = analysis.analysis(stage_id, item)
        for block in view.blocks:
            if block.get("media_id") == media_id:
                return self.ws.root / block["source"][0]["file"]
        raise KeyError(media_id)

    def media_roots(self):
        return (self.dataset,)

    def analysis_media_roots(self, task_id, stage_id=None):
        from .packing_analysis import PackingAnalysis
        from .packing_late import late_folders
        analysis = PackingAnalysis(self, task_id)
        if stage_id in ("S0", "S1"):
            setup_root = analysis.path("setup_episodes", self.episode_runs if task_id == self.episode_task else None)
            return (self.dataset, *((setup_root,) if setup_root else ()))
        return (self.episode_runs, *analysis.check_dirs, *late_folders(analysis))

    def media_path(self, task_id, ep_id, media_id):
        self._check_episode_task(task_id)
        info, entries = self._episode_metadata()
        index, _, _ = entries[ep_id]
        if info["features"].get(media_id, {}).get("dtype") != "video":
            raise KeyError(media_id)
        return self._dataset_path(info, index, "video_path", video_key=media_id)

    def get_episode(self, task_id, ep_id):
        import os
        import zipfile
        import numpy as np
        import pandas as pd
        from .packing_segment import segment
        info, row = self._episode(task_id, ep_id)
        self.validate_documents(task_id)
        card_path = self._tasks()[task_id] / "task_card.yaml"
        card = safe_load(card_path.read_text())
        phases = card.get("phases", [])
        for i, phase in enumerate(phases):
            if not isinstance(phase.get("id"), str):
                raise self._episode_error(card_path, f"phases[{i}].id", "expected a phase id")
            for j, step in enumerate(phase.get("steps", [])):
                if not isinstance(step.get("id"), str):
                    raise self._episode_error(card_path, f"phases[{i}].steps[{j}].id", "expected a step id")
        path = self._dataset_path(info, row.index, "data_path")
        try:
            data = pd.read_parquet(path, columns=["observation.state", "action"])
        except (OSError, ValueError, TypeError) as exc:
            raise self._episode_error(path, None, str(exc)) from exc
        names = info["features"]["observation.state"]["names"]
        if names and isinstance(names[0], list):
            names = names[0]
        action_names = info["features"]["action"]["names"]
        if action_names and isinstance(action_names[0], list):
            action_names = action_names[0]
        def array(column, declared):
            try:
                values = np.stack(data[column]).astype(float)
                if values.shape != (row.frames, len(declared)) or not values.size or not np.isfinite(values).all():
                    raise ValueError("expected finite array matching frame count and signal names")
                return values
            except (ValueError, TypeError, KeyError) as exc:
                raise InvalidDocument(str(path.relative_to(self.dataset.resolve())), column, str(exc)) from exc

        state = array("observation.state", names)
        action = array("action", action_names)[:, [action_names.index(name) for name in names]]
        stride = max(1, (len(state)+399)//400)
        groups = [dict(id="all", label="All joints", display_label=label("All joints", "所有關節"), names=names)]
        for prefix, en, zh in (("openarm_left", "Left arm", "左臂"), ("openarm_right", "Right arm", "右臂"),
                               ("L_", "Left hand", "左手"), ("R_", "Right hand", "右手")):
            group = [name for name in names if name.startswith(prefix)]
            if group:
                groups.append(dict(id=prefix, label=en, display_label=label(en, zh), names=group))
        cameras = [dict(id=key, label=key.rsplit(".", 1)[-1], media_id=key)
                   for key, feature in info["features"].items() if feature.get("dtype") == "video"]
        run_path, run = self._episode_index.get(row.index, (None, {}))
        events = [dict(frame=e["step"], node=e["node"], outcome=e.get("outcome"),
                       detail=e.get("details", {k:v for k,v in e.items() if k not in ("step","node","outcome")}))
                  for e in run.get("graph_run", {}).get("events", [])]
        steps = []
        if (run_path and run_path.with_suffix(".npz").is_file() and "R_thumb_cmc_pitch" in names
                and (not row.tags or any("pinch" in tag for tag in row.tags))):
            trace_path = run_path.with_suffix(".npz")
            try:
                with np.load(trace_path) as trace:
                    position = trace["right_eef_pos"]
                    if position.shape != (len(state), 3) or not np.isfinite(position).all():
                        raise ValueError("expected one xyz position per frame")
            except (OSError, ValueError, KeyError, TypeError, zipfile.BadZipFile) as exc:
                raise InvalidDocument(os.path.relpath(trace_path, self.dataset),
                                      "right_eef_pos", str(exc)) from exc
            steps = segment(state[:, names.index("R_thumb_cmc_pitch")], position[:, 2], phases)
        phase_segments = []
        for step in steps:
            index = step["phase_index"]
            if phase_segments and phase_segments[-1]["phase_index"] == index:
                phase_segments[-1]["end"] = step["end"]
            else:
                phase_segments.append(dict(id=phases[index]["id"], label=phases[index]["id"],
                                           start=step["start"], end=step["end"], phase_index=index,
                                           slots=None, rule="Inferred from heuristic step boundaries"))
        from .packing_annotation import CAMERAS, step_label
        from .packing_setup import EFFECTORS, ACTIONS, object_name, phase_name
        for part in phase_segments:
            part["display_label"] = phase_name(part["label"])
        for part in steps:
            slots = part.get("slots") or {}
            verb = slots.get("action")
            short = step_label(verb, slots.get("object"))
            if short:
                part["display_label"] = short
            part["display_slots"] = dict(effector=label(slots.get("effector"), EFFECTORS.get(slots.get("effector"), slots.get("effector"))),
                                         action=label(verb, ACTIONS.get(verb, verb)),
                                         object=object_name(slots["object"]) if slots.get("object") else None)
        for camera in cameras:
            camera["display_label"] = CAMERAS.get(camera["label"], camera["label"])
        inferred = label("Inferred", "推測")
        tiers = [dict(id="phases", label="Phases", source="heuristic", segments=phase_segments, display_label=label("Phases", "階段"), display_source=inferred),
                 dict(id="steps", label="Steps", source="heuristic", segments=steps, display_label=label("Steps", "步驟"), display_source=inferred)]
        return Episode(row, cameras, dict(names=names, groups=groups, default_group=groups[-1]["id"],
                       stride=stride, state=state[::stride].tolist(), action=action[::stride].tolist()),
                       tiers, events, dict(source=str(path.relative_to(self.dataset.resolve())),
                                          run_source=run_path.name if run_path else None, flow=row.tags,
                                          graph=run.get("graph_run", {}).get("graph"),
                                          wall_s=run.get("wall_s"), dr=run.get("dr"),
                                          phases=[p["id"] for p in phases]))
