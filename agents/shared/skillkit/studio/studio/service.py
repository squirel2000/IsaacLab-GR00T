from contextlib import ExitStack
import difflib
import json
import shutil
import threading
import uuid
from pathlib import Path
import yaml
from .yamledit import safe_load
from .adapter import Adapter, NotSupported
from .comments import CommentStore, HeldDirection, direction_reasons, validate_text
from .media import MediaCache
from .model import Proposal, CheckReport
from .proposals import ProposalStore, atomic_write, now, sha
from .signoff import Signoffs
from .yamledit import card_add, edit_field, replace_field, comment_help

class Conflict(Exception):
    pass

class StudioService:
    def __init__(self, adapter: Adapter, state_dir: Path, repo_root: Path, config: dict | None = None) -> None:
        self.adapter = adapter
        self.root = Path(repo_root).resolve()
        self.store = ProposalStore(Path(state_dir).resolve())
        self.comments = CommentStore(self.store.directory)
        self.signoffs = Signoffs(self.store.directory, self.root)
        self.config = config or {}
        self.lock = threading.RLock()
        from .annotation import Annotations
        self.annotations = Annotations(self)
        self.media_cache = MediaCache(state_dir, self.config.get("media", {}))

    def list_comments(self, task_id=None, status=None, stage=None):
        if task_id is not None:
            if task_id not in {t.id for t in self.adapter.list_tasks()}:
                raise KeyError(task_id)
            if stage is not None and stage not in {s.id for s in self.adapter.stages(task_id)}:
                raise KeyError(stage)
        if status not in (None, "open", "picked_up", "resolved"):
            raise ValueError("Invalid comment status")
        return [t for t in self.comments.list() if
                (task_id is None or t["task_id"] == task_id) and
                (stage is None or t["stage_id"] == stage) and
                (status is None or t["status"] == status)]

    def create_comment(self, task_id, stage_id, item, kind, text, item_label=None):
        if not isinstance(stage_id, str) or (item is not None and not isinstance(item, str)):
            raise ValueError("Invalid anchor")
        if any(v is not None and (not isinstance(v, str) or len(v) > 200) for v in (item, item_label)):
            raise ValueError("Anchor item and label must be at most 200 characters")
        self.list_comments(task_id, stage=stage_id)
        validate_text(text)
        if kind not in ("comment", "direction"):
            raise ValueError("Invalid comment kind")
        if kind == "direction":
            reasons = direction_reasons(text, self.adapter.direction_terms())
            if reasons:
                raise HeldDirection(reasons)
        return self.comments.append(uuid.uuid4().hex, "human", [
            dict(event="created", task_id=task_id, stage_id=stage_id, item=item, item_label=item_label if isinstance(item_label,str) else None, kind=kind, text=text)])

    def reply_comment(self, id, text, author="human", proposal_id=None, pickup=False):
        validate_text(text)
        thread = next((t for t in self.comments.list() if t["id"] == id), None)
        if thread is None:
            raise KeyError(id)
        if proposal_id is not None:
            proposal = self.store.get(proposal_id)
            if proposal.task != thread["task_id"]:
                raise ValueError("Proposal belongs to another task")
        events = []
        if pickup and thread["status"] == "open":
            events.append(dict(event="picked_up"))
        events.append(dict(event="replied", text=text, proposal_id=proposal_id))
        return self.comments.append(id, author, events)

    def resolve_comment(self, id, author="human"):
        return self.comments.append(id, author, [dict(event="resolved")])

    def reopen_comment(self, id):
        return self.comments.append(id, "human", [dict(event="reopened")])

    def info(self) -> dict:
        return {"name": self.adapter.name, "title": self.adapter.title,
                "description": self.adapter.description,
                "capabilities": self.adapter.capabilities().to_dict()}

    def list_tasks(self) -> list:
        from .adapter import InvalidDocument
        rows=[]
        for t in self.adapter.list_tasks():
            row={**t.to_dict(),"has_episodes":self.adapter.has_episodes(t.id)}
            reason=None
            if any(stage.id=="S0" for stage in self.adapter.stages(t.id)):
                try:
                    reason=self.annotations.gate(t.id)
                except InvalidDocument:
                    reason=dict(code="annotation_invalid",en="Annotation source needs correction",zh="示範標記來源需要修正")
                if reason:
                    row.update(current_stage="S0",status="needs_human",annotation_reason=reason)
            if not reason and (t.current_stage in self.adapter.signoff_stages(t.id) or self.signoffs.current(t.id)):
                current = next((s for s in self._states(t.id).items() if s[1]["status"] != "passed"), None)
                last = self.adapter.stages(t.id)[-1].id
                row.update(current_stage=current[0] if current else last, status=current[1]["status"] if current else "passed")
            rows.append(row)
        return rows

    def _states(self, task_id: str, reason=None, preflight=True) -> dict:
        """Stage states in lifecycle order, with the annotation gate and the sign-offs applied."""
        states = {s.stage_id: s.to_dict() for s in self.adapter.stage_states(task_id)}
        if reason and "S0" in states:
            states["S0"].update(status="needs_human",summary=reason)
            if "S1" in states and not preflight:
                states["S1"].update(status="locked",summary=reason)
        order = [s.id for s in self.adapter.stages(task_id)]
        self.signoffs.apply(task_id, order, self.adapter.signoff_stages(task_id), states)
        return {id: states[id] for id in order}

    def sign_off(self, task_id: str, stage_id: str, body: dict) -> dict:
        """Record that a person judged the stage as passed. HTTP only: agents have no such tool."""
        by, note = body.get("by"), body.get("note") or ""
        if not isinstance(by, str) or not by.strip() or not isinstance(note, str):
            raise ValueError("Sign-off requires a name")
        state = self._signable(task_id, stage_id)
        if state["signoff"]["waits_for"] or state["status"] == "failed":
            raise Conflict(f"{state['signoff']['waits_for'] or stage_id} is not passed")
        self.signoffs.append(event="signed", task_id=task_id, stage_id=stage_id, by=by.strip(), note=note.strip(),
                             evidence=self.signoffs.evidence(body.get("evidence")))
        return self._signable(task_id, stage_id)

    def withdraw_signoff(self, task_id: str, stage_id: str, body: dict) -> dict:
        by = body.get("by")
        if not isinstance(by, str) or not by.strip():
            raise ValueError("Sign-off requires a name")
        if self._signable(task_id, stage_id)["signoff"]["record"] is None:
            raise Conflict("Stage is not signed off")
        self.signoffs.append(event="withdrawn", task_id=task_id, stage_id=stage_id, by=by.strip())
        return self._signable(task_id, stage_id)

    def _signable(self, task_id, stage_id):
        state = next((s for s in self.get_task(task_id)["stages"] if s["id"] == stage_id), None)
        if state is None:
            raise KeyError(stage_id)
        if "signoff" not in state:
            raise NotSupported("sign-off of " + stage_id)
        return state

    def get_task(self, task_id: str) -> dict:
        task = next((t for t in self.list_tasks() if t["id"] == task_id), None)
        if task is None:
            raise KeyError(task_id)
        docs = self.adapter.documents(task_id)
        for doc in docs:
            self._path(doc.path)
        reason = None
        if any(s.id == "S0" for s in self.adapter.stages(task_id)):
            from .adapter import InvalidDocument
            try:
                reason = self.annotations.gate(task_id)
            except InvalidDocument as exc:
                reason = dict(code="annotation_invalid",en=f"{exc.file} > {exc.path}: {exc}",zh=f"{exc.file} > {exc.path}: {exc}")
            if reason:
                task.update(current_stage="S0",status="needs_human")
        states = self._states(task_id, reason, any(d.stage_id=="S1" for d in docs))
        supported = self.adapter.analysis_stages(task_id)
        return {**task, "capabilities": {**self.info()["capabilities"], "episodes": task["has_episodes"]}, "stages": [
            {**s.to_dict(), **states[s.id], "documents": [d.to_dict() for d in docs if d.stage_id == s.id],
             "analysis": supported is None or s.id in supported}
            for s in self.adapter.stages(task_id)]}

    def _path(self, name: str) -> Path:
        path = Path(name)
        if path.is_absolute() or ".." in path.parts:
            raise ValueError("Document path must be relative and inside repository")
        resolved = (self.root / path).resolve()
        if not resolved.is_relative_to(self.root):
            raise ValueError("Document path escapes repository")
        return resolved

    def _document(self, task_id: str, doc_id: str):
        ref = next((d for d in self.adapter.documents(task_id) if d.id == doc_id), None)
        if ref is None:
            raise KeyError(doc_id)
        return ref, self._path(ref.path)

    def read_document(self, task_id: str, doc_id: str) -> dict:
        ref, path = self._document(task_id, doc_id)
        text = path.read_bytes().decode()
        data, help_text = None, {}
        if ref.format in ("yaml", "json"):
            try:
                data = json.loads(text) if ref.format == "json" else safe_load(text)
                help_text = comment_help(text)
            except (ValueError, yaml.YAMLError):
                pass
        return {"ref": ref.to_dict(), "text": text, "sha256": sha(text), "data": data, "help": help_text}

    def _guard(self, capability: str) -> None:
        if not getattr(self.adapter.capabilities(), capability):
            raise NotSupported(capability)

    def _check(self, task_id: str, doc_id: str, text=None) -> dict:
        ref, _ = self._document(task_id, doc_id)
        if not ref.check:
            return CheckReport(True, warnings=["No checker configured"]).to_dict()
        self._guard("check")
        try:
            report = self.adapter.check(task_id, doc_id, text).to_dict()
            root = str(self.root)+"/"
            return {key: [line.replace(root, "") for line in value] if isinstance(value, list) else value for key, value in report.items()}
        except (ValueError, TypeError, KeyError, AttributeError, OSError, yaml.YAMLError) as exc:
            return CheckReport(False, [str(exc)]).to_dict()

    def run_check(self, task_id: str, doc_id: str) -> dict:
        return self._check(task_id, doc_id)

    def get_readiness(self, task_id: str) -> dict:
        self._guard("readiness")
        result=self.adapter.readiness(task_id).to_dict()
        if any(s.id=="S0" for s in self.adapter.stages(task_id)):
            reason=self.annotations.gate(task_id)
            if reason:
                result["ready"]=False
                result["annotation_reason"]=reason
        return result

    def stage_readiness(self, task_id, stage_id):
        self._guard("readiness")
        return self.get_readiness(task_id) if stage_id=="S0" else self.adapter.stage_readiness(task_id, stage_id)

    def generate_stage(self, task_id, stage_id):
        self._guard("edit")
        if stage_id == "S1":
            reason = self.annotations.gate(task_id)
            if reason:
                from .adapter import GenerationError
                error=GenerationError("annotation", "phases", reason["en"], 409)
                error.reason=reason
                raise error
        # Read first: a change made while the text is generated then shows as a conflict.
        current = {d.id: self.read_document(task_id, d.id) for d in self.adapter.documents(task_id) if d.stage_id == stage_id}
        ref, text, *replaced = self.adapter.generate_stage(task_id, stage_id)
        if ref.id in current:
            # Inputs brought up to date: an ordinary change of the existing document.
            note = "Update inputs from the previous stage"
            if replaced and replaced[0]:
                note = "Update inputs from the previous stage; these answers are replaced: " + "; ".join(replaced[0])
            return self._propose(task_id, ref.id, current[ref.id], text, "skillkit", note)
        old = dict(ref=ref.to_dict(), text="", sha256=None)
        return self._propose(task_id, ref.id, old, text, "skillkit", "Generate stage document", creation_stage=stage_id)

    def list_episodes(self, task_id: str, query: dict | None = None) -> list:
        self._guard("episodes")
        return [row.to_dict() for row in self.adapter.list_episodes(task_id, query or {})]

    def get_episode(self, task_id: str, ep_id: str) -> dict:
        self._guard("episodes")
        return self.adapter.get_episode(task_id, ep_id).to_dict()

    def media_path(self, task_id: str, ep_id: str, media_id: str) -> Path:
        self._guard("episodes")
        path = self.adapter.media_path(task_id, ep_id, media_id).resolve()
        if not any(path.is_relative_to(root.resolve()) for root in self.adapter.media_roots()):
            raise ValueError("Media path escapes declared roots")
        if not path.is_file():
            raise FileNotFoundError(media_id)
        return path

    def analysis(self, task_id, stage_id, item=None):
        view = self.adapter.analysis(task_id, stage_id, item).to_dict()
        if any(card.get("media_kind") == "video_still" for block in view["blocks"] for card in block.get("cards", [])) and not shutil.which(self.media_cache.ffmpeg):
            for block in view["blocks"]:
                for card in block.get("cards", []):
                    if card.get("media_kind") == "video_still":
                        card.update(media_id=None, state="no_data", caption=dict(en="No frame: ffmpeg missing", zh="無影格：缺少 ffmpeg"))
        return view

    def analysis_media_path(self, task_id, stage_id, media_id):
        media = self.adapter.analysis_media_path(task_id, stage_id, media_id)
        still = isinstance(media, tuple)
        declared = media[0] if still else media
        if not declared.is_relative_to(self.root) or ".." in declared.relative_to(self.root).parts:
            raise ValueError("Media path escapes repository")
        path = declared.resolve()
        if not any(path.is_relative_to(root.resolve()) for root in self.adapter.analysis_media_roots(task_id, stage_id)):
            raise ValueError("Media path escapes declared roots")
        if not path.is_file():
            raise FileNotFoundError(media_id)
        if still:
            return self.media_cache.prepare_still(path, media[1])
        if path.suffix.lower() == ".npz":
            return self.media_cache.prepare_frame(path, file=str(declared.relative_to(self.root)))
        if path.suffix.lower() not in (".jpg", ".jpeg", ".png"):
            raise ValueError("Unsupported image format")
        return path

    def results(self, task_id: str) -> list:
        self._guard("results")
        return [r.to_dict() for r in self.adapter.results(task_id)]

    def runs(self, task_id: str) -> list:
        return [r.to_dict() for r in self.adapter.runs(task_id)]

    def run_events(self, run_id: str, after: int = 0) -> list:
        self._guard("live")
        return [e.to_dict() for e in self.adapter.run_events(run_id, after)]

    def run_info(self, run_id: str) -> dict:
        for task in self.list_tasks():
            for run in self.runs(task["id"]):
                if run["id"] == run_id:
                    return run
        raise KeyError(run_id)

    def launch(self, task_id: str, stage_id: str, spec: dict) -> dict:
        self._guard("launch")
        return self.adapter.launch(task_id, stage_id, spec).to_dict()

    def stop(self, run_id: str) -> dict:
        self._guard("stop")
        return self.adapter.stop(run_id).to_dict()

    def _propose(self, task_id, doc_id, old, new_text, author, note, creation_stage=None, annotation_version=None):
        self._guard("edit")
        if not isinstance(new_text, str):
            raise ValueError("Proposal text must be a string")
        ref = old["ref"]
        if ref["format"] == "json":
            json.loads(new_text)
        elif ref["format"] == "yaml":
            safe_load(new_text)
        diff = "".join(difflib.unified_diff(old["text"].splitlines(True), new_text.splitlines(True),
                                             ref["path"], ref["path"]))
        proposal = Proposal(uuid.uuid4().hex, task_id, doc_id, ref["path"], old["sha256"],
                            new_text, diff, author, note, now(), "pending",
                            self.adapter.check(task_id, doc_id, new_text).to_dict() if creation_stage else self._check(task_id, doc_id, new_text),
                            creation_stage=creation_stage,annotation_version=annotation_version)
        self.store.save(proposal)
        return proposal.to_dict()

    def propose_text(self, task_id: str, doc_id: str, new_text: str, author: str, note: str = "") -> dict:
        return self._propose(task_id, doc_id, self.read_document(task_id, doc_id), new_text, author, note)

    def propose_field(self, task_id: str, doc_id: str, path: list, value, author: str, note: str = "") -> dict:
        old = self.read_document(task_id, doc_id)
        return self._propose(task_id, doc_id, old, edit_field(old["text"], path, value), author, note)

    def propose_replacement(self, task_id, doc_id, path, value, author, note=""):
        if not isinstance(path, list) or not path:
            raise ValueError("Replacement requires field path")
        old = self.read_document(task_id, doc_id)
        return self._propose(task_id, doc_id, old, replace_field(old["text"], path, value), author, note)

    def propose_fields(self, task_id: str, doc_id: str, edits: list, author: str, note: str = "") -> dict:
        """Draft one atomic proposal from several byte-preserving scalar edits."""
        if not isinstance(edits, list) or not edits:
            raise ValueError("Edits must be a non-empty list")
        old = self.read_document(task_id, doc_id)
        text = old["text"]
        for edit in edits:
            if not isinstance(edit, dict) or not isinstance(edit.get("path"), list) or "value" not in edit:
                raise ValueError("Each edit requires a path and value")
            # "add" writes a field that the mapping does not have yet.
            if edit.get("add") is True and edit["path"]:
                text = card_add(text, edit["path"][:-1], edit["path"][-1], edit["value"])
            else:
                text = edit_field(text, edit["path"], edit["value"])
        return self._propose(task_id, doc_id, old, text, author, note)

    def answer_question(self, task_id: str, doc_id: str, body: dict, author: str) -> dict:
        """Move one open question, with its answer, to the answered ones."""
        from .adapter import InvalidDocument
        from .yamledit import move_answered
        old = self.read_document(task_id, doc_id)
        questions = old["data"].get("open_questions") if isinstance(old["data"], dict) else None
        index, question, answer = (body.get(key) if isinstance(body, dict) else None for key in ("index", "question", "answer"))
        if not isinstance(answer, str) or not answer.strip():
            raise InvalidDocument(old["ref"]["path"], "open_questions", "An answer is required")
        if not isinstance(questions, list) or type(index) is not int or not 0 <= index < len(questions) or questions[index] != question:
            raise Conflict(f"{old['ref']['path']} > open_questions: the question changed; reload the page")
        return self._propose(task_id, doc_id, old, move_answered(old["text"], index, answer.strip()), author, "Answered an open question")

    def list_proposals(self, task_id: str | None = None, status: str | None = None) -> list:
        return [p.to_dict() for p in self.store.list() if
                (task_id is None or p.task == task_id) and (status is None or p.status == status)]

    def get_proposal(self, id: str) -> dict:
        return self.store.get(id).to_dict()

    def apply_proposal(self, id: str, approved_by: str) -> dict:
        if not isinstance(approved_by, str) or not approved_by.strip():
            raise ValueError("approved_by required")
        with self.lock, ExitStack() as stack:
            self._guard("edit")
            p = self.store.get(id)
            if p.status != "pending":
                raise Conflict("Proposal is not pending")
            if p.annotation_version is not None:
                state_path=stack.enter_context(self.annotations.locked(p.task))
                doc=self.annotations.read_state(state_path)
                if not doc or doc["version"]!=p.annotation_version or doc["proposal"]!=id:
                    p.status="conflict"
                    self.store.save(p)
                    raise Conflict("Annotation changed since proposal")
            if p.base_sha256 is None:
                try:
                    if p.creation_stage == "S1" and self.annotations.gate(p.task):
                        raise ValueError("Annotation changed")
                    ref, generated, *_ = self.adapter.generate_stage(p.task, p.creation_stage)
                    if generated != p.new_text or ref.id != p.doc_id:
                        raise ValueError("Generation sources changed")
                except (ValueError, NotSupported):
                    p.status = "conflict"
                    self.store.save(p)
                    raise Conflict("Document changed since proposal")
                path = self._path(ref.path)
                before = sha(path.read_bytes().decode()) if path.exists() else None
            else:
                ref, path = self._document(p.task, p.doc_id)
                before = sha(path.read_bytes().decode())
            if ref.path != p.path or before != p.base_sha256:
                p.status = "conflict"
                self.store.save(p)
                raise Conflict("Document changed since proposal")
            atomic_write(path, p.new_text)
            try:
                check = self.run_check(p.task, p.doc_id)
            except Exception as exc:
                check = CheckReport(False, [f"{type(exc).__name__}: {exc}"]).to_dict()
            p.status = "applied"
            self.store.save(p)
            self.store.audit({"time": now(), "proposal_id": p.id, "path": p.path,
                              "approved_by": approved_by, "sha_before": before,
                              "sha_after": sha(p.new_text), "check": check})
            return p.to_dict()

    def reverted(self, proposal) -> bool:
        """Whether the file is back at a state from before this proposal was applied (git restore)."""
        try:
            current = sha(self._path(proposal.path).read_bytes().decode())
        except FileNotFoundError:
            return True
        earlier = set()
        for row in self.store.audit_rows():
            if row["path"] == proposal.path:
                earlier.add(row["sha_before"])
                if row["proposal_id"] == proposal.id:
                    return current in earlier and current != row["sha_after"]
        return False

    def reject_proposal(self, id: str, by: str, reason: str) -> dict:
        with self.lock:
            p = self.store.get(id)
            if p.status != "pending":
                raise Conflict("Proposal is not pending")
            p.status = "rejected"
            p.rejected_by = by
            p.rejection_reason = reason
            self.store.save(p)
            return p.to_dict()

    def prompt_edit(self, task_id: str, doc_id: str, instruction: str) -> list:
        from .prompt import run_prompt
        return run_prompt(self, task_id, doc_id, instruction)
