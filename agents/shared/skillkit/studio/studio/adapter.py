from abc import ABC, abstractmethod
from .model import *

class NotSupported(Exception):
    pass

class InvalidDocument(Exception):
    def __init__(self, file, path, message):
        super().__init__(message)
        self.file, self.path = file, path


class GenerationError(ValueError):
    def __init__(self, file, path, message, status):
        super().__init__(message)
        self.file, self.path, self.status = file, path, status


class Adapter(ABC):
    name: str
    title: str
    description: str = ""

    @abstractmethod
    def capabilities(self) -> Capabilities: ...
    @abstractmethod
    def list_tasks(self) -> list[TaskSummary]: ...
    @abstractmethod
    def stages(self, task_id: str) -> list[StageDef]: ...
    @abstractmethod
    def stage_states(self, task_id: str) -> list[StageState]: ...
    @abstractmethod
    def documents(self, task_id: str) -> list[DocumentRef]: ...
    def validate_documents(self, task_id: str):
        pass

    def readiness(self, task_id: str) -> Readiness:
        raise NotSupported()

    def stage_readiness(self, task_id: str, stage_id: str):
        if stage_id == "S0":
            return self.readiness(task_id).to_dict()
        raise NotSupported(stage_id)

    def generate_stage(self, task_id: str, stage_id: str):
        raise NotSupported(stage_id)

    def check(self, task_id: str, doc_id: str, text: str | None = None) -> CheckReport:
        raise NotSupported()
    def results(self, task_id: str) -> list[ResultRow]:
        raise NotSupported()
    def runs(self, task_id: str) -> list[RunInfo]:
        return []
    def run_events(self, run_id: str, after: int = 0) -> list[RunEvent]:
        raise NotSupported()
    def launch(self, task_id: str, stage_id: str, spec: dict) -> RunInfo:
        raise NotSupported()
    def stop(self, run_id: str) -> RunInfo:
        raise NotSupported()

    def has_episodes(self, task_id: str) -> bool:
        try:
            return self.capabilities().episodes and bool(self.list_episodes(task_id, {"limit": 1}))
        except NotSupported:
            return False
        except Exception:
            # Keep navigation available so catalog errors surface in the viewer.
            return True

    def list_episodes(self, task_id: str, query: dict) -> list[EpisodeSummary]:
        raise NotSupported()

    def get_episode(self, task_id: str, ep_id: str) -> Episode:
        raise NotSupported()

    def media_path(self, task_id: str, ep_id: str, media_id: str):
        raise NotSupported()

    def annotation_source(self, task_id, episode_id=None):
        raise NotSupported("annotation")

    def physical_values(self, task_id):
        raise NotSupported("values")

    def signoff_stages(self, task_id):
        """Stage ids that a person judges and signs off."""
        return ()

    def analysis_stages(self, task_id):
        """Stage ids that `analysis` supports; None when unknown."""
        return None

    def analysis(self, task_id, stage_id, item=None) -> AnalysisView:
        raise NotSupported(stage_id)

    def analysis_media_path(self, task_id, stage_id, media_id):
        raise NotSupported(stage_id)

    def analysis_media_roots(self, task_id, stage_id=None):
        return self.media_roots()

    def direction_terms(self):
        return ()

    def media_roots(self):
        return ()

def filter_episodes(rows, query):
    text = query.get("text", "").casefold()
    outcome = query.get("outcome", "")
    outcome = {"passed": "success", "failed": "failure"}.get(outcome, outcome)
    offset, limit = query.get("offset", 0), query.get("limit", 100)
    if type(offset) is not int or type(limit) is not int or offset < 0 or limit < 0:
        raise ValueError("Invalid episode paging")
    return [row for row in rows if
            (not text or text in f"{row.label} {row.task} {row.task_short or ''} {row.seed}".casefold())
            and (not query.get("task") or row.task == query["task"])
            and (not outcome or outcome == "all" or
                 outcome == {True: "success", False: "failure", None: "unknown"}[row.success])
            ][offset:offset + limit]
