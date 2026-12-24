import json
import random
import threading
import tempfile
import uuid
from dataclasses import replace
from pathlib import Path
from ..adapter import Adapter, filter_episodes, InvalidDocument, NotSupported
from ..model import *
from ..proposals import now
from ..workspace import Workspace

class Toybench(Adapter):
    name = "toybench"
    title = "Toy benchmark"
    description = "Fixture adapter for simulated benchmark runs."

    def __init__(self, workspace: Workspace, config: dict) -> None:
        self.root = workspace.root
        self.folder = self.root / config.get("path", workspace.resolve("skill_studio") / "tests/fixtures/toybench")
        self.active = {}
        self.events = {}
        self.cancel = {}
        self.lock = threading.RLock()

    def annotation_source(self,task_id,episode_id=None):
        self.stages(task_id)
        episode_id=episode_id or "0"
        if episode_id not in ("0","1"):
            raise InvalidDocument("benchmark.json","episode","Unknown demo")
        label=lambda en,zh:dict(en=en,zh=zh)
        return dict(demo=dict(id=episode_id,viewer_id=episode_id,label="Sample "+episode_id,episodes=[dict(id=str(i),viewer_id=str(i),label="Sample "+str(i)) for i in range(2)],fps=10,frames=10,media=[],used_for="Simulated episode "+episode_id),durations={"move":[.9,.9]},
                    signals=[dict(id="height",label=label("Height","高度"),unit="mm",values=list(range(10)))],
                    phases=[dict(id="move",label="Move",display_label=label("Move","移動"),text="Raise the block",end=9,
                        steps=[dict(id="raise",label="Raise",display_label=label("Raise","抬高"),display_event=label("Height threshold","高度門檻"),text="Raise block",effector="arm",action="raise",object="block",end=9,event="Height threshold")],
                        condition=dict(metric="height",op="ge",limit=5),author="signals",confirmed=False,source_phase="move",timeout_s=2)],
                    anchors=[dict(frame=5,name="Threshold",display_name=label("Threshold","門檻"))],metrics=[dict(id="height",phase="move",label=label("Height","高度"),
                        unit="mm",op="ge",limit=5,event=label("Last frame","最後一格"),values=[9,7],episode_ids=["0","1"],keywords=["height","高度"])],
                    claims=[],objects=[dict(id="block",label=label("Block","方塊"))],effectors=[dict(id="arm",label=label("Arm","手臂"))],sources=[str(self.folder/"benchmark.json")],missing=[])

    def physical_values(self,task_id):
        self.stages(task_id)
        return dict(groups=[dict(label=dict(en="Sample object",zh="示例物件"),rows=[dict(id="width",label=dict(en="Width",zh="寬度"),
            path=None,card=None,simulator=10,unit="mm",source=str(self.folder/"benchmark.json"),note=dict(en="Fixture",zh="測試資料"),simulator_text=dict(en="10 mm",zh="10 mm"),accept=False,measurable=False,
            real=None,measure=dict(en="Measure with a ruler",zh="用尺量"),state="empty")])])

    def capabilities(self) -> Capabilities:
        return Capabilities(True, True, True, True, True, True, True, True)

    def _tasks(self):
        return json.loads((self.folder / "benchmark.json").read_text())

    def list_tasks(self) -> list[TaskSummary]:
        return [TaskSummary(t, t.replace("_", " ").title(), "benchmark", "setup", self.stage_states(t)[0].status) for t in self._tasks()]

    def stages(self, task_id: str) -> list[StageDef]:
        if task_id not in self._tasks():
            raise KeyError(task_id)
        return [StageDef("setup", "Configure", "Valid config", "Configuration", "Configure"),
                StageDef("evaluate", "Evaluate policies", "Complete episodes", "Run events", "Evaluate"),
                StageDef("report", "Compare checkpoints", "Review scores", "Results", "Report")]

    def documents(self, task_id: str) -> list[DocumentRef]:
        self.stages(task_id)
        return [DocumentRef("config", "Evaluation configuration", str((self.folder / (task_id + ".json")).relative_to(self.root)), "json", "setup", True)]

    def check(self, task_id: str, doc_id: str, text: str | None = None) -> CheckReport:
        ref = self.documents(task_id)[0]
        if doc_id != ref.id:
            raise KeyError(doc_id)
        try:
            if text is None:
                data = json.loads((self.root / ref.path).read_text())
            else:
                with tempfile.TemporaryDirectory() as directory:
                    preview = Path(directory) / "config.json"
                    preview.write_text(text)
                    data = json.loads(preview.read_text())
            valid = (type(data["episodes"]) is int and 1 <= data["episodes"] <= 1000
                     and isinstance(data["seeds"], list) and bool(data["seeds"])
                     and all(type(s) is int for s in data["seeds"])
                     and 0 <= data["threshold"] <= 1)
            return CheckReport(valid, [] if valid else ["Invalid episode count, seeds or threshold"])
        except (ValueError, TypeError, KeyError) as exc:
            return CheckReport(False, [str(exc)])

    def validate_documents(self, task_id):
        ref = self.documents(task_id)[0]
        try:
            data = json.loads((self.root / ref.path).read_text())
        except (OSError, ValueError) as exc:
            raise InvalidDocument(ref.path, None, str(exc)) from exc
        if not isinstance(data, dict):
            raise InvalidDocument(ref.path, None, "expected a mapping")

    def readiness(self, task_id: str) -> Readiness:
        ref = self.documents(task_id)[0]
        data = json.loads((self.root / ref.path).read_text())
        if not isinstance(data, dict):
            data = {}
        items = []
        for key, valid in (
            ("episodes", type(data.get("episodes")) is int and 1 <= data["episodes"] <= 1000),
            ("seeds", isinstance(data.get("seeds"), list) and bool(data["seeds"])
             and all(type(seed) is int for seed in data["seeds"])),
            ("threshold", isinstance(data.get("threshold"), (int, float)) and 0 <= data["threshold"] <= 1)):
            if not valid:
                items.append(ReadinessItem("required", key, "Missing or invalid value",
                                           "Evaluate needs a valid configuration.", "answer"))
        if data.get("suggested"):
            items.append(ReadinessItem("confirm", "suggested", str(data["suggested"]),
                                       "Evaluate needs a confirmed threshold.", "accept_or_change"))
        required = sum(item.level == "required" for item in items)
        confirm = len(items) - required
        return Readiness(not items, required, confirm,
                         [ReadinessSection("config", "Configuration", required, confirm, items)])

    def stage_readiness(self, task_id, stage_id):
        if stage_id in ("setup", "evaluate"):
            return self.readiness(task_id).to_dict()
        return super().stage_readiness(task_id, stage_id)

    def stage_states(self, task_id: str) -> list[StageState]:
        check = self.check(task_id, "config")
        runs = self.runs(task_id)
        status = runs[-1].state if runs else "not_started"
        ready = check.ok and self.readiness(task_id).ready
        return [StageState("setup", "passed" if ready else "needs_human" if check.ok else "failed", "Configuration check"),
                StageState("evaluate", {"running": "in_progress", "stopped": "needs_human"}.get(status, status) if ready else "locked", status if ready else "Setup is not complete"),
                StageState("report", "needs_human", "Review checkpoint results")]

    def results(self, task_id: str) -> list[ResultRow]:
        self.stages(task_id)
        return [ResultRow(**row) for row in json.loads((self.folder / "results.json").read_text())[task_id]]

    def runs(self, task_id: str) -> list[RunInfo]:
        self.stages(task_id)
        with self.lock:
            return [replace(r) for r in self.active.values() if r.task_id == task_id]

    def run_events(self, run_id: str, after: int = 0) -> list[RunEvent]:
        with self.lock:
            return [e for e in self.events[run_id] if e.seq > after]

    def launch(self, task_id: str, stage_id: str, spec: dict) -> RunInfo:
        self.stages(task_id)
        if stage_id != "evaluate":
            raise ValueError("Launch requires evaluate stage")
        if not self.readiness(task_id).ready:
            raise ValueError("Setup is not complete")
        total, delay, seed = spec.get("episodes", 5), spec.get("delay", .2), spec.get("seed", 0)
        if type(total) is not int or not 1 <= total <= 1000 or not 0 <= delay <= 10 or type(seed) is not int:
            raise ValueError("Invalid run specification")
        rid = uuid.uuid4().hex
        run = RunInfo(rid, task_id, stage_id, "running", 0, total, now(), None, "Fixture evaluation")
        cancel = threading.Event()
        with self.lock:
            self.active[rid], self.events[rid], self.cancel[rid] = run, [], cancel
        def work():
            rng = random.Random(seed)
            successes = 0
            for i in range(total):
                if cancel.wait(delay):
                    break
                with self.lock:
                    if cancel.is_set():
                        break
                    success = rng.random() >= .2
                    successes += success
                    run.done = i + 1
                    self.events[rid].append(RunEvent(i+1, rid, now(), "episode", f"Episode {i+1}", {"success": success, "done": run.done}))
            with self.lock:
                run.state = "stopped" if cancel.is_set() else "passed" if successes / total >= .5 else "failed"
                run.ended_at = now()
        threading.Thread(target=work, daemon=True).start()
        return replace(run)

    def stop(self, run_id: str) -> RunInfo:
        with self.lock:
            run = self.active[run_id]
            if run.state == "running":
                self.cancel[run_id].set()
                run.state, run.ended_at = "stopped", now()
            return replace(run)

    def list_episodes(self, task_id, query):
        self.stages(task_id)
        rows = [EpisodeSummary(str(i), i, f"Episode {i}", task_id, i, 100, 10,
                               i != 2, 1, []) for i in range(3)]
        return filter_episodes(rows, query)

    def get_episode(self, task_id, ep_id):
        import math
        summary = next((row for row in self.list_episodes(task_id, {}) if row.id == ep_id), None)
        if summary is None:
            raise KeyError(ep_id)
        names = ["x", "y", "z", "grip"]
        state = [[math.sin(i / 10 + j) for j in range(4)] for i in range(summary.frames)]
        action = [[v + .1 for v in row] for row in state]
        return Episode(summary, [{"id": name, "label": name, "media_id": name}
                                 for name in ("front", "side")],
                       dict(names=names, groups=[dict(id="all", label="All", names=names)],
                            default_group="all", stride=1, state=state, action=action),
                       [dict(id="phases", label="Phases", source="annotated",
                             segments=[dict(id="reach", label="Reach", start=0, end=100,
                                            phase_index=0, slots=None, rule="Fixture annotation")])],
                       [], dict(source="Fixture"))

    def media_roots(self):
        return (self.folder / "media",)

    def media_path(self, task_id, ep_id, media_id):
        self.get_episode(task_id, ep_id)
        if media_id not in ("front", "side"):
            raise KeyError(media_id)
        return self.folder / "media" / (media_id + ".mp4")

    def analysis(self, task_id, stage_id, item=None):
        self.stages(task_id)
        if stage_id != "report":
            raise NotSupported(stage_id)
        if item not in (None, "config"):
            raise KeyError(item)
        ref = self.documents(task_id)[0]
        self.validate_documents(task_id)
        data = json.loads((self.root / ref.path).read_text())
        source = [dict(file=ref.path, path="$")]
        def b(id, **fields):
            return dict(id=id, type=id, title=id, source=source, **fields)
        for field, valid in (
            ("seeds", isinstance(data.get("seeds"), list) and bool(data["seeds"]) and all(type(v) is int for v in data["seeds"])),
            ("threshold", type(data.get("threshold")) in (int, float) and 0 <= data["threshold"] <= 1),
            ("episodes", type(data.get("episodes")) is int and 1 <= data["episodes"] <= 1000),
        ):
            if not valid:
                raise InvalidDocument(ref.path, field, "Missing or invalid configuration field")
        seeds = data["seeds"]
        return AnalysisView(stage_id, "Configuration analysis", "", [
            dict(id="config", label="Configuration", group="", status="", note="")], "config", [
            b("text", text="Fixture configuration"),
            b("kv", rows=[dict(label=k, value=v) for k,v in data.items()]),
            b("table", columns=[dict(label="Seed", numeric=True)], rows=[dict(values=[s]) for s in seeds]),
            b("image", media_id=None, caption="No clip recorded", tag="", status="not_run"),
            b("graph", nodes=[dict(id="config", label="Configuration", role="start", components=[], outcomes=[], detail="")], edges=[]),
            b("distribution", rows=[dict(label="Seeds", values=[dict(id=str(s), value=s, highlight=False) for s in seeds])],
              unit="", threshold=dict(value=data["threshold"], label="Threshold", direction="le")),
            b("motion_path", points=[dict(label="Threshold", detail="", height_m=data["threshold"])], reference_lines=[]),
            b("checklist", items=[dict(label="Configuration", state="passed" if self.check(task_id,"config").ok else "failed", note="Configuration check")]),
            b("flow", steps=[dict(label="Evaluate", detail=data["episodes"])]),
            b("matrix", columns=["Trial"], rows=[dict(label="Fixture", cells=[dict(k=0,n=0,state="not_run")],note="")]),
            b("items", items=[dict(title="Fixture",text="Review configuration",status="open",tag="",author="not_recorded",media_ids=[],source=source)]),
            b("signatures", groups=[dict(title="Fixture",seeds=[],root="",count=0,selected=True)]),
            b("trace", entries=[dict(node="config",outcome="ready",failed=False)],steps=1),
            b("intervals", rows=[dict(label="Fixture",seeds=[],k=0,n=0,lower=0,upper=1,gate=None)]),
            b("drawing",unit="m",axes=["x","y"],bounds=[[0,1],[0,1]],shapes=[],scale_bar=.1),
            b("ranges",unit="°",rows=[]),
            b("timeline",unit="s",end=1,lanes=[],reference_lines=[]),
            b("media_cards",cards=[]),
            b("check",check_id="config",state="not_run",readout=dict(text="Fixture",tone="info"),method="Fixture",pass_if="Fixture",threshold_to_confirm=False,learned_from="Fixture"),
            b("axes", rows=[dict(label="Fixture",effect=0,p=1,terciles=["0/0"]*3,significant=False)])])
